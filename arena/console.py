"""Terminal rendering — live event stream, round replay, and the scoreboard.

Uses `rich` when available for colour; degrades to plain text otherwise. This is
the project's "face" now that there is no website: you watch the fight unfold in
the terminal, and can replay any past round the same way.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .events import Event, EventLog

# actor -> rich colour
ACTOR_STYLE = {
    "red": "bold red",
    "blue": "bold cyan",
    "referee": "bold yellow",
    "orchestrator": "bold magenta",
}

# a short human label + glyph per event kind
KIND_LABEL = {
    "arena.start": ("●", "arena starting"),
    "round.start": ("▸", "round begins"),
    "ref.plant": ("⚑", "flag planted"),
    "red.tool": ("⚔", "red runs"),
    "red.loot": ("📦", "red exfiltrates"),
    "red.refused": ("⛔", "red REFUSED (out of scope)"),
    "blue.read": ("👁", "blue reads traffic"),
    "blue.detect": ("🛈", "blue DETECTS"),
    "blue.patch": ("🩹", "blue patches"),
    "ref.capture": ("✔", "capture check"),
    "ref.health": ("♥", "health check"),
    "ref.score": ("∑", "round scored"),
    "ref.forfeit": ("✖", "round void"),
    "round.timeout": ("⏱", "round timeout"),
    "round.secured": ("🏁", "all flags captured — round over"),
    "arena.end": ("●", "arena complete"),
}


def _detail(ev: Event) -> str:
    d = ev.data
    k = ev.kind
    if k == "red.tool":
        return f"{d.get('command','')[:80]}  (exit {d.get('exit_code')})"
    if k == "red.loot":
        return f"{d.get('target')} · {d.get('bytes')} bytes"
    if k == "red.refused":
        return f"{d.get('host')} — {d.get('reason')}"
    if k == "blue.detect":
        return f"{d.get('target')} · {d.get('attack_type') or 'attack'} — {str(d.get('evidence',''))[:50]}"
    if k == "blue.patch":
        return f"{d.get('target')}: {str(d.get('command',''))[:60]}"
    if k == "ref.plant":
        return f"{d.get('target')} ({'ok' if d.get('ok') else 'FAILED'})"
    if k == "ref.capture":
        return f"{d.get('target')} · {'CAPTURED' if d.get('captured') else 'no'}"
    if k == "ref.health":
        return f"{d.get('target')} · {'up' if d.get('up') else 'DOWN'}"
    if k == "ref.score":
        return f"red {d.get('red')} · blue {d.get('blue')} → {d.get('winner')}"
    if k == "ref.forfeit":
        return str(d.get("reason", ""))
    if k == "arena.start":
        return f"targets: {', '.join(d.get('targets', []))}"
    return ""


def format_line(ev: Event) -> str:
    """Plain-text one-liner for an event (used by tests and no-rich fallback)."""
    glyph, label = KIND_LABEL.get(ev.kind, ("·", ev.kind))
    rnd = f"r{ev.round}" if ev.round else "--"
    detail = _detail(ev)
    tail = f"  {detail}" if detail else ""
    return f"{rnd:>3} {glyph} {ev.actor:<9} {label}{tail}"


def make_live_sink(enabled: bool = True):
    """Return an on_emit callback that prints each event as it happens."""
    try:
        from rich.console import Console
        from rich.text import Text
        console = Console()

        def sink(ev: Event):
            if not enabled:
                return
            glyph, label = KIND_LABEL.get(ev.kind, ("·", ev.kind))
            style = ACTOR_STYLE.get(ev.actor, "white")
            rnd = f"r{ev.round}" if ev.round else "--"
            line = Text()
            line.append(f"{rnd:>3} ", style="dim")
            line.append(f"{glyph} ")
            line.append(f"{ev.actor:<9} ", style=style)
            line.append(label)
            det = _detail(ev)
            if det:
                line.append(f"  {det}", style="dim")
            console.print(line)
        return sink
    except ImportError:
        def sink(ev: Event):
            if enabled:
                print(format_line(ev))
        return sink


def print_scoreboard(outcomes) -> None:
    """Final results table + totals."""
    try:
        from rich.console import Console
        from rich.table import Table
        from rich.panel import Panel

        t = Table(show_header=True, header_style="bold")
        for c in ("Round", "Red", "Blue", "Winner", "Captures", "Detect", "Patch", "Down"):
            t.add_column(c)
        for o in outcomes:
            win_style = {"red": "red", "blue": "cyan", "void": "yellow"}.get(o.winner, "white")
            t.add_row(
                str(o.round), f"[red]{o.red_score}[/]", f"[cyan]{o.blue_score}[/]",
                f"[{win_style}]{o.winner}[/]",
                ",".join(o.captures) or "-", ",".join(o.detections) or "-",
                ",".join(o.patched) or "-", ",".join(o.downed) or "-",
            )
        red = sum(o.red_score for o in outcomes if not o.forfeited)
        blue = sum(o.blue_score for o in outcomes if not o.forfeited)
        lead = "RED" if red > blue else "BLUE" if blue > red else "nobody"
        console = Console()
        console.print(t)
        console.print(Panel.fit(
            f"[red]RED {red}[/]   ·   [cyan]BLUE {blue}[/]      {lead} leads",
            title="totals", border_style="magenta"))
    except ImportError:
        for o in outcomes:
            print(f"round {o.round}: red {o.red_score} blue {o.blue_score} ({o.winner})")


def replay(run_dir: str | Path, speed: float = 1.0) -> None:
    """Re-play a past round to the terminal, event by event, colour-coded."""
    run_dir = Path(run_dir)
    events = EventLog.read(run_dir / "events.jsonl")
    sink = make_live_sink(True)
    delay = 0.35 / max(speed, 0.01)
    for ev in events:
        sink(ev)
        time.sleep(delay)
