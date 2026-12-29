"""Console rendering tests — pure formatting, no terminal needed."""

from arena.console import format_line
from arena.events import Event


def test_format_red_tool():
    ev = Event("red.tool", "red", 1, {"command": "nmap 172.30.0.20", "exit_code": 0})
    line = format_line(ev)
    assert "red" in line and "nmap" in line and "r1" in line


def test_format_capture():
    ev = Event("ref.capture", "referee", 2, {"target": "juiceshop", "captured": True})
    line = format_line(ev)
    assert "referee" in line and "CAPTURED" in line


def test_format_refused():
    ev = Event("red.refused", "red", 1, {"host": "8.8.8.8", "reason": "not on the allowlist"})
    line = format_line(ev)
    assert "REFUSED" in line and "8.8.8.8" in line


def test_format_score():
    ev = Event("ref.score", "referee", 3, {"red": 100, "blue": 40, "winner": "red"})
    line = format_line(ev)
    assert "red 100" in line and "blue 40" in line and "red" in line


def test_live_sink_runs_without_error(capsys):
    from arena.console import make_live_sink
    sink = make_live_sink(True)
    sink(Event("blue.detect", "blue", 1, {"target": "juiceshop", "attack_type": "sqli", "evidence": "x"}))
    out = capsys.readouterr().out
    assert "blue" in out
