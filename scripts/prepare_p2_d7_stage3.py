"""Prepare an approval packet only. Never opens a ledger, client or SSH process."""
from pathlib import Path
import argparse,json,sys,subprocess,hashlib
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from risk_agent.collection.d7_admission import PRIMARY,BACKUP,settings_for_gate,dependency_hashes,COHORT
from risk_agent.collection.saved_expansion_cases import load_saved_cases
from risk_agent.collection.answer_contracts import AnswerContracts,PublicAnswerTask,PROFILE
from risk_agent.collection.final_answer_contract import prompt_templates,ContractFinalAnswerTool,typed_wire_tools
from risk_agent.collection.benchmark_tools import TOOL_DEFINITIONS,DOMAIN_TOOL_NAMES
from risk_agent.agent.agent_state_adapter import canonical_hash
from types import SimpleNamespace


def prepare(root,frozen_code_commit):
 acceptance=json.loads((root/'docs/phase2/audits/p2_d7_stage2_acceptance.json').read_text())
 dependencies=dependency_hashes(root)
 resolved=subprocess.check_output(['git','rev-parse','--verify',frozen_code_commit+'^{commit}'],cwd=root,text=True).strip()
 if resolved!=frozen_code_commit:raise ValueError('exact_code_commit_required')
 if subprocess.run(['git','diff','--quiet',frozen_code_commit,'--',*dependencies],cwd=root).returncode:raise ValueError('code_commit_differs_from_accepted_files')
 if acceptance['status']!='PASS' or acceptance['dependency_hash']!=canonical_hash(dependencies):raise ValueError('matching_stage2_PASS_required')
 # No real checkpoint is used here. Schema descriptors are public definitions.
 cases=load_saved_cases(root);case=next(c for c in cases if c.task.task_id==PRIMARY)
 contract=AnswerContracts(root).bind(PublicAnswerTask.from_document(json.loads((root/case.source_path).read_text())))
 from risk_agent.collection.final_answer_contract import wire_for_domain
 schema=wire_for_domain(case.task.domain,contract)
 model=settings_for_gate(root)
 from risk_agent.collection.d7_budget import TOTAL,SOURCE_CAPS,CONTINUE_RESERVE
 from risk_agent.collection.d7_connection import READY
 connection={'path':READY,'sha256':hashlib.sha256((root/READY).read_bytes()).hexdigest()}
 return {'status':'AWAITING_STAGE3_APPROVAL','execution_authorized':False,'cohort_id':COHORT,
  'frozen_code_commit':frozen_code_commit,'existing_connection_record':connection,'dependencies':dependencies,'primary_task':PRIMARY,
  'template_id':case.task.template_id,'worker_id':case.worker_id,'backup_not_authorized':BACKUP,
  'source_attempts':1,'independent_continues':1,'maximum_checkpoints':1,
  'answer_contract_hash':contract.digest,'answer_profile':PROFILE,
  'original_task_prompt_hash':hashlib.sha256(case.task.prompt.encode()).hexdigest(),
  'controller_prompt_template_hash':canonical_hash(prompt_templates(contract)),
  'expected_sdk_wire_schema_hash':canonical_hash(schema),'actual_sdk_wire_schema_hash':None,
  'checkpoint_id_policy':'derived from fresh Run ID, task and contract hash',
  'checkpoint_hashes':None,'checkpoint_hash_status':'NOT_CAPTURED_YET',
  'tls_evidence':None,'tls_evidence_status':'PENDING_EXPLICITLY_APPROVED_PREFLIGHT','nonce':None,
  'source_caps':SOURCE_CAPS,
  'continue_minimum_reserve':CONTINUE_RESERVE,
  'shared_total':TOTAL,
  'preflight':{'ssh':1,'authenticated_get':1,'wall_seconds':150},'whole_wall_seconds':1050,
  'ssh_preflight_cleanup':{'scope':'current_SSH_local_Windows_TCP_proxy_only',
   'ownership_receipt':'RISK_WINDOWS_TCP_PROXY in this SSH stderr',
   'require_pid_and_start_time_match':True,'on_pid_reuse':'NO_ACTION',
   'other_processes_touched':False,'existing_tunnel_untouched':True,
   'cleanup_timeout_seconds':15,'preflight_budget_extension':False},
  'model_id':model.model_id,'model_version':model.model_version,'seed':model.inference['seed'],
  'generation_config':model.inference,'context_window':8192,'request_timeout_seconds':120,
  'temperature':model.inference['temperature'],'completion_tokens_per_request':model.inference['max_tokens'],
  'research_dataset_eligible':False,'eligibility_policy':'FALSE_EVEN_IF_VALID_REAL_POSITIVE_VLLM_UNKNOWN',
  'first_invalid_final_answer':'STOP_NO_CORRECTION_TURN','automatic_retry':False,'worker_failover':False,
  'experimental_network_operations':0,'past_run_reuse':False,'train95_merge':False}


def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--frozen-code-commit',required=True)
 parser.add_argument('--replace-proposed-manifest',action='store_true')
 args=parser.parse_args()
 if len(args.frozen_code_commit)!=40 or any(c not in '0123456789abcdef' for c in args.frozen_code_commit):parser.error('full code commit required')
 value=prepare(ROOT,args.frozen_code_commit)
 path=ROOT/'docs/phase2/audits/p2_d7_single_positive_manifest.json'
 if args.replace_proposed_manifest:
  old=json.loads(path.read_text())
  if old.get('status')!='AWAITING_STAGE3_APPROVAL' or old.get('execution_authorized') is not False:
   parser.error('only an unapproved proposal may be regenerated')
 with path.open('w' if args.replace_proposed_manifest else 'x') as f:json.dump(value,f,indent=2,ensure_ascii=False);f.write('\n')
 print(json.dumps({'status':value['status'],'manifest_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'network_operations':0}))

if __name__=='__main__':main()
