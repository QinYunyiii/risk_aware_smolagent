"""A scripted Provider, never a replacement Agent/runner or a live client."""
from __future__ import annotations

import copy
from typing import Any, Callable, Sequence

from smolagents.models import ChatMessage, ChatMessageToolCall, ChatMessageToolCallFunction, Model
from smolagents.monitoring import TokenUsage


class OwnedOfflineClient:
    max_retries = 0
    base_url = "offline://fixture"
    timeout = 30.0

    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


def tool_message(name: str, arguments: dict[str, Any], call_id: str) -> ChatMessage:
    return ChatMessage(role="assistant", content=None, tool_calls=[ChatMessageToolCall(
        id=call_id, type="function", function=ChatMessageToolCallFunction(name=name, arguments=arguments))],
        token_usage=TokenUsage(input_tokens=24, output_tokens=12))


class OfflineScriptedModel(Model):
    """Scripts receive only actual public messages and schemas, not TaskSpec.

    Scripts and costs are fixtures, not Qwen predictions or performance estimates.
    Class identity is stable across independently created Source/branch clients.
    """

    def __init__(self, script: Sequence[ChatMessage | Exception | Callable[..., ChatMessage]]) -> None:
        super().__init__(model_id="Qwen/Qwen3-8B", temperature=0.0, max_tokens=1024,
                         seed=20261118, extra_body={"chat_template_kwargs": {"enable_thinking": False}})
        self.client = OwnedOfflineClient()
        self.script = list(script)
        self.received: list[Any] = []

    def generate(self, messages: Any, **kwargs: Any) -> ChatMessage:
        if self.client.closed:
            raise RuntimeError("owned offline client is closed")
        self.received.append(copy.deepcopy(messages))
        if not self.script:
            raise RuntimeError("offline fixture script exhausted (not retried)")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        response = item(messages, **kwargs) if callable(item) else copy.deepcopy(item)
        if response.token_usage is None:
            response.token_usage = TokenUsage(input_tokens=24, output_tokens=12)
        response.raw = {"id": f"offline-{len(self.received)}", "model": self.model_id,
            "usage": {"prompt_tokens": response.token_usage.input_tokens,
                      "completion_tokens": response.token_usage.output_tokens,
                      "total_tokens": response.token_usage.input_tokens + response.token_usage.output_tokens},
            "choices": [{"finish_reason": "tool_calls", "message": response.dict()}]}
        return response
