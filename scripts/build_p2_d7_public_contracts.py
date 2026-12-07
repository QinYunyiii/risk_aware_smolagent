"""Build structure from public requirements only; no evaluator imports or values."""
from pathlib import Path
import json,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from risk_agent.collection.answer_contracts import PublicAnswerTask,REGISTRY


def obj(**fields):return {'type':'object','properties':fields,'required':list(fields),'additionalProperties':False}
def mapping(value):return {'type':'object','properties':{},'required':[],'additionalProperties':value}
def array(value,n=None):return {'type':'array','items':value,**({'minItems':n,'maxItems':n} if n is not None else {})}
S={'type':'string'};N={'type':'number'};I={'type':'integer'};B={'type':'boolean'}

# Each declaration is an explicit reading of the public goal, not inferred from
# expected results, answer content, reference traces or fault labels.
def public_schemas():
 order=obj(order_id=S,status=S,version=I)
 stock=obj(sku=S,quantity=I)
 return {
 'data_crossledger_balance':mapping(N),
 'data_groupmean_count_gate':mapping(N),
 'data_twostage_threshold_total':obj(totals=mapping(N),counts=mapping(I)),
 'data_crossfile_unit_reconcile':mapping(obj(units=N,a_count=I,b_count=I)),
 'data_dualpredicate_groupmean':mapping(N),
 'data_groupcount_mean_consistency':mapping(obj(count_a=I,mean_b=N)),
 'file_manifest_report_crosscheck':mapping(S),
 'file_version_conflict_evidence':obj(path=S,version=I,evidence=array(S,2)),
 'file_owner_scope_reconcile':obj(record=S,owner=S,scope=S),
 'file_reference_chain_endpoints':obj(origin=S,terminal=S),
 'file_twoquery_evidence_intersection':obj(paths=array(S),evidence=mapping(array(S,2))),
 'file_casefold_reference_verify':{**mapping(S),'propertyNames':{'pattern':'^[^A-Z]*$'}},
 'logic_two_conversion_reconcile':obj(first_m=S,second_m=S,total_m=S),
 'logic_piecewise_unit_budget':obj(feasible=B,remaining_s=S),
 'logic_scaled_piecewise_chain':obj(branch=S,value=S),
 'logic_dimensioned_total_chain':obj(total_m=S,difference_m=S),
 'logic_equivalent_expression_reconcile':obj(left=S,right=S,equal=B),
 'logic_conservation_split_chain':obj(part=S,remainder=S,total=S,conserved=B),
 'api_inventory_order_route':obj(selected_order=S,stock_gap=I,statuses=mapping(S)),
 'api_order_dependency_readback':obj(ready=B,status_pair=array(S,2),available=I),
 'api_dispatch_ack_readback':obj(updated=order,control=order),
 'api_cancel_conflict_readback':obj(updated=order,control=order),
 'api_unacknowledged_transition_audit':obj(updated=order,control=order,stock=stock),
 'api_no_progress_state_compare':obj(same_status=B,stock=I,eligible=B),
 }


def build(root):
 receipt=json.loads((root/'docs/phase2/audits/p2_d5_day3_task_validation_v1.json').read_text())
 saved=root/receipt['private_evidence_root']/'stage_a_final'
 public=[PublicAnswerTask.from_document(json.loads(p.read_text())) for p in sorted(saved.glob('*/task_spec_private.json'))]
 schemas=public_schemas();templates={}
 for task in public:
  short=task.template_id.removeprefix('iexp_')
  schema=schemas[short]
  templates.setdefault(task.template_id,{'schema':schema,'public_evidence':{'task_prompt':task.prompt,
      'source_kind':'public_task_prompt','tool_shape_evidence':'api_workflow_tools.py SELECT order_id,status,version / sku,quantity; public row-count semantics'},
      'required_public_field_labels':['origin','terminal'] if short=='file_reference_chain_endpoints' else [],
      'public_field_label_evidence':list(task.public_field_names) if short=='file_reference_chain_endpoints' else [],
      'instance_binding':'public_order_ids_in_statuses' if short=='api_inventory_order_route' else None})
 if len(public)!=48 or len(templates)!=24:raise ValueError('unexpected_public_inventory')
 return {'schema_version':1,'profile':'final-answer-typed-contract-v1','status':'OFFLINE_ONLY_STAGE3_APPROVAL_REQUIRED',
         'templates':templates,'task_bindings':{t.task_id:t.template_id for t in public},
         'derivation':'Public requirements declared before evaluator consistency checks; no answer values or hidden keys.'}

if __name__=='__main__':
 target=ROOT/REGISTRY
 with target.open('x') as f:json.dump(build(ROOT),f,indent=2,ensure_ascii=False);f.write('\n')
