"""Model-layer tests — dry-run client, factory, and Ollama translation.

No network: these test the pure translation helpers and the client factory,
never a live model.
"""

from arena.llm import (
    DryRunClient,
    OllamaClient,
    make_client,
    to_ollama_messages,
    to_ollama_tools,
    tool_result_message,
)


def test_dry_run_client_never_calls_tools():
    c = DryRunClient()
    r = c.complete("sys", [{"role": "user", "content": "hi"}], tools=[])
    assert r.tool_calls == []
    assert r.stop_reason == "end_turn"
    assert c.calls == 1


def test_make_client_dry_run_overrides_provider():
    assert isinstance(make_client({"provider": "anthropic"}, dry_run=True), DryRunClient)


def test_make_client_ollama_does_not_connect():
    # building the client must not require a running server
    c = make_client({"provider": "ollama", "name": "llama3.2:3b"})
    assert isinstance(c, OllamaClient)
    assert c.model == "llama3.2:3b"


def test_make_client_unknown_provider():
    import pytest
    with pytest.raises(ValueError):
        make_client({"provider": "nope"})


def test_to_ollama_tools_maps_schema():
    tools = [{"name": "run", "description": "d", "input_schema": {"type": "object", "properties": {"x": {}}}}]
    out = to_ollama_tools(tools)
    assert out[0]["type"] == "function"
    assert out[0]["function"]["name"] == "run"
    assert out[0]["function"]["parameters"]["properties"] == {"x": {}}


def test_to_ollama_messages_roundtrips_a_tool_cycle():
    # a realistic transcript: user -> assistant(tool_use) -> user(tool_result)
    messages = [
        {"role": "user", "content": "scan it"},
        {"role": "assistant", "content": [
            {"type": "text", "text": "running nmap"},
            {"type": "tool_use", "id": "call_0", "name": "run", "input": {"command": "nmap x"}},
        ]},
        tool_result_message([("call_0", "22/tcp open", False)]),
    ]
    out = to_ollama_messages(messages)
    roles = [m["role"] for m in out]
    assert roles == ["user", "assistant", "tool"]
    assert out[1]["tool_calls"][0]["function"]["name"] == "run"
    assert out[2]["content"] == "22/tcp open"
