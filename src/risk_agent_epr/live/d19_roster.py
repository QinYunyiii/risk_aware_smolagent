"""D19 one-batch roster, using the existing authorized worker and typed public tools."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import time
from pathlib import Path

from risk_agent.benchmark.task_generator import task_to_dict
from risk_agent.collection.final_answer_contract import wire_for_domain
from risk_agent_epr.integration.d16_planner import FINAL
from risk_agent_epr.integration.d19_branch import Planner
from risk_agent_epr.integration.d19_provenance import Policy
from risk_agent_epr.integration.d19_view import view
from risk_agent_epr.integration.proposal import public_tools
from risk_agent_epr.models import digest
from . import d15
from .c6_offline import read
from .contracts import D18, D19, ACTIONS, ORDER, require, sha
from .d19_protocol import PARENT, budget, remaining, can_start
from .d19_tasks import index, instance, schedule, DATA_SEED, ORDER_SEED
from .pilot_clock import clock_policy

PREVIOUS = "347a7f85ca4b81c062119b48a97952560d3babcfcc234d6c2249ab8b7e477f10"
INPUTS = "docs/phase2/audits/p2_d19_offline_inputs.json"
INPUT_SHA = "149bafc19f86b694ac6e24f9d582a54f11b4074567a921748045f7965f70ba18"
FREEZE = "runs/phase2_p2_d19_offline/final_01/freeze/freeze.json"
FREEZE_SHA = "d9254152a0a1d95a3f4a048801db80769424b4de7ba767b2ed2f00c44ab5329a"
ARMS = {"EPR":"C","EPR_D":"D","EPR_E":"E"}
MECHANISM = tuple(ARMS)
SCOPE = "p2_d19_controls_v1"


def limits():
    from .pilot import batch_limits
    return {**batch_limits(24),**budget(),"wall_seconds":18000}


def contract(root):
    return dict(arms={a:dict(prompt=hashlib.sha256(Planner(root,Policy(a,"declaration")).prompt.encode()).hexdigest(),
                         reuse=Policy(a,"declaration").reuse,strong=Policy(a,"declaration").strong)
                      for a in ARMS.values()},final_sha256=hashlib.sha256(FINAL.encode()).hexdigest(),
                inputs=INPUT_SHA,design=sha(root/"configs/p2_d19_offline_design.json"),freeze=FREEZE_SHA,
                audit=sha(root/"docs/phase2/audits/p2_d19_offline_review.json"),
                analysis=sha(root/"docs/phase2/p2_d19_pilot.md"))


def budget_for(base, arms):
    return {**base,"cohort_maximum":PARENT[arms].copy(),"derivation":"Source once plus arm-specific residual reservations",
            "full_pairing_guaranteed":False,"original_protocol_not_changed":False}


def expand(root,manifest):
    require(sha(root/D18.manifest)==PREVIOUS and sha(root/INPUTS)==INPUT_SHA
            and read(root/INPUTS)["items"]==index() and sha(root/FREEZE)==FREEZE_SHA,"d19_frozen_inputs")
    prior = read(root/D18.manifest)
    old = manifest.pop("task")
    ids = set(prior["excluded_historical_task_ids"]) | {old["task_id"]} | {r["task"]["task_id"] for r in prior["roster"]}
    manifest["excluded_historical_task_ids"] = sorted(ids)
    proto = contract(root)
    design = d15.controls()
    design["evaluator_only_fault"].update(configurations=[instance(s.slot)[2] for s in schedule()],
           schedule=[dict(slot=s.slot,fault_type=s.fault,filter_index=s.position) for s in schedule()])
    template = manifest.pop("prompt_hashes")
    manifest.pop("tool_schema_hash")
    template.update(epr_final_answer=proto["final_sha256"],epr_candidate=proto["arms"]["C"]["prompt"])
    manifest["entry"].update(confirmation_scope="one_fixed_batch_shared_infrastructure",
                              module="risk_agent_epr.live.pilot_host.run")
    base = manifest["budget"]
    manifest.update(batch_id=manifest["run_id"],roster=[],parameter_seed=DATA_SEED,order_seed=ORDER_SEED,
                   batch_limits=limits(),input_row_counts=[r.size for r in schedule()],input_index_sha256=INPUT_SHA,
                   analysis_plan_sha256=proto["analysis"],preconnect_clock=clock_policy(),epr_request_contract=proto,
                   analysis_unit="same eligible CP within assigned cohort",execution_order={"ABC":list(ORDER),"CDE":list(MECHANISM)},
                   budget={k:budget_for(base,k) for k in PARENT},proposed_grant_validity_seconds=18000,
                   batch_stop="Stop on any infrastructure, clock, authorization, quota, accounting, integrity or cleanup failure.",
                   **design)
    for s in schedule():
        task,bound,fault = instance(s.slot)
        public = view(bound.public_task,public_tools(bound),"unbound")
        require(task.task_id not in ids and task.split.value=="train","d19_unique_train")
        ids.add(task.task_id)
        spec = dict(task_id=task.task_id,template_id=task.template_id,domain=task.domain.value,split="train",
                public_goal=task.prompt,instance_parameter_n=s.seed,task_spec_hash=digest(task_to_dict(task)),
                fixture_hash=digest([asdict(f) for f in task.files]),answer_contract_hash=bound.digest,
                public_task_view_hash=public.view_hash,fault_config_hash=digest(fault),source_fault_public_input=False,
                template_seen_before=False,new_instance_not_independent_template_test=True)
        order = manifest["execution_order"][s.arms]
        hashes = {**template, "source_goal":hashlib.sha256(task.prompt.encode()).hexdigest(),
                  "epr_by_phase":{a:proto["arms"][ARMS[a]]["prompt"] for a in order if a in ARMS}}
        manifest["roster"].append(dict(slot=s.slot,run_id=f"{manifest['run_id']}_{s.slot:02d}",task=spec,
                  tool_schema_hash=digest(wire_for_domain(task.domain,bound)),prompt_hashes=hashes,
                  filter_index=s.position,fault_type=s.fault,cohort=s.arms,execution_order=order,
                  actions=list(ACTIONS) if s.arms=="ABC" else ["EPR"],budget=manifest["budget"][s.arms]))
    for key in ("model","verifier","identity_requirements","connection_limits","inference_policy",
                "preconnect_clock","renderer_limits","proposed_grant_validity_seconds","source_eligibility","checkpoint"):
        require(manifest[key]==prior[key],"d19_inherited_controls:"+key)


def check(batch):
    require(batch["batch_limits"]==limits() and batch["input_index_sha256"]==INPUT_SHA
            and len(batch["roster"])==24,"d19_limits")
    for row,s in zip(batch["roster"],schedule(),strict=True):
        require(row["slot"]==s.slot and row["cohort"]==s.arms and row["fault_type"]==s.fault
                and row["filter_index"]==s.position and row["task"]["template_id"]==s.template
                and tuple(row["execution_order"])==(ORDER if s.arms=="ABC" else MECHANISM)
                and row["budget"]["cohort_maximum"]==PARENT[s.arms]
                and row["actions"]==(list(ACTIONS) if s.arms=="ABC" else ["EPR"]),"d19_cell")


def controls(batch):
    from .pilot_delegation import CONTROLS
    return digest(dict(schema=SCOPE,fields={k:batch[k] for k in CONTROLS},requests=batch["epr_request_contract"],
                       rows=[{k:v for k,v in row.items() if k!="run_id"} for row in batch["roster"]],
                       limits=batch["batch_limits"],analysis=batch["analysis_plan_sha256"]))


def time_check(scope, *, preflight):
    elapsed = (datetime.now(timezone.utc)-datetime.fromisoformat(scope["issued_at"])).total_seconds()
    mono = (time.monotonic_ns()-scope["issued_monotonic_ns"])/1e9
    left = remaining(utc_elapsed=elapsed,monotonic_elapsed=mono)
    require(mono>=8 and can_start(left,preflight=preflight),"d19_cleanup_reserve")
    return left


def cap_meter(meter, manifest):
    """Include context refusals. Every inspection consumes one of the member RPCs."""
    maximum = 15 if manifest["cohort"]=="CDE" else 21
    inspect = meter.inspect
    def bounded(wire):
        require(meter.lease.live_count < maximum, "d19_member_rpc_limit")
        return inspect(wire)
    meter.inspect = bounded
