"""Model layer — a thin, provider-swappable client for the agents.

The arena talks to a model only through :class:`LLMClient`. Two backends ship:

* :class:`AnthropicClient` — the real one, wrapping the Anthropic Messages API
  and its tool-use loop. The ``anthropic`` package is imported lazily, so the
  rest of the arena works without it installed.
* :class:`DryRunClient` — deterministic, no network, no spend, no API key. It
  returns a plain end-of-turn message and never calls a tool, so you can
  exercise the whole pipeline (lab, referee, scoreboard) for free.

Model IDs are confirmed against the live docs: the default is ``claude-sonnet-5-6``
(best speed/intelligence balance for an agentic loop); ``claude-opus-5-6`` and
``claude-fable-5-2`` are available for harder play. A local model could be slotted
in later as a third backend implementing the same interface.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Protocol


DEFAULT_MODEL = "claude-sonnet-5-6"


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall]
    stop_reason: str
    # The assistant content blocks, verbatim, to append to the transcript on the
    # next request (the tool-use loop requires echoing them back unchanged).
    assistant_content: list[dict[str, Any]] = field(default_factory=list)


class LLMClient(Protocol):
    def complete(
        self,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        max_tokens: int = 4096,
        temperature: float = 0.4,
    ) -> LLMResponse: ...


class DryRunClient:
    """A no-op client: no network, no key, no spend. Never calls a tool."""

    def __init__(self, note: str = "dry-run: no model call made"):
        self.note = note
        self.calls = 0

    def complete(self, system, messages, tools, max_tokens=4096, temperature=0.4) -> LLMResponse:
        self.calls += 1
        return LLMResponse(text=self.note, tool_calls=[], stop_reason="end_turn")


class AnthropicClient:
    """Real client over the Anthropic Messages API."""

    def __init__(self, model: str = DEFAULT_MODEL, api_key: str | None = None):
        self.model = model
        self._api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self._api_key:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. Export it, or run the arena with "
                "--dry-run to exercise the pipeline without any model calls."
            )
        try:
            import anthropic  # lazy: only needed for real runs
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "The 'anthropic' package is not installed. `pip install anthropic` "
                "or run with --dry-run."
            ) from exc
        self._client = anthropic.Anthropic(api_key=self._api_key)

    def complete(self, system, messages, tools, max_tokens=4096, temperature=0.4) -> LLMResponse:
        resp = self._client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system,
            messages=messages,
            tools=tools or [],
        )
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        assistant_content: list[dict[str, Any]] = []
        for block in resp.content:
            btype = getattr(block, "type", None)
            if btype == "text":
                text_parts.append(block.text)
                assistant_content.append({"type": "text", "text": block.text})
            elif btype == "tool_use":
                tool_calls.append(ToolCall(id=block.id, name=block.name, input=dict(block.input)))
                assistant_content.append(
                    {"type": "tool_use", "id": block.id, "name": block.name, "input": dict(block.input)}
                )
        return LLMResponse(
            text="\n".join(text_parts).strip(),
            tool_calls=tool_calls,
            stop_reason=resp.stop_reason or "end_turn",
            assistant_content=assistant_content,
        )


def make_client(model_cfg: dict, dry_run: bool = False) -> LLMClient:
    """Build a client from the ``model:`` block of arena.yaml."""
    if dry_run:
        return DryRunClient()
    provider = (model_cfg.get("provider") or "anthropic").lower()
    if provider == "anthropic":
        return AnthropicClient(model=model_cfg.get("name", DEFAULT_MODEL))
    raise ValueError(f"unknown model provider {provider!r} (try 'anthropic', or --dry-run)")


def tool_result_message(results: list[tuple[str, str, bool]]) -> dict[str, Any]:
    """Build the user message that answers a batch of tool calls.

    ``results`` is a list of (tool_use_id, content, is_error). Per the API, the
    tool_result blocks must come first in the content array and each tool_use
    must be answered. Tool output is untrusted data (it reflects target and
    attacker-controlled bytes) and is kept inside tool_result blocks.
    """
    blocks: list[dict[str, Any]] = []
    for tool_use_id, content, is_error in results:
        block: dict[str, Any] = {"type": "tool_result", "tool_use_id": tool_use_id, "content": content}
        if is_error:
            block["is_error"] = True
        blocks.append(block)
    return {"role": "user", "content": blocks}
