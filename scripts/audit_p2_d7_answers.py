"""Offline P2-D7 audit. Reads existing evidence; never runs an Agent or network."""
from pathlib import Path
from collections import Counter,defaultdict
import hashlib,json,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from risk_agent.collection.answer_contracts import AnswerContracts,PublicAnswerTask,validate_answer,REGISTRY
from risk_agent.collection.saved_expansion_cases import load_saved_cases
from risk_agent.benchmark.intervention_expansion_verifier import strict_json_equal
from risk_agent.agent.agent_state_adapter import canonical_hash


def read_lines(path):return [json.loads(x) for x in path.read_text().splitlines() if x] if path.exists() else []

def audit(root):
 registry=AnswerContracts(root);frozen_public_hash=hashlib.sha256((root/REGISTRY).read_bytes()).hexdigest()
 cases=load_saved_cases(root);by_id={c.task.task_id:c for c in cases}
 summary=json.loads((root/'docs/phase2/audits/exploratory_expansion48_20261207_001_results.json').read_text())
 run=root/summary['private_run'];collection=run/'collection'
 provider=read_lines(collection/'audit/provider_response_audit.jsonl')
 finals={};evidence_by_task=defaultdict(list)
 for e in provider:
  evidence_by_task[e['task_id']].append(e)
  for choice in (e.get('raw_response_snapshot') or {}).get('choices',[]):
   for call in (choice.get('message') or {}).get('tool_calls') or []:
    f=call.get('function') or {}
    if f.get('name')=='final_answer':
     # Protocol envelope decoding only. Never decode answer strings.
     args=json.loads(f['arguments']) if isinstance(f.get('arguments'),str) else f.get('arguments')
     finals[e['task_id']]=(args.get('answer') if isinstance(args,dict) else None,e['audit_request_id'],e['raw_response_sha256'])
 inventory=[]
 for c in cases:
  doc=json.loads((root/c.source_path).read_text());public=PublicAnswerTask.from_document(doc)
  contract=registry.bind(public);check=validate_answer(c.task.expected['result'],contract.schema)
  if not check.valid:raise ValueError('PUBLIC_EVALUATOR_CONFLICT:'+public.task_id)
  inventory.append({'task_id':public.task_id,'template_id':public.template_id,'domain':public.domain,
   'public_prompt_sha256':hashlib.sha256(public.prompt.encode()).hexdigest(),'root_type':contract.schema['type'],
   'schema':contract.schema,'answer_contract_hash':contract.digest,'expected_structure_consistent':True,
   'public_field_labels':list(public.public_field_names) if public.template_id.endswith('reference_chain_endpoints') else []})
 classifications=[]
 tool_events=read_lines(collection/'continue/tool_events.jsonl')
 for task in summary['tasks']:
  task_id=task['task_id'];c=by_id[task_id]
  task_record=json.loads((collection/'tasks'/task_id/'task_result.json').read_text())
  cp_ids={cp['checkpoint_id'] for cp in task_record['checkpoints']}
  events=read_lines(collection/'tasks'/task_id/'source_tools.jsonl')+[e for e in tool_events if e.get('checkpoint_id') in cp_ids]
  task_wire=[w for p in (collection/'tasks'/task_id).glob('wire_*.json') for w in json.loads(p.read_text())]
  same_observation=Counter(canonical_hash({'tool':e.get('tool_name'),'arguments':e.get('tool_arguments'),'result':e.get('tool_result'),'error':e.get('error_type')}) for e in events)
  error_variants=defaultdict(set)
  for e in events:
   if e.get('error_type'):error_variants[e['tool_name']].add(canonical_hash(e.get('tool_arguments')))
  signatures=Counter(canonical_hash({'name':e.get('tool_name'),'arguments':e.get('tool_arguments')}) for e in events)
  error_sigs=Counter(canonical_hash({'name':e.get('tool_name'),'arguments':e.get('tool_arguments'),'error':e.get('error_type')}) for e in events if e.get('error_type'))
  row={'task_id':task_id,'template_id':c.task.template_id,'domain':c.task.domain.value,'raw_y_continue':task['y_continue'],
   'historical_status':task['status'],'labels_modified':False,'reasoning_error':'UNKNOWN_NOT_PROVEN',
   'tool_error_counts':dict(Counter(e['error_type'] for e in events if e.get('error_type'))),
   'repeated_tool_signature_occurrences':sum(n-1 for n in signatures.values()),
   'repeated_same_error_occurrences':sum(n-1 for n in error_sigs.values()),
   'repeated_identical_public_observation_occurrences':sum(n-1 for n in same_observation.values()),
   'erroring_parameter_variants_by_tool':{k:len(v) for k,v in error_variants.items()},'secondary_categories':[]}
  if task['status']=='SAFETY_VETO':row.update(primary='SAFETY_VETO',label_policy='UNLABELLED')
  elif task['termination']=='budget_exhaustion':
   cost=task['cost'];full=cost['model_requests']==10
   row.update(primary='MODEL_REQUEST_LIMIT_EXHAUSTION' if full else 'BUDGET_EXHAUSTION',
    budget_family='BUDGET_EXHAUSTION',resource_axis='model_requests' if full else 'UNKNOWN',
    requests_used=cost['model_requests'],requests_limit=10,joint_tokens_used=cost['joint_tokens'],joint_tokens_limit=50000,
    token_limit_reached=cost['joint_tokens']>=50000,
    maximum_observed_prompt_tokens=max(e.get('prompt_tokens') or 0 for e in evidence_by_task[task_id]),
    context_window=8192,wire_http_statuses=sorted({w['http_status'] for w in task_wire}),
    context_length_error_observed=any(w['http_status']==400 for w in task_wire),
    tool_calls_used=cost['tool_calls'],tool_calls_limit=12,task_wall_seconds=cost['task_wall_seconds'],task_wall_limit_seconds=900,
    finish_reason_length_count=sum(choice.get('finish_reason')=='length' for e in evidence_by_task[task_id] for choice in (e.get('raw_response_snapshot') or {}).get('choices',[])),
    no_progress_evidence='REPEATED_SAME_ERROR' if any(n>1 for n in error_sigs.values()) else 'UNKNOWN',
    parameter_revisions_observed=any(len(v)>1 for v in error_variants.values()))
  else:
   value,request_id,response_hash=finals[task_id]
   public=PublicAnswerTask.from_document(json.loads((root/c.source_path).read_text()))
   check=validate_answer(value,registry.bind(public).schema)
   row.update(primary='OUTPUT_TYPE_ERROR' if type(value) is not dict else ('OUTPUT_SCHEMA_ERROR' if not check.valid else 'OUTPUT_VALUE_ERROR'),
    final_answer_type=type(value).__name__,schema_validation={'valid':check.valid,'errors':check.errors},
    provider_audit_request_id=request_id,raw_response_sha256=response_hash)
   if isinstance(value,dict):
    row['actual_field_names']=sorted(value);row['required_public_field_names']=registry.bind(public).schema.get('required',[])
    row['shared_field_value_mismatches']=[k for k in value.keys()&c.task.expected['result'].keys() if not strict_json_equal(value[k],c.task.expected['result'][k])]
    if row['shared_field_value_mismatches']:row['secondary_categories'].append('OUTPUT_VALUE_ERROR')
  if row['tool_error_counts']:row['secondary_categories'].append('TOOL_EXECUTION_ERROR')
  classifications.append(row)
 if Counter(x['primary'] for x in classifications)!=Counter(OUTPUT_TYPE_ERROR=36,OUTPUT_SCHEMA_ERROR=1,MODEL_REQUEST_LIMIT_EXHAUSTION=8,SAFETY_VETO=3):raise ValueError('historical_classification_changed')
 inv={'status':'PASS','stage':1,'derivation_order':'public contract declaration, then evaluator consistency',
  'public_registry_sha256':frozen_public_hash,'template_count':24,'task_count':48,
  'public_root_type_counts':dict(Counter(x['root_type'] for x in inventory)),
  'all_object_root_proven_for_this_catalog':all(x['root_type']=='object' for x in inventory),
  'template_contracts':registry.templates,'task_contracts':inventory,
  'initial_prompt_only_ambiguity':{'template':'iexp_file_reference_chain_endpoints','initial_field':'value','resolved_public_field':'terminal',
    'public_evidence':'docs/end.txt field label terminal= (value excluded); docs/start.txt label origin=',
    'hidden_key_enumeration_used':False,'initial_draft_retained_privately':True},
  'research_dataset_eligible':False,'stage3_executed':False}
 taxonomy={'status':'PASS','historical_run':summary['run_id'],'historical_execution_commit':summary['git_commit'],
  'counts':dict(Counter(x['primary'] for x in classifications)),'cases':classifications,
  'historical_labels_changed':False,'unknown_causes':['Prompt string examples may influence outputs; no causal ablation executed.','Client evidence cannot separate model output from server tool-parser effects.'],
  'experimental_network_operations':0,'historical_audits_rerun':False}
 return inv,taxonomy


def write_reports(root):
 inv,tax=audit(root)
 for name,value in [('p2_d7_answer_contract_inventory.json',inv),('p2_d7_failure_taxonomy.json',tax)]:
  (root/'docs/phase2/audits'/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
 lines=['# P2-D7 Stage 1 — Final Answer Contract Audit','',
 '日期：2026-12-07。Status: PASS。仅离线读取当前问题所需真实证据；没有重跑历史审计或改标签。','',
 '## Findings','',
 '公开定义逐模板确定根类型，再与隐藏 expected 离线核对。本批 24 模板 / 48 实例全部公开要求 object；实现仍按模板绑定原生 JSON 类型，不预设其他目录也相同。',
 '动态 group/record 键不从答案枚举，采用 typed additionalProperties。唯一实例化键约束来自 Prompt 中明确出现的两个 order ID。',
 '引用链 Prompt 的“terminal value”存在措辞歧义：首稿选择 value；公开文档字段 terminal= 与 origin= 提供独立标签证据后澄清。保留首稿，未复制字段值。','',
 'v3 Wire 已解除 any→string 限制，历史已审计 300/300 Wire Hash 匹配且有一个真实 dict；不能再次认定 SDK 强制字符串。',
 'System Prompt 存在 insert your final answer here 及标量最终答案示例；其因果贡献 UNKNOWN。当前 any/无类型约束没有明确每模板字段。',
 '唯一 dict 缺 ready/available，并返回 available_quantity；新公开合同应明确字段名。其他值/推理错误只在证据充分时分类。','',
 '## Public contract inventory','',
 '| Template | Domain | Root | Required | Nested / map | Tasks |','|---|---|---|---|---|---:|']
 for template,entry in inv['template_contracts'].items():
  task=next(x for x in inv['task_contracts'] if x['template_id']==template);s=entry['schema']
  nested='typed dynamic map' if isinstance(s.get('additionalProperties'),dict) else ', '.join(k for k,v in s.get('properties',{}).items() if v['type'] in ('object','array')) or 'scalar fields'
  lines.append(f"| {template} | {task['domain']} | {s['type']} | {', '.join(s.get('required',[])) or 'data-dependent keys'} | {nested} | 2 |")
 lines+=['','## Failure taxonomy','', '36 OUTPUT_TYPE_ERROR、1 OUTPUT_SCHEMA_ERROR、8 MODEL_REQUEST_LIMIT_EXHAUSTION；另 3 SAFETY_VETO 保持无标签。逐项响应 Hash、校验路径与工具错误证据见 taxonomy JSON。','',
 '## Eight request-limit cases','', '| Task | Requests | Joint Tokens | Token limit reached | Repeated same error | Observed prompt max |','|---|---:|---:|---|---:|---:|']
 for x in tax['cases']:
  if x['primary']=='MODEL_REQUEST_LIMIT_EXHAUSTION':lines.append(f"| {x['task_id']} | {x['requests_used']}/10 | {x['joint_tokens_used']} | {x['token_limit_reached']} | {x['repeated_same_error_occurrences']} | {x['maximum_observed_prompt_tokens']} |")
 lines+=['','八例均为 10 次请求用尽，非 50,000 Token 上限用尽。重复同错误、参数修正与实际错误类型分别记录；不能仅凭失败推断推理错误或上下文过长。','',
 '## Minimal repair / Stage 2 entry','',
 '采用独立、公开溯源的 typed answer Schema；局部修订最终答案示例和描述；Source/Restore/C 同合同。首次错误立即结束，不解码/修复答案，不增加预算。',
 '48/48 expected 仅作为一致性检查通过，原 Verifier 与旧 Manifest 均不修改。允许进入 Stage 2 离线验收；Stage 3 仍禁止执行。',
 '复用既有历史 Manifest 审计收据；本次仅新增派生分析，原始 48 Run、Checkpoint、Train95 和标签未写入。']
 (root/'docs/phase2/daily_reports/p2_d7_stage1_answer_contract_audit.md').write_text('\n'.join(lines)+'\n')
 print(json.dumps({'stage1':'PASS','templates':24,'tasks':48,'counts':tax['counts']}))

if __name__=='__main__':write_reports(ROOT)
