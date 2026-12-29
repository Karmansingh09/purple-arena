"""Agent turn-loop tests — especially the idle-nudge behaviour for small models."""

from arena.agents import Agent
from arena.events import EventLog
from arena.llm import LLMResponse, ToolCall
from arena.runner import FakeRunner
from arena.scope import Scope
from arena.targets import Endpoint, Target
from arena.tools import ToolBox, red_tools


class ScriptedClient:
    """Returns a queued LLMResponse per call."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def complete(self, system, messages, tools, max_tokens=4096, temperature=0.4):
        self.calls += 1
        return self.responses.pop(0)


def make_box(tmp_path):
    scope = Scope.from_dict({"allow": [{"host": "172.30.0.20", "ports": [3000]}],
                             "deny_cidrs": ["0.0.0.0/0"], "lab_cidr": "172.30.0.0/24"})
    targets = {"juiceshop": Target("juiceshop", "http", "juiceshop", "172.30.0.10",
                                   Endpoint("172.30.0.20", 3000), {"token_prefix": "ARENA"},
                                   {"method": "http", "path": "/", "expect_status": 200})}
    from arena.runner import ExecResult
    runner = FakeRunner(results={"bash": ExecResult(0, "ok", "")})
    return ToolBox(scope, runner, EventLog(tmp_path / "e.jsonl"), targets)


def text_only(t):
    return LLMResponse(text=t, tool_calls=[], stop_reason="end_turn",
                       assistant_content=[{"type": "text", "text": t}])


def with_tool():
    tc = ToolCall(id="c1", name="run", input={"command": "curl http://172.30.0.20:3000", "targets": ["172.30.0.20"]})
    return LLMResponse(text="scanning", tool_calls=[tc], stop_reason="tool_use",
                       assistant_content=[{"type": "tool_use", "id": "c1", "name": "run", "input": tc.input}])


def test_idle_reply_is_nudged_not_quit(tmp_path):
    box = make_box(tmp_path)
    client = ScriptedClient([text_only("let me think..."), with_tool()])
    agent = Agent("red", client, box, red_tools(), "sys", action_budget=5)

    agent.take_turn(1)            # text only -> nudged, not done
    assert not agent.done
    assert agent.idle_nudges == 1
    assert agent.actions_used == 0

    agent.take_turn(1)            # now calls a tool
    assert agent.actions_used == 1
    assert agent.idle_nudges == 0  # reset after a real action


def test_quits_after_nudge_budget(tmp_path):
    box = make_box(tmp_path)
    client = ScriptedClient([text_only("a"), text_only("b"), text_only("c")])
    agent = Agent("red", client, box, red_tools(), "sys", action_budget=5, max_idle_nudges=2)
    agent.take_turn(1); agent.take_turn(1)   # two nudges used
    assert not agent.done
    agent.take_turn(1)                        # third idle -> give up
    assert agent.done


def test_explicit_done_quits_immediately(tmp_path):
    box = make_box(tmp_path)
    agent = Agent("blue", ScriptedClient([text_only("nothing to do here, DONE")]),
                  box, red_tools(), "sys", action_budget=5)
    agent.take_turn(1)
    assert agent.done
