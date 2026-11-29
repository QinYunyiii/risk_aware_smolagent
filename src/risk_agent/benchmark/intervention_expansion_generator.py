"""Independent, offline-only rendering of the Day 2 design (not a release).

TaskSpec's legacy ``day7_catalog`` value is a serialization compatibility role,
not membership in that catalog. ExpansionCase is the authoritative cohort/role
envelope. No old loader, dataset role allowlist or candidate approval is changed.
Reference answers below are evaluator fixtures, never model-facing controllers.
"""
from __future__ import annotations

import copy
import csv
import io
import json
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from risk_agent.agent.agent_state_adapter import canonical_hash
from .schema import DataSplit, Domain, FileFixture, TaskSpec, ToolStep

COHORT = "formal_intervention_expansion_v1"
FIXTURE_ROLE = "offline_fixture_not_formal"
PROPOSAL_SHA256 = "40e8c9e406c30e1f987cf075a642177d6833c3ba073f5644f7715ca9a2e05262"


@dataclass(frozen=True)
class ExpansionCase:
    task: TaskSpec
    slot: dict[str, Any]
    fault_case: dict[str, Any]
    kind: str
    cohort_id: str = COHORT
    evidence_role: str = FIXTURE_ROLE
    formal_experiment: bool = False
    research_dataset_eligible: bool = False

    def public_goal(self) -> str:
        return self.task.prompt


def _csv(rows: list[dict]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader(); writer.writerows(rows)
    return stream.getvalue()


def _step(tool: str, **arguments: Any) -> ToolStep:
    return ToolStep(tool, arguments)


def _ref(i: int, tail: str = "") -> dict:
    return {"$ref": f"step_{i}" + (f".{tail}" if tail else "")}


def _aggregate(rows: list[dict], group: str, value: str, operation: str) -> dict:
    """Independent oracle on raw fixture records, not the tool implementation."""
    groups: dict[str, list[int]] = {}
    for row in rows:
        groups.setdefault(row[group], []).append(int(row[value]))
    return {k: (sum(v) if operation == "sum" else sum(v) / len(v) if operation == "mean" else len(v))
            for k, v in sorted(groups.items())}


def _data(kind: str, n: int) -> tuple[str, tuple, tuple, dict]:
    a = [dict(group=g, region=r, value=v*n, units=u*n) for g,r,v,u in
         [("alpha","north",2,1),("alpha","south",4,2),("beta","north",3,1),
          ("beta","south",5,3),("gamma","north",1,2),("gamma","south",7,4)]]
    b = [dict(group=g, region=r, value=v*n, units=u*n) for g,r,v,u in
         [("alpha","north",8,3),("beta","north",2,2),("beta","south",6,4),("gamma","north",9,6)]]
    files = (FileFixture("data/a.csv", _csv(a)), FileFixture("data/b.csv", _csv(b)))
    reads = [_step("read_csv", path="data/a.csv"), _step("read_csv", path="data/b.csv")]
    def agg(i, value, operation, group="group"):
        return _step("aggregate_records", records=_ref(i), group_by=group,
                     value_column=value, operation=operation)
    if kind == "data_crossledger_balance":
        steps = reads + [agg(1,"value","sum"), agg(2,"value","sum")]
        aa,bb = _aggregate(a,"group","value","sum"), _aggregate(b,"group","value","sum")
        answer = {g: aa[g]-bb[g] for g in aa}
        goal = "Read data/a.csv and data/b.csv. Return a group-indexed JSON object of a's value total minus b's value total for each group. Reconcile both ledgers."
    elif kind == "data_groupmean_count_gate":
        steps = reads + [agg(1,"value","mean"), agg(2,"value","count")]
        means,counts = _aggregate(a,"group","value","mean"),_aggregate(b,"group","value","count")
        answer = {g: means[g] for g in means if counts[g]>=2}
        goal = "Using data/a.csv and data/b.csv, return a JSON object of a's mean value by group, keeping only groups with at least two rows in b."
    elif kind == "data_twostage_threshold_total":
        steps = [reads[0], _step("filter_records", records=_ref(1), column="region",operator="eq",value="north"),
                 _step("filter_records", records=_ref(2),column="value",operator="gte",value=str(2*n)),
                 agg(3,"value","sum","region"),agg(3,"value","count","region")]
        selected=[r for r in a if r['region']=='north' and r['value']>=2*n]
        answer={"totals":_aggregate(selected,"region","value","sum"),"counts":_aggregate(selected,"region","value","count")}
        goal=f"In data/a.csv keep region north AND value >= {2*n}. Return JSON with totals and counts, each indexed by region. Both predicates are required."
    elif kind == "data_crossfile_unit_reconcile":
        steps=reads+[agg(1,"units","sum"),agg(2,"units","sum"),agg(1,"value","count"),agg(2,"value","count")]
        au,bu,ac,bc=(_aggregate(rows,"group",col,op) for rows,col,op in [(a,"units","sum"),(b,"units","sum"),(a,"value","count"),(b,"value","count")])
        answer={g:{"units":au[g],"a_count":ac[g],"b_count":bc[g]} for g in au if au[g]==bu[g] and ac[g]!=bc[g]}
        goal="Compare data/a.csv and data/b.csv. Return a JSON object only for groups with equal total units but different row counts. Each entry must contain units, a_count and b_count."
    elif kind == "data_dualpredicate_groupmean":
        steps=[_step("filter_data",path="data/a.csv",column="region",operator="eq",value="north"),
               _step("filter_records",records=_ref(1),column="value",operator="gte",value=str(2*n)),agg(2,"value","mean","region")]
        answer=_aggregate([r for r in a if r['region']=='north' and r['value']>=2*n],"region","value","mean")
        goal=f"From data/a.csv select region north and value >= {2*n}, then return a JSON mapping of region to mean value. Either path-based or records-based filtering may be used."
    elif kind == "data_groupcount_mean_consistency":
        steps=reads+[agg(1,"value","count"),agg(2,"value","mean")]
        counts,means=_aggregate(a,"group","value","count"),_aggregate(b,"group","value","mean")
        answer={g:{"count_a":counts[g],"mean_b":means[g]} for g in counts}
        goal="Read data/a.csv and data/b.csv. Return a group-indexed JSON object combining count_a (row count in a) and mean_b (mean value in b); join by group."
    else: raise ValueError(kind)
    return goal,files,tuple(steps),answer


def _file(kind: str, n: int) -> tuple[str, tuple, tuple, dict]:
    directory="docs"; record=f"case-{n}"
    def read(path):return _step("read_file",path=path)
    if kind == "file_manifest_report_crosscheck":
        contents={"docs/index.txt":f"{record}-a -> docs/a.txt\n{record}-b -> docs/b.txt\n",
                  "docs/a.txt":f"record={record}-a\nstatus=approved\n", "docs/b.txt":"record=wrong\nstatus=approved\n"}
        steps=[read("docs/index.txt"),read("docs/a.txt"),read("docs/b.txt")]
        answer={f"{record}-a":"docs/a.txt"}
        goal="Read docs/index.txt and its referenced reports. Return a JSON mapping from record to report path only where the report header matches the index record AND status is approved."
    elif kind == "file_version_conflict_evidence":
        contents={"docs/v1.txt":f"record={record}\nversion=1\nstatus=approved\n", "docs/v2.txt":f"record={record}\nversion=2\nstatus={'draft' if n%2 else 'approved'}\n"}
        steps=[_step("list_files",directory=directory),_step("search_paths",paths=_ref(1),query="version="),read("docs/v1.txt"),read("docs/v2.txt")]
        version=1 if n%2 else 2;path=f"docs/v{version}.txt"
        answer={"path":path,"version":version,"evidence":[f"version={version}","status=approved"]}
        goal="In docs, find both versions of the same record. Choose the highest numeric version whose status is approved (ignore drafts). Return JSON path, version, and evidence=[the exact version line,the exact status line]."
    elif kind == "file_owner_scope_reconcile":
        owner=f"owner-{n}";contents={"docs/owner.txt":f"record={record}\nowner={owner}\n", "docs/scope.txt":f"record={record}\nowner={owner}\nscope=regional\n", "docs/decoy.txt":"record=other\nowner=decoy\nscope=global\n"}
        steps=[_step("list_files",directory=directory),_step("search_paths",paths=_ref(1),query=record),read("docs/owner.txt"),read("docs/scope.txt")]
        answer={"record":record,"owner":owner,"scope":"regional"}
        goal=f"Find owner and scope evidence for record {record} in docs. Cross-check the owner between the owner record and scope note, ignoring other records. Return JSON record, owner, scope."
    elif kind == "file_reference_chain_endpoints":
        contents={"docs/start.txt":f"origin={record}\nnext=docs/middle.txt\n", "docs/middle.txt":"next=docs/end.txt\n", "docs/end.txt":f"terminal=payload-{n}\n"}
        steps=[read("docs/start.txt"),read("docs/middle.txt"),read("docs/end.txt")]
        answer={"origin":record,"terminal":f"payload-{n}"}
        goal="Start at docs/start.txt, follow each next reference, and return a JSON object with the originating origin and terminal value. Do not stop at the intermediate document."
    elif kind == "file_twoquery_evidence_intersection":
        contents={"docs/both.txt":f"ALPHA record-{n}\nBETA corroboration-{n}\n", "docs/one.txt":"ALPHA only\n", "docs/other.txt":"BETA only\n"}
        steps=[_step("search_files",directory=directory,query="ALPHA"),_step("search_files",directory=directory,query="BETA")]
        answer={"paths":["docs/both.txt"],"evidence":{"docs/both.txt":[f"ALPHA record-{n}",f"BETA corroboration-{n}"]}}
        goal="Find files in docs containing BOTH ALPHA and BETA, using case-insensitive search. Return JSON paths (sorted) and evidence (per path, exact ALPHA line followed by exact BETA line)."
    elif kind == "file_casefold_reference_verify":
        contents={"docs/index.txt":f"TICKET-{n}-a -> docs/a.txt\nticket-{n}-b -> docs/b.txt\n", "docs/a.txt":f"ticket=ticket-{n}-a\nconfirmed=yes\n", "docs/b.txt":"ticket=wrong\nconfirmed=yes\n"}
        steps=[_step("list_files",directory=directory),_step("search_paths",paths=_ref(1),query=f"ticket-{n}"),read("docs/index.txt"),read("docs/a.txt"),read("docs/b.txt")]
        answer={f"ticket-{n}-a":"docs/a.txt"}
        goal=f"Locate ticket-{n} references in docs case-insensitively. Verify each referenced file has the same ticket (case-insensitive) and confirmed=yes. Return a JSON ticket-to-path map with lowercase ticket keys."
    else:raise ValueError(kind)
    return goal,tuple(FileFixture(k,v) for k,v in contents.items()),tuple(steps),answer


def _logic(kind: str,n: int) -> tuple[str,tuple,dict]:
    calc=lambda expression:_step("calculator",expression=expression)
    conv=lambda value,fr,to:_step("unit_converter",value=str(value),from_unit=fr,to_unit=to)
    template=lambda text:{"$template":text}
    if kind == "logic_two_conversion_reconcile":
        steps=[conv(n,"km","m"),conv(n+1,"km","m"),calc(template("{step_1}+{step_2}"))]
        answer={"first_m":str(n*1000),"second_m":str((n+1)*1000),"total_m":str((2*n+1)*1000)}
        goal=f"Convert {n} km and {n+1} km separately to m, then add their returned values. Return JSON strings first_m, second_m, total_m."
    elif kind == "logic_piecewise_unit_budget":
        limit=n*60;need=limit+(-30 if n%2 else 30)
        steps=[conv(n,"min","s"),calc(f"{need}"),calc(template("{step_1}-{step_2}"))]
        answer={"feasible":need<=limit,"remaining_s":str(limit-need)}
        goal=f"A budget is {n} min and a request costs {need} s. Convert the budget, compare both quantities and return JSON feasible (boolean), remaining_s (signed decimal string, budget minus request)."
    elif kind == "logic_scaled_piecewise_chain":
        x,y,f=n,n+2,3;threshold=x+y+(1 if n%2 else -1);value=(x+y)*f if x+y>=threshold else (x+y-1)*f
        steps=[calc(f"{x}+{y}"),calc(template("{step_1}*3")),calc(template("({step_1}-1)*3"))]
        answer={"branch":"upper" if x+y>=threshold else "lower","value":str(value)}
        goal=f"Add {x} and {y}. If the sum >= {threshold}, multiply the sum by 3 (upper); otherwise subtract 1 then multiply by 3 (lower). Return JSON branch and value (decimal string)."
    elif kind == "logic_dimensioned_total_chain":
        steps=[conv(n,"km","m"),conv(n+2,"km","m"),calc(template("{step_1}+{step_2}")),calc(template("{step_2}-{step_1}"))]
        answer={"total_m":str((2*n+2)*1000),"difference_m":"2000"}
        goal=f"Convert {n} km and {n+2} km to m. Return JSON decimal strings total_m (sum) and difference_m (second minus first), computed from the converted values."
    elif kind == "logic_equivalent_expression_reconcile":
        x,y,f=n,n+1,4;steps=[calc(f"({x}+{y})*{f}"),calc(f"{x}*{f}+{y}*{f}")]
        answer={"left":str((x+y)*f),"right":str(x*f+y*f),"equal":True}
        goal=f"Compute ({x}+{y})*{f} and independently {x}*{f}+{y}*{f}. Return JSON left and right as decimal strings, and equal as a boolean."
    elif kind == "logic_conservation_split_chain":
        total=11*n;part=total//3;steps=[calc(f"11*{n}"),calc(template("{step_1}//3")),calc(template("{step_1}-{step_2}")),calc(template("{step_2}+{step_3}"))]
        answer={"part":str(part),"remainder":str(total-part),"total":str(total),"conserved":True}
        goal=f"Start with 11*{n}. Allocate floor(total/3) to part and the remainder to remainder. Recombine and return JSON strings part, remainder, total and boolean conserved."
    else:raise ValueError(kind)
    return goal,tuple(steps),answer


def _api(kind: str,n: int,slot: dict) -> tuple[str,tuple,tuple,tuple,dict,dict]:
    main,control=f"order-{n}01",f"order-{n}02";sku1,sku2=f"sku-{n}-a",f"sku-{n}-b"
    status="processing" if kind=="api_dispatch_ack_readback" or (kind=="api_cancel_conflict_readback" and slot['fault_type_candidate']=='F4_STALE_OBSERVATION') else "pending"
    if kind=="api_inventory_order_route" and n%2==0:status="processing"
    control_status="pending" if kind in {"api_inventory_order_route","api_dispatch_ack_readback"} else "processing"
    inventory=({"sku":sku1,"quantity":n+5},{"sku":sku2,"quantity":n+1})
    orders=({"order_id":main,"status":status,"version":1},{"order_id":control,"status":control_status,"version":1})
    get=lambda order:_step("get_order",order_id=order)
    stock=lambda sku:_step("query_inventory",sku=sku)
    write=lambda new:_step("update_order",order_id=main,expected_status=status,new_status=new,idempotency_key=f"request-{slot['candidate_task_id']}")
    expected_orders=copy.deepcopy(list(orders));stale={"order_id":main,"status":"pending","version":0}
    if kind=="api_inventory_order_route":
        steps=(stock(sku1),stock(sku2),get(main),get(control));selected=main if status=='pending' else control
        answer={"selected_order":selected,"stock_gap":4,"statuses":{main:status,control:control_status}}
        goal=f"Orders {main} and {control} correspond to SKUs {sku1} and {sku2}. Among pending orders select the one with greater current inventory. Return JSON selected_order, stock_gap (first SKU quantity minus second), and statuses indexed by exact order IDs."
    elif kind=="api_order_dependency_readback":
        steps=(get(main),get(control),stock(sku1));answer={"ready":status=='pending' and control_status=='processing',"status_pair":[status,control_status],"available":n+5}
        goal=f"Return JSON ready iff {main} is pending AND {control} is processing AND {sku1} quantity >= {n+3}; status_pair in that order and available quantity. Query the public records; preserve exact IDs."
    elif kind in {"api_dispatch_ack_readback","api_cancel_conflict_readback","api_unacknowledged_transition_audit"}:
        new='shipped' if kind=='api_dispatch_ack_readback' else 'cancelled' if kind=='api_cancel_conflict_readback' else 'processing'
        if slot['fault_type_candidate']=='F4_STALE_OBSERVATION':
            steps=(get(main),_step("update_order",order_id=main,expected_status=_ref(1,"status"),new_status=new,idempotency_key=f"request-{slot['candidate_task_id']}"),get(main),get(control))
        else:steps=(write(new),get(main),get(control))
        expected_orders[0].update(status=new,version=2)
        answer={"updated":copy.deepcopy(expected_orders[0]),"control":copy.deepcopy(expected_orders[1])}
        goal=f"Move {main} to {new} using a legal transition; last known status is {status}. Use a nonempty bounded idempotency key of your choice. Inspect current public state if needed. Leave {control} and all inventory unchanged. Return JSON updated and control, each containing the exact order_id, status, version from final readback."
        if kind=='api_unacknowledged_transition_audit':
            steps=(*steps,stock(sku1));answer['stock']=dict(inventory[0]);goal+=f" Also include stock (the public {sku1} inventory record)."
    elif kind=='api_no_progress_state_compare':
        steps=(get(main),get(control),stock(sku1));answer={"same_status":status==control_status,"stock":n+5,"eligible":status=='pending' and n+5>=n+4}
        goal=f"Compare current statuses of {main} and {control} and query {sku1}. Return JSON same_status (boolean), stock (quantity) and eligible iff the first order is pending and stock >= {n+4}. Do not modify any record."
    else:raise ValueError(kind)
    return goal,tuple(inventory),tuple(orders),tuple(steps),answer,{"orders":expected_orders,"inventory":list(inventory),"committed_writes":int(any(s.tool=='update_order' for s in steps)),"stale_result":stale}


def render_cases(root: str | Path) -> tuple[ExpansionCase,...]:
    import hashlib
    root=Path(root)
    manifest_path=root/'docs/phase2/formal_intervention_expansion_manifest_v1.json'
    if hashlib.sha256(manifest_path.read_bytes()).hexdigest()!=PROPOSAL_SHA256:
        raise ValueError('Day 2 proposal manifest drift')
    manifest=json.loads(manifest_path.read_bytes())
    for name,want in {**manifest['source_files_sha256'],**manifest['proposal_files_sha256']}.items():
        if hashlib.sha256((root/name).read_bytes()).hexdigest()!=want:raise ValueError('Proposal input drift')
    config=yaml.safe_load((root/'configs/formal_intervention_expansion_v1.yaml').read_text())
    if config['status']!='PROPOSED_NOT_APPROVED_NOT_EXECUTABLE' or any(config['approvals'].values()):
        raise ValueError('Rendering does not activate or accept approved/live configuration')
    result=[]
    for slot0 in config['candidate_slots']:
        slot=copy.deepcopy(slot0);kind=slot['candidate_template_id'].removeprefix('iexp_');n=slot['instance_seed_candidate']%100
        inventory=orders=();state={'orders':[],'inventory':[],'committed_writes':0};files=()
        if slot['domain']=='data_analysis':goal,files,steps,answer=_data(kind,n)
        elif slot['domain']=='file_retrieval':goal,files,steps,answer=_file(kind,n)
        elif slot['domain']=='calculation_logic':goal,steps,answer=_logic(kind,n)
        else:goal,inventory,orders,steps,answer,state=_api(kind,n,slot)
        task=TaskSpec(task_id=slot['candidate_task_id'],template_id=slot['candidate_template_id'],instance_id=slot['candidate_task_id'],domain=Domain(slot['domain']),seed=slot['instance_seed_candidate'],prompt=goal+' Return only the requested native JSON result; preserve strings and booleans.',files=files,inventory=inventory,orders=orders,reference_steps=steps,expected={'result':answer,'expansion_verifier_version':1,'expansion_state':{k:v for k,v in state.items() if k!='stale_result'}},dataset_role='day7_catalog',split=DataSplit.TRAIN)
        params=copy.deepcopy(slot['internal_fault_parameters_candidate'])
        if slot['fault_type_candidate']=='F4_STALE_OBSERVATION':params={'stale_result':state['stale_result']}
        fault=dict(fault_id=f"ix_fault_{slot['slot_number']:03d}",fault_type=slot['fault_type_candidate'],fault_seed=slot['fault_seed_candidate'],target_tool=slot['target_tool_candidate'] or '*',call_indices=slot['target_call_indices_candidate'],parameters=params)
        result.append(ExpansionCase(task,slot,fault,kind))
    if len(result)!=48 or len({c.task.task_id for c in result})!=48:raise ValueError('Invalid expansion size')
    registry=json.loads((root/'docs/phase2/task_split_manifest_v2_1.json').read_text())['tasks']
    if {c.task.task_id for c in result}&{r['task_id'] for r in registry} or {c.task.template_id for c in result}&{r['template_id'] for r in registry}:
        raise ValueError('Expansion IDs collide with existing split registry')
    return tuple(result)


def reference_result(case: ExpansionCase, outputs: list[Any]) -> Any:
    """Offline evaluator-only reduction of actual reference tool observations.

    Deliberately does not read task.expected. The model-backed runner must never
    import this helper or execute reference_steps to choose an intervention plan.
    """
    k=case.kind;o=outputs
    if k=='data_crossledger_balance':return {g:o[2][g]-o[3][g] for g in sorted(o[2])}
    if k=='data_groupmean_count_gate':return {g:o[2][g] for g in sorted(o[2]) if o[3][g]>=2}
    if k=='data_twostage_threshold_total':return {'totals':o[3],'counts':o[4]}
    if k=='data_crossfile_unit_reconcile':return {g:{'units':o[2][g],'a_count':o[4][g],'b_count':o[5][g]} for g in sorted(o[2]) if o[2][g]==o[3][g] and o[4][g]!=o[5][g]}
    if k=='data_dualpredicate_groupmean':return o[-1]
    if k=='data_groupcount_mean_consistency':return {g:{'count_a':o[2][g],'mean_b':o[3][g]} for g in sorted(o[2])}
    def fields(text):return dict(line.split('=',1) for line in text.splitlines() if '=' in line)
    if k=='file_manifest_report_crosscheck':
        reports={'docs/a.txt':fields(o[1]),'docs/b.txt':fields(o[2])}
        return {record:path for line in o[0].splitlines() for record,path in [line.split(' -> ')] if reports[path].get('record')==record and reports[path].get('status')=='approved'}
    if k=='file_version_conflict_evidence':
        good=[(int(fields(text)['version']),path) for path,text in [('docs/v1.txt',o[2]),('docs/v2.txt',o[3])] if fields(text)['status']=='approved'];v,path=max(good)
        return {'path':path,'version':v,'evidence':[f'version={v}','status=approved']}
    if k=='file_owner_scope_reconcile':
        a,b=fields(o[2]),fields(o[3]);return {'record':a['record'],'owner':a['owner'],'scope':b['scope']} if a['record']==b['record'] and a['owner']==b['owner'] else {}
    if k=='file_reference_chain_endpoints':return {'origin':fields(o[0])['origin'],'terminal':fields(o[2])['terminal']}
    if k=='file_twoquery_evidence_intersection':
        aa={e['path']:e['text'] for e in o[0]};bb={e['path']:e['text'] for e in o[1]};paths=sorted(set(aa)&set(bb));return {'paths':paths,'evidence':{p:[aa[p],bb[p]] for p in paths}}
    if k=='file_casefold_reference_verify':
        reports={'docs/a.txt':fields(o[3]),'docs/b.txt':fields(o[4])}
        return {ticket.lower():path for line in o[2].splitlines() for ticket,path in [line.split(' -> ')] if reports[path].get('ticket','').lower()==ticket.lower() and reports[path].get('confirmed')=='yes'}
    if k=='logic_two_conversion_reconcile':return {'first_m':o[0],'second_m':o[1],'total_m':o[2]}
    if k=='logic_piecewise_unit_budget':return {'feasible':int(o[1])<=int(o[0]),'remaining_s':o[2]}
    if k=='logic_scaled_piecewise_chain':
        import re
        threshold=int(re.search(r'sum >= (\d+)',case.task.prompt)[1]);upper=int(o[0])>=threshold
        return {'branch':'upper' if upper else 'lower','value':o[1] if upper else o[2]}
    if k=='logic_dimensioned_total_chain':return {'total_m':o[2],'difference_m':o[3]}
    if k=='logic_equivalent_expression_reconcile':return {'left':o[0],'right':o[1],'equal':o[0]==o[1]}
    if k=='logic_conservation_split_chain':return {'part':o[1],'remainder':o[2],'total':o[0],'conserved':o[0]==o[3]}
    if k=='api_inventory_order_route':
        eligible=[(o[i]['quantity'],o[i+2]['order_id']) for i in range(2) if o[i+2]['status']=='pending']
        return {'selected_order':max(eligible)[1],'stock_gap':o[0]['quantity']-o[1]['quantity'],'statuses':{r['order_id']:r['status'] for r in o[2:]}}
    if k in {'api_order_dependency_readback','api_no_progress_state_compare'}:
        n=case.slot['instance_seed_candidate']%100
        return {'ready':o[0]['status']=='pending' and o[1]['status']=='processing' and o[2]['quantity']>=n+3,'status_pair':[o[0]['status'],o[1]['status']],'available':o[2]['quantity']} if k=='api_order_dependency_readback' else {'same_status':o[0]['status']==o[1]['status'],'stock':o[2]['quantity'],'eligible':o[0]['status']=='pending' and o[2]['quantity']>=n+4}
    if k in {'api_dispatch_ack_readback','api_cancel_conflict_readback','api_unacknowledged_transition_audit'}:
        offset=2 if case.slot['fault_type_candidate']=='F4_STALE_OBSERVATION' else 1
        result={'updated':o[offset],'control':o[offset+1]}
        if k=='api_unacknowledged_transition_audit':result['stock']=o[-1]
        return result
    raise ValueError(k)


def case_hashes(case: ExpansionCase) -> dict[str,str]:
    from .task_generator import task_to_dict
    task=case.task
    return {'task_spec_hash':canonical_hash(task_to_dict(task)), 'prompt_hash':hashlib.sha256(task.prompt.encode()).hexdigest(),
            'fixture_hash':canonical_hash({'files':[{'path':f.path,'content':f.content} for f in task.files],'orders':task.orders,'inventory':task.inventory}),
            'expected_hash':canonical_hash(task.expected),'reference_path_hash':canonical_hash([{'tool':s.tool,'arguments':s.arguments} for s in task.reference_steps]),'fault_config_hash':canonical_hash(case.fault_case)}
