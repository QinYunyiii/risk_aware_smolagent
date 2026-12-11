"""EPR admission for one complete model input, separate from cumulative quotas."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
from typing import Callable

from smolagents.models import get_clean_message_list, tool_role_conversions
from risk_agent.collection.final_answer_contract import typed_wire_tools

CONTEXT_WINDOW = 8192
OUTPUT_RESERVE = 1024
SAFETY_MARGIN = 512


class ContextBlocked(Exception):
    def __init__(self, receipt: dict):
        self.receipt = receipt
        super().__init__(receipt["reason"])


def wire_input(messages, tools, contract, model, choice: dict) -> dict:
    cleaned = get_clean_message_list(messages, role_conversions=getattr(model, "custom_role_conversions", None) or tool_role_conversions,
        convert_images_to_image_urls=True, flatten_messages_as_text=model.flatten_messages_as_text)
    return dict(messages=cleaned, tools=typed_wire_tools(tools, contract), tool_choice=choice,
                model=model.model_id, max_tokens=model.kwargs["max_tokens"],
                chat_template_kwargs=model.kwargs["extra_body"]["chat_template_kwargs"])


def render_hash(wire: dict) -> str:
    # Key order inside the tool declarations can affect Jinja tojson output.
    fields = ("messages", "tools", "tool_choice", "model", "max_tokens", "chat_template_kwargs")
    payload = json.dumps([wire[k] for k in fields], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class ContextMeter:
    identity: str
    count: Callable[[dict], int] | None
    historical_identity_verified: bool = False
    calibration_verified: bool = False
    calibration_records: tuple[tuple[str, int, int], ...] = ()
    measurement_evidence: dict | None = None

    def inspect(self, wire: dict) -> dict:
        limit = CONTEXT_WINDOW - OUTPUT_RESERVE - SAFETY_MARGIN
        receipt = dict(identity=self.identity, wire_hash=render_hash(wire), context_window=CONTEXT_WINDOW,
                       prompt_limit=limit, output_reserve=OUTPUT_RESERVE, safety_margin=SAFETY_MARGIN,
                       historical_identity_verified=self.historical_identity_verified,
                       calibration_verified=self.calibration_verified,
                       independent_server_attestation=False, future_live_preflight_required=True,
                       prompt_tokens=None, reason="tokenizer_identity_unavailable")
        if self.measurement_evidence is not None:
            receipt["measurement_scope"] = self.measurement_evidence["scope"]
        if self.count is None:
            raise ContextBlocked(receipt)
        try:
            measured = self.count(wire)
            if type(measured) is not int or measured < 0:
                raise ValueError("invalid_prompt_count")
        except Exception as exc:
            raise ContextBlocked({**receipt, "reason": "chat_template_render_failed",
                                  "exception_type": type(exc).__name__}) from exc
        receipt["prompt_tokens"] = measured
        if wire["max_tokens"] != OUTPUT_RESERVE or measured > limit:
            raise ContextBlocked({**receipt, "reason": "output_reserve_or_prompt_limit"})
        return {**receipt, "reason": "admitted"}


def fixture_meter() -> ContextMeter:
    """A defined lexical tokenizer and template for synthetic boundary tests only."""
    def count(wire):
        text = json.dumps([wire["tools"], wire["messages"], wire["chat_template_kwargs"], "assistant"],
                          ensure_ascii=False, separators=(",", ":"))
        return len(re.findall(r"\w+|[^\w\s]", text))
    return ContextMeter("SYNTHETIC_FIXTURE_TOKENIZER", count)


def load_pinned_meter(directory: Path, profile: dict, calibration: list[tuple[dict, int]], *,
                      historical_evidence_root: Path | None = None,
                      identity_observation: Path | None = None) -> ContextMeter:
    """Load only a locally pinned tokenizer bundle. The caller owns the trusted profile."""
    from importlib.metadata import version
    files = profile["files"]
    required = {"tokenizer.json", "tokenizer_config.json"}
    if not required.issubset(files) or any(Path(name).name != name for name in files):
        raise ValueError("incomplete_tokenizer_identity")
    actual = {p.name for p in directory.iterdir()}
    if actual != set(files):
        raise ValueError("unexpected_tokenizer_bundle_members")
    for name, expected in files.items():
        path = directory / name
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("tokenizer_hash_mismatch")
    if historical_evidence_root is None:
        raise ValueError("historical_worker_identity_required")
    from .c4_replay import historical_tokenizer_identity
    expected = (historical_tokenizer_identity(historical_evidence_root) if identity_observation is None else
                historical_tokenizer_identity(historical_evidence_root, identity_observation=identity_observation))
    if profile != expected:
        raise ValueError("profile_not_bound_to_historical_worker_identity")
    for package in ("transformers", "tokenizers", "jinja2"):
        if version(package) != profile["versions"][package]:
            raise ValueError("tokenizer_renderer_version_mismatch")
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(str(directory), local_files_only=True, trust_remote_code=False)
    source = profile["chat_template_source"]
    if source == "tokenizer_config.json#chat_template":
        template = json.loads((directory / "tokenizer_config.json").read_text())["chat_template"]
    elif source in files and Path(source).name == source:
        template = (directory / source).read_text()
    else:
        raise ValueError("effective_chat_template_source_unverified")
    if not isinstance(template, str) or hashlib.sha256(template.encode()).hexdigest() != profile["chat_template_sha256"]:
        raise ValueError("effective_chat_template_hash_mismatch")
    content_format = profile["content_format"]
    if content_format not in ("string", "openai"):
        raise ValueError("unverified_chat_content_format")
    def count(wire):
        messages = wire["messages"]
        if content_format == "string":
            messages = [{**m, "content": "\n".join(block["text"] for block in m["content"])}
                        if isinstance(m["content"], list) else m for m in messages]
        ids = tokenizer.apply_chat_template(messages, tools=wire["tools"], chat_template=template,
            tokenize=True, add_generation_prompt=True, return_dict=False, **wire["chat_template_kwargs"])
        if not isinstance(ids, list) or any(type(token) is not int for token in ids):
            raise ValueError("flat_token_ids_required")
        return len(ids)
    if len(calibration) != 12 or not {7232, 2581}.issubset(n for _, n in calibration):
        raise ValueError("C4_prompt_calibration_mismatch")
    records = tuple((render_hash(wire), expected_count, count(wire)) for wire, expected_count in calibration)
    if any(expected_count != actual for _, expected_count, actual in records):
        raise ValueError("C4_prompt_calibration_mismatch:"+json.dumps(records))
    for name, expected_sha in files.items():
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected_sha:
            raise ValueError("tokenizer_bundle_changed_during_calibration")
    identity = hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()
    if identity_observation is not None:
        if historical_tokenizer_identity(historical_evidence_root, identity_observation=identity_observation) != expected:
            raise ValueError("historical_identity_changed_during_calibration")
    return ContextMeter(identity, count, historical_identity_verified=True, calibration_verified=True,
                        calibration_records=records)
