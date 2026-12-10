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

    def inspect(self, wire: dict) -> dict:
        limit = CONTEXT_WINDOW - OUTPUT_RESERVE - SAFETY_MARGIN
        receipt = dict(identity=self.identity, wire_hash=render_hash(wire), context_window=CONTEXT_WINDOW,
                       prompt_limit=limit, output_reserve=OUTPUT_RESERVE, safety_margin=SAFETY_MARGIN,
                       prompt_tokens=None, reason="tokenizer_identity_unavailable")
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


def load_pinned_meter(directory: Path, profile: dict, calibration: list[tuple[dict, int]]) -> ContextMeter:
    """Load only a locally pinned tokenizer bundle. The caller owns the trusted profile."""
    from importlib.metadata import version
    files = profile["files"]
    required = {"tokenizer.json", "tokenizer_config.json", "chat_template.jinja"}
    if not required.issubset(files) or any(Path(name).name != name for name in files):
        raise ValueError("incomplete_tokenizer_identity")
    actual = {p.name for p in directory.iterdir()}
    if actual != set(files):
        raise ValueError("unexpected_tokenizer_bundle_members")
    for name, expected in files.items():
        path = directory / name
        if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("tokenizer_hash_mismatch")
    for package in ("transformers", "tokenizers", "jinja2"):
        if version(package) != profile["versions"][package]:
            raise ValueError("tokenizer_renderer_version_mismatch")
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(str(directory), local_files_only=True, trust_remote_code=False)
    template = (directory / "chat_template.jinja").read_text()
    content_format = profile["content_format"]
    if content_format not in ("string", "openai"):
        raise ValueError("unverified_chat_content_format")
    def count(wire):
        messages = wire["messages"]
        if content_format == "string":
            messages = [{**m, "content": "\n".join(block["text"] for block in m["content"])}
                        if isinstance(m["content"], list) else m for m in messages]
        return len(tokenizer.apply_chat_template(messages, tools=wire["tools"],
            chat_template=template, tokenize=True, add_generation_prompt=True, **wire["chat_template_kwargs"]))
    if not {7232, 2581}.issubset(n for _, n in calibration) or any(count(w) != n for w, n in calibration):
        raise ValueError("C4_prompt_calibration_mismatch")
    identity = hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()
    return ContextMeter(identity, count)
