"""Read-only calibration and provenance from the frozen C4 public decision boundary."""
from __future__ import annotations

from dataclasses import dataclass, replace
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from risk_agent.agent.agent_state_adapter import canonical_hash, deserialize_chat_message
from risk_agent_epr.ledger import EvidenceLedger
from risk_agent_epr.models import PublicEvent, canonical, digest
from .context import PublicContext, compact_projection, public_view
from .context_budget import ContextMeter, load_pinned_meter, wire_input
from .planner import planning_messages

RUN = "runs/phase2_p2_d10c_prospective/p2_d10c4_prospective_single_20261209_001"
ROOT_SHA = "ffd81a394ba2622d5cc49765434b3857144909aff964121a152e65fe7e01c51b"


def read(path):
    return json.loads(path.read_bytes())


def verify_inventory(run: Path) -> dict:
    root_manifest = run / "artifact_manifest.json"
    if hashlib.sha256(root_manifest.read_bytes()).hexdigest() != ROOT_SHA:
        raise ValueError("C4_root_manifest_mismatch")
    members = read(root_manifest)
    if {p.relative_to(run).as_posix() for p in run.rglob("*") if p.is_file()} != set(members) | {root_manifest.name}:
        raise ValueError("C4_membership_changed")
    count = 0
    for manifest in run.rglob("artifact_manifest.json"):
        for name, spec in read(manifest).items():
            data = (manifest.parent / name).read_bytes()
            if len(data) != spec["size_bytes"] or hashlib.sha256(data).hexdigest() != spec["sha256"]:
                raise ValueError("C4_manifest_member_mismatch")
        count += 1
    return dict(manifests=count, files=len(members)+1, root_sha256=ROOT_SHA)


@dataclass
class HistoricalInputs:
    source: dict
    legacy: dict
    option_a: dict
    option_b: dict
    compact: dict
    components: dict
    calibration: list


def historical_inputs(root: Path) -> HistoricalInputs:
    run = root / RUN
    verify_inventory(run)
    epr = run / "collection/EPR"
    checkpoint = next(run.glob("collection/source/*/checkpoints/cp_*"))
    state = read(checkpoint / "agent/agent_state.json")["payload"]
    request, = read(epr / "model_requests.json")
    context_record = read(epr / "epr_audit.jsonl")["value"]
    body = context_record["public"]
    tools = [SimpleNamespace(**v) for v in request["public_tool_schemas"]]
    answer = next(t.inputs["answer"] for t in tools if t.name == "final_answer")
    contract = SimpleNamespace(schema={k: v for k, v in answer.items() if k != "description"})
    model = SimpleNamespace(**state["model"], kwargs=state["model"]["generation"])
    def packet(messages, declared, choice):
        return wire_input(messages, declared, contract, model, choice)
    prefix = state["canonical_next_model_input"]
    if canonical_hash(prefix) != body["source_prefix_hash"] or prefix != request["messages"][:-1]:
        raise ValueError("C4_prefix_mismatch")
    view = public_view(SimpleNamespace(**body["public_task"]), tools[:-1], checkpoint.name)
    ledger = EvidenceLedger(view, checkpoint_id=checkpoint.name)
    action = state["memory"]["steps"][1]
    call, = action["tool_calls"]
    entry, = read(checkpoint / "runtime/tool_history.json")
    ledger.append(PublicEvent.create(call["id"], 1, action["step_number"], entry["tool_name"],
        entry["tool_arguments"], entry["tool_result"], error=entry["error_type"] is not None,
        source_ref=checkpoint.name+":source_tool:1"))
    if digest(ledger.export()) != digest(body["evidence"]):
        raise ValueError("C4_evidence_mismatch")
    compact = compact_projection(body, ledger, prefix)
    ctx = PublicContext(view, canonical(prefix), canonical(body), canonical(context_record["hashes"]), canonical(compact))
    logical = [deserialize_chat_message(m) for m in request["messages"]]
    choice = {"type": "function", "function": {"name": "epr_candidate_plan"}}
    legacy = packet(logical, tools, choice)
    dynamic = read(run / "actual_dynamic_schema.json")
    if canonical_hash(legacy["tools"]) != dynamic["wire_schema_hash"]:
        raise ValueError("C4_wire_schema_mismatch")
    system, user = planning_messages(ctx)
    original_epr_prompt, marker, _ = logical[-1].content[0]["text"].partition("PUBLIC EPR CONTEXT\n")
    if not marker:
        raise ValueError("C4_legacy_planning_context_missing")
    appended = replace(logical[-1], content=[{"type": "text", "text": original_epr_prompt+marker+ctx.planning_json}])
    source_messages = [deserialize_chat_message(m) for m in action["model_input_messages"]]
    source = packet(source_messages, tools[:-1], "required")
    wire_receipt, = read(checkpoint.parents[1] / "wire.json")
    if canonical_hash(source["messages"]) != wire_receipt["sdk_messages_hash"] or canonical_hash(source["tools"]) != wire_receipt["sdk_tool_schema_hash"]:
        raise ValueError("C4_source_wire_mismatch")
    calibrations = [(source, 2581), (legacy, 7232)]
    for branch in sorted((run / "collection/branches").iterdir()):
        requests = read(branch / "model_requests.json")
        rows = read(branch / "production_wire_audit.json")
        for recorded, wire in zip(requests, rows, strict=True):
            msgs = [deserialize_chat_message(m) for m in recorded["messages"]]
            other = packet(msgs, tools[:-1], "required")
            if (canonical_hash(other["messages"]), canonical_hash(other["tools"])) != (
                    wire["sdk_messages_hash"], wire["sdk_tool_schema_hash"]):
                raise ValueError("C4_original_branch_wire_mismatch")
            calibrations.append((other, recorded["prompt_tokens"]))
    # Ordered template differences; re-render on every boundary (role merging and BPE matter).
    empty = {"role": "user", "content": [{"type": "text", "text": ""}]}
    base = {**legacy, "messages": [empty], "tools": []}
    stages = {"template_and_empty_user": base,
              "system": {**base, "messages": [legacy["messages"][0], empty]}}
    for label, msgs in (("task", logical[:2]), ("source_history", logical[:-1]),
                        ("planning_instruction", [*logical[:-1], replace(appended, content=[{"type":"text","text":original_epr_prompt}])])):
        stages[label] = {**packet(msgs, tools, choice), "tools": []}
    option_a = packet([*logical[:-1], appended], tools, choice)
    option_b = packet([system, user], tools, choice)
    brief = replace(user, content=[{"type":"text","text":body["public_task"]["prompt"]}])
    b_stages = {"template_and_empty_user":base, "planning_system":{**base, "messages":[option_b["messages"][0], empty]},
                "task": {**packet([system, brief], tools, choice), "tools":[]}}
    components = {}
    for name, wire, prefix_stages in (("legacy", legacy, stages), ("option_a", option_a, stages),
                                       ("option_b", option_b, b_stages)):
        components[name] = {**prefix_stages, "public_context": {**wire, "tools":[]},
            "original_six_tools": {**wire, "tools":wire["tools"][:-1]}, "candidate_tool":wire}
    return HistoricalInputs(source, legacy, option_a, option_b, compact, components, calibrations)


def measure_options(inputs: HistoricalInputs, meter: ContextMeter) -> dict:
    if meter.count is None:
        return dict(status="BLOCKED_TOKENIZER_IDENTITY", legacy_provider_tokens=7232,
                    component_tokens=None, option_a=None, option_b=None)
    totals, components = {}, {}
    for variant, stages in inputs.components.items():
        previous = 0
        deltas = {}
        for label, wire in stages.items():
            current = meter.count(wire)
            deltas[label] = current - previous
            previous = current
        totals[variant] = previous
        components[variant] = deltas
    return dict(identity=meter.identity, component_order={k:list(v) for k,v in components.items()},
                component_tokens=components, **totals)


def historical_tokenizer_identity(root: Path, *, identity_observation: Path | None = None) -> dict:
    """Trust only the immutable, previously audited historical SSH observations."""
    run = root / RUN
    verify_inventory(run)
    prepared = read(run / "preflight/epoch_01/prepare/stdout.raw")["metadata"]
    refreshed = read(next(run.glob("preflight/epoch_01/*/refresh/stdout.raw")))["metadata"]
    if any(m["worker_id"] != "worker-0" or m["model_id"] != "Qwen/Qwen3-8B" for m in (prepared, refreshed)):
        raise ValueError("historical_worker_model_mismatch")
    if prepared["worker_process_identity_sha256"] != refreshed["worker_process_identity_sha256"]:
        raise ValueError("historical_worker_process_mismatch")
    identity = prepared.get("tokenizer_identity")
    if identity is None and refreshed.get("tokenizer_identity") is None and identity_observation is not None:
        from .identity_observation import observation_profile
        return observation_profile(root, identity_observation, prepared, refreshed)
    if identity is None or identity != refreshed.get("tokenizer_identity"):
        raise ValueError("C4_tokenizer_identity_not_recorded_in_audited_SSH_observation")
    required = {"worker_id", "model_id", "worker_process_identity_sha256", "files", "versions",
                "content_format", "chat_template_source", "chat_template_sha256"}
    if set(identity) != required or any(identity[k] != prepared[k] for k in
            ("worker_id", "model_id", "worker_process_identity_sha256")):
        raise ValueError("historical_tokenizer_identity_incomplete")
    if set(identity["versions"]) != {"transformers", "tokenizers", "jinja2"}:
        raise ValueError("historical_renderer_versions_incomplete")
    return identity


def meter_from_profile(root: Path, bundle: Path, profile_file: Path, trusted_sha: str | None = None, *,
                       identity_observation: Path | None = None) -> ContextMeter:
    raw = profile_file.read_bytes()
    if trusted_sha is not None and hashlib.sha256(raw).hexdigest() != trusted_sha:
        raise ValueError("tokenizer_profile_hash_mismatch")
    # A matching caller-supplied digest is only a transport-integrity check.
    if identity_observation is None:
        historical_tokenizer_identity(root)
    else:
        historical_tokenizer_identity(root, identity_observation=identity_observation)
    inputs = historical_inputs(root)
    return load_pinned_meter(bundle, json.loads(raw), inputs.calibration, historical_evidence_root=root,
                             identity_observation=identity_observation)
