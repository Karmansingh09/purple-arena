"""Scoreboard rendering test."""

from arena.events import EventLog
from arena.scoreboard import render


def test_render_produces_html(tmp_path):
    log = EventLog(tmp_path / "events.jsonl")
    log.emit("arena.start", "orchestrator", 0, run_id="t", targets=["juiceshop"])
    log.emit("ref.plant", "referee", 1, target="juiceshop", ok=True)
    log.emit("red.tool", "red", 1, command="nmap 172.30.0.20", targets=["172.30.0.20"])
    log.emit("blue.detect", "blue", 1, target="juiceshop", attack_type="recon")
    log.emit("ref.score", "referee", 1, red=100, blue=40, winner="red",
             captures=["juiceshop"], detections=["juiceshop"], patched=[], downed=[])
    log.emit("ref.score", "referee", 2, red=0, blue=60, winner="blue",
             captures=[], detections=[], patched=["juiceshop"], downed=[])

    out = render(tmp_path)
    assert out.exists() and out.name == "index.html"
    html = out.read_text()
    assert "Purple Arena" in html
    assert "100" in html and "60" in html      # round-1 red, round-2 blue
    assert "juiceshop" in html
    # totals embedded: red 100, blue 100
    assert '"winner": "red"' in html or '"winner":"red"' in html
