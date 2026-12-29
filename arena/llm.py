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

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol


DEFAULT_MODEL = "claude-sonnet-5-6"
DEFAULT_OLLAMA_MODEL = "llama3.2:3b"   # small, tool-capable, ~2GB — runs on CPU
DEFAULT_OLLAMA_HOST = "http://localhost:11434"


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


# ── Ollama (free, local, no key) ──────────────────────────────────────────────

def _blocks_text(content: Any) -> str:
    """Flatten a string or a list of content blocks to plain text."""
    if isinstance(content, str):
        return content
    parts = []
    for b in content or []:
        if isinstance(b, dict) and b.get("type") == "text":
            parts.append(b.get("text", ""))
    return "\n".join(parts)


def to_ollama_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Anthropic tool schemas -> Ollama's OpenAI-style function schemas."""
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("input_schema", {"type": "object", "properties": {}}),
            },
        }
        for t in tools
    ]


def to_ollama_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Translate the arena's Anthropic-shaped transcript into Ollama messages.

    Ollama has no tool_use IDs, matching tool results to calls by order, so the
    synthetic IDs the arena uses are simply dropped here.
    """
    out: list[dict[str, Any]] = []
    for m in messages:
        role, content = m["role"], m["content"]
        if isinstance(content, str):
            out.append({"role": role, "content": content})
            continue
        if role == "assistant":
            text = _blocks_text(content)
            tool_calls = [
                {"type": "function", "function": {"name": b["name"], "arguments": b.get("input", {})}}
                for b in content if isinstance(b, dict) and b.get("type") == "tool_use"
            ]
            msg: dict[str, Any] = {"role": "assistant", "content": text}
            if tool_calls:
                msg["tool_calls"] = tool_calls
            out.append(msg)
        else:  # user turn — may carry tool_result blocks and/or text
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    c = b.get("content", "")
                    out.append({"role": "tool", "content": c if isinstance(c, str) else _blocks_text(c)})
            text = _blocks_text(content)
            if text:
                out.append({"role": "user", "content": text})
    return out


class OllamaClient:
    """Local model over Ollama's /api/chat. Free, offline, no API key."""

    def __init__(self, model: str = DEFAULT_OLLAMA_MODEL, host: str | None = None):
        self.model = model
        self.host = (host or os.environ.get("OLLAMA_HOST") or DEFAULT_OLLAMA_HOST).rstrip("/")

    def complete(self, system, messages, tools, max_tokens=4096, temperature=0.4) -> LLMResponse:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *to_ollama_messages(messages)],
            "tools": to_ollama_tools(tools or []),
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        data = json.dumps(payload).encode()
        req = urllib.request.Request(
            f"{self.host}/api/chat", data=data, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                body = json.loads(resp.read())
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Cannot reach Ollama at {self.host} ({exc}). Install it "
                f"(https://ollama.com) and run `ollama pull {self.model}`, or use --dry-run."
            ) from exc

        msg = body.get("message", {})
        text = msg.get("content", "") or ""
        tool_calls: list[ToolCall] = []
        assistant_content: list[dict[str, Any]] = []
        if text:
            assistant_content.append({"type": "text", "text": text})
        for i, tc in enumerate(msg.get("tool_calls", []) or []):
            fn = tc.get("function", {})
            args = fn.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {"_raw": args}
            cid = f"call_{i}"
            tool_calls.append(ToolCall(id=cid, name=fn.get("name", ""), input=args))
            assistant_content.append({"type": "tool_use", "id": cid, "name": fn.get("name", ""), "input": args})
        return LLMResponse(
            text=text,
            tool_calls=tool_calls,
            stop_reason="tool_use" if tool_calls else "end_turn",
            assistant_content=assistant_content,
        )


def make_client(model_cfg: dict, dry_run: bool = False) -> LLMClient:
    """Build a client from the ``model:`` block of arena.yaml."""
    if dry_run:
        return DryRunClient()
    provider = (model_cfg.get("provider") or "anthropic").lower()
    if provider == "anthropic":
        return AnthropicClient(model=model_cfg.get("name", DEFAULT_MODEL))
    if provider == "ollama":
        return OllamaClient(model=model_cfg.get("name") or DEFAULT_OLLAMA_MODEL, host=model_cfg.get("host"))
    raise ValueError(f"unknown model provider {provider!r} (try 'anthropic', 'ollama', or --dry-run)")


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
