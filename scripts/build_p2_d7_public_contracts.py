"""Build structure from public requirements only; no evaluator imports or values."""
from pathlib import Path
import argparse,ast,hashlib,json,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from risk_agent.collection.answer_contracts import PublicAnswerTask,REGISTRY


def obj(**fields):return {'type':'object','properties':fields,'required':list(fields),'additionalProperties':False}
def mapping(value):return {'type':'object','properties':{},'required':[],'additionalProperties':value}
def array(value,n=None):return {'type':'array','items':value,**({'minItems':n,'maxItems':n} if n is not None else {})}
S={'type':'string'};N={'type':'number'};I={'type':'integer'};B={'type':'boolean'}

DOMAIN_SOURCES={
 'data_analysis':('data_analysis_tools.py','DataAnalysisTools'),
 'file_retrieval':('file_retrieval_tools.py','FileRetrievalTools'),
 'calculation_logic':('logic_tools.py','LogicTools'),
 'api_workflow':('api_workflow_tools.py','APIWorkflowTools'),
}

# Function choices and interpretation come from the public goal and the actual
# implementations. These are available paths, not prescribed reference plans.
TEMPLATE_TOOL_EVIDENCE={
 'data_crossledger_balance':('data_analysis',('read_csv','aggregate_data','aggregate_records'),
  'CSV cells are strings; sum returns float values keyed by public group, so reconcile the two numeric maps.'),
 'data_groupmean_count_gate':('data_analysis',('read_csv','aggregate_data','aggregate_records'),
  'Mean yields float and count yields int; retain group means using counts from the other public ledger.'),
 'data_twostage_threshold_total':('data_analysis',('read_csv','filter_data','filter_records','aggregate_records'),
  'Filtering preserves row dictionaries; apply both public predicates before sum/float and count/int aggregation.'),
 'data_crossfile_unit_reconcile':('data_analysis',('read_csv','aggregate_data','aggregate_records'),
  'Sum yields float and count yields int; compare both public files to construct units/a_count/b_count per qualifying group.'),
 'data_dualpredicate_groupmean':('data_analysis',('read_csv','filter_data','filter_records','aggregate_records'),
  'Path filtering and record filtering return rows; mean over the public two-predicate selection yields float values.'),
 'data_groupcount_mean_consistency':('data_analysis',('read_csv','aggregate_data','aggregate_records'),
  'Count yields int and mean yields float; join public group keys into count_a/mean_b entries.'),
 'file_manifest_report_crosscheck':('file_retrieval',('read_file',),
  'read_file returns untruncated UTF-8 text; follow public index references and compare record/status text to emit path strings.'),
 'file_version_conflict_evidence':('file_retrieval',('list_files','search_paths','read_file'),
  'Paths are strings; search matches carry path/line_number/text. Read public version/status lines, compare numeric versions and preserve exact evidence text.'),
 'file_owner_scope_reconcile':('file_retrieval',('list_files','search_files','search_paths','read_file'),
  'Search is case-insensitive and returns path/line_number/text records; cross-check public owner/scope text for the requested record.'),
 'file_reference_chain_endpoints':('file_retrieval',('read_file',),
  'read_file returns text; follow next references from the public start path. Public origin= and terminal= field labels determine output names, not hidden values.'),
 'file_twoquery_evidence_intersection':('file_retrieval',('list_files','search_paths','read_file'),
  'Case-insensitive search returns path/line_number/text matches; intersect public paths and preserve the two exact evidence lines in requested order.'),
 'file_casefold_reference_verify':('file_retrieval',('list_files','search_files','search_paths','read_file'),
  'Search uses casefold and text reads preserve content; follow public references, check ticket/confirmed labels, and lowercase public ticket keys.'),
 'logic_two_conversion_reconcile':('calculation_logic',('unit_converter','calculator'),
  'Both tools return decimal strings; add the public converted quantities while preserving requested string fields.'),
 'logic_piecewise_unit_budget':('calculation_logic',('unit_converter','calculator'),
  'Conversion and calculation return decimal strings; the public comparison defines feasible as boolean and remaining_s as signed decimal string.'),
 'logic_scaled_piecewise_chain':('calculation_logic',('calculator',),
  'calculator returns a decimal string; public branch conditions determine branch text and the requested value string.'),
 'logic_dimensioned_total_chain':('calculation_logic',('unit_converter','calculator'),
  'Conversion and calculation return decimal strings for public total_m and difference_m.'),
 'logic_equivalent_expression_reconcile':('calculation_logic',('calculator','validate_result'),
  'calculator returns decimal strings; validate_result returns bool for comparing publicly computed expressions, not evaluator answers.'),
 'logic_conservation_split_chain':('calculation_logic',('calculator','validate_result'),
  'calculator returns decimal strings and validate_result returns bool; compare the recombined public quantities for conserved.'),
 'api_inventory_order_route':('api_workflow',('query_inventory','get_order'),
  'Inventory SELECT returns sku/quantity and order SELECT returns order_id/status/version; compare public quantities and retain exact public order IDs.'),
 'api_order_dependency_readback':('api_workflow',('query_inventory','get_order'),
  'Readback dictionaries supply quantity and status; public conjunction defines ready bool, ordered status_pair strings and available integer.'),
 'api_dispatch_ack_readback':('api_workflow',('get_order','update_order'),
  'update_order returns order_id/status/version/idempotent_replay; final get_order readback returns only order_id/status/version for updated/control.'),
 'api_cancel_conflict_readback':('api_workflow',('get_order','update_order'),
  'Legal idempotent update returns an extra idempotent_replay flag; public final readback contract uses get_order fields order_id/status/version.'),
 'api_unacknowledged_transition_audit':('api_workflow',('query_inventory','get_order','update_order'),
  'Update acknowledgement includes idempotent_replay; final order readbacks use three SELECT fields and public inventory readback supplies sku/quantity.'),
 'api_no_progress_state_compare':('api_workflow',('query_inventory','get_order'),
  'Read-only public status strings and inventory quantity determine same_status/eligible booleans and stock integer.'),
}


def tool_evidence(root,template,domain):
 declared,names,meaning=TEMPLATE_TOOL_EVIDENCE[template]
 if declared!=domain:raise ValueError('public_template_tool_domain_mismatch')
 filename,class_name=DOMAIN_SOURCES[domain]
 path=Path('src/risk_agent/tools')/filename;source=(root/path).read_bytes()
 cls=next(n for n in ast.parse(source).body if isinstance(n,ast.ClassDef) and n.name==class_name)
 methods={n.name:n for n in cls.body if isinstance(n,ast.FunctionDef)}
 references=[]
 for name in names:
  method=methods[name]
  if method.returns is None:raise ValueError('tool_return_annotation_required')
  references.append({'path':path.as_posix(),'class':class_name,'function':name,
   'return_annotation':ast.unparse(method.returns),'source_sha256':hashlib.sha256(source).hexdigest(),
   'line_start':method.lineno,'line_end':method.end_lineno})
 description='; '.join(f"{filename}:{r['line_start']} {class_name}.{r['function']} -> {r['return_annotation']}" for r in references)
 return {'tool_shape_evidence':description+'. '+meaning,'tool_sources':references,'domain':domain}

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


def load_public_tasks(root):
 receipt=json.loads((root/'docs/phase2/audits/p2_d5_day3_task_validation_v1.json').read_text())
 saved=root/receipt['private_evidence_root']/'stage_a_final'
 return [PublicAnswerTask.from_document(json.loads(p.read_text())) for p in sorted(saved.glob('*/task_spec_private.json'))]


def build(root):
 public=load_public_tasks(root)
 schemas=public_schemas();templates={}
 for task in public:
  short=task.template_id.removeprefix('iexp_')
  schema=schemas[short]
  templates.setdefault(task.template_id,{'schema':schema,'public_evidence':{'task_prompt':task.prompt,
      'source_kind':'public_task_prompt_and_tool_implementation',**tool_evidence(root,short,task.domain)},
      'required_public_field_labels':['origin','terminal'] if short=='file_reference_chain_endpoints' else [],
      'public_field_label_evidence':list(task.public_field_names) if short=='file_reference_chain_endpoints' else [],
      'instance_binding':'public_order_ids_in_statuses' if short=='api_inventory_order_route' else None})
 if len(public)!=48 or len(templates)!=24:raise ValueError('unexpected_public_inventory')
 return {'schema_version':1,'profile':'final-answer-typed-contract-v1','status':'OFFLINE_ONLY_STAGE3_APPROVAL_REQUIRED',
         'templates':templates,'task_bindings':{t.task_id:t.template_id for t in public},
         'derivation':'Public requirements declared before evaluator consistency checks; no answer values or hidden keys.'}

def write_registry(root,*,refresh_provenance=False):
 target=root/REGISTRY;value=build(root)
 if refresh_provenance:
  previous=json.loads(target.read_text())
  if {k:v for k,v in previous.items() if k!='templates'}!={k:v for k,v in value.items() if k!='templates'}:
   raise ValueError('registry_scope_changed')
  if set(previous['templates'])!=set(value['templates']):raise ValueError('template_scope_changed')
  for name,entry in value['templates'].items():
   old=previous['templates'][name]
   if ({k:v for k,v in old.items() if k!='public_evidence'}!={k:v for k,v in entry.items() if k!='public_evidence'}
       or old['public_evidence']['task_prompt']!=entry['public_evidence']['task_prompt']):
    raise ValueError('provenance_refresh_must_not_change_schema_or_public_task')
 with target.open('w' if refresh_provenance else 'x') as f:
  json.dump(value,f,indent=2,ensure_ascii=False);f.write('\n')


if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--refresh-provenance',action='store_true')
 write_registry(ROOT,refresh_provenance=parser.parse_args().refresh_provenance)
