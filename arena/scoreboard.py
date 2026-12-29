"""Render a run's replay log into a self-contained HTML scoreboard.

Reads ``runs/<id>/events.jsonl`` and writes ``runs/<id>/index.html`` — totals,
a per-round score table, and a filterable timeline of every move. No external
assets: the events are embedded as JSON and rendered client-side, so the file
opens straight from disk.
"""

from __future__ import annotations

import json
from pathlib import Path

from .events import Event, EventLog


# actor -> colour, for the timeline
_ACTOR_COLOR = {
    "red": "#ff5c6c",
    "blue": "#4aa3ff",
    "referee": "#f5b942",
    "orchestrator": "#9aa0a6",
}


def _rounds_table(events: list[Event]) -> list[dict]:
    rows = []
    for e in events:
        if e.kind == "ref.score":
            d = e.data
            rows.append({
                "round": e.round,
                "red": d.get("red", 0),
                "blue": d.get("blue", 0),
                "winner": d.get("winner", ""),
                "captures": d.get("captures", []),
                "detections": d.get("detections", []),
                "patched": d.get("patched", []),
                "downed": d.get("downed", []),
            })
        elif e.kind == "ref.forfeit":
            rows.append({
                "round": e.round, "red": 0, "blue": 0, "winner": "void",
                "captures": [], "detections": [], "patched": [], "downed": [],
                "note": e.data.get("reason", ""),
            })
    return rows


def _totals(rows: list[dict]) -> tuple[int, int]:
    red = sum(r["red"] for r in rows if r["winner"] != "void")
    blue = sum(r["blue"] for r in rows if r["winner"] != "void")
    return red, blue


def render(run_dir: str | Path) -> Path:
    run_dir = Path(run_dir)
    events = EventLog.read(run_dir / "events.jsonl")
    rows = _rounds_table(events)
    red_total, blue_total = _totals(rows)
    lead = "RED" if red_total > blue_total else "BLUE" if blue_total > red_total else "even"

    timeline = [
        {"ts": e.ts, "round": e.round, "actor": e.actor, "kind": e.kind, "data": e.data}
        for e in events
    ]

    html = _TEMPLATE.format(
        red_total=red_total,
        blue_total=blue_total,
        lead=lead,
        rounds_json=json.dumps(rows),
        timeline_json=json.dumps(timeline),
        actor_colors=json.dumps(_ACTOR_COLOR),
        run_id=run_dir.name,
    )
    out = run_dir / "index.html"
    out.write_text(html)
    return out


_TEMPLATE = """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Purple Arena — {run_id}</title>
<style>
  :root {{ color-scheme: dark; }}
  body {{ font: 15px/1.5 ui-sans-serif, system-ui, sans-serif; margin: 0;
         background: #0e0f13; color: #e6e7ea; }}
  header {{ padding: 24px 32px; border-bottom: 1px solid #23242b; }}
  h1 {{ margin: 0 0 4px; font-size: 20px; }}
  .sub {{ color: #9aa0a6; font-size: 13px; }}
  .score {{ display: flex; gap: 32px; margin: 20px 0 4px; align-items: baseline; }}
  .score .n {{ font-size: 40px; font-weight: 700; }}
  .red {{ color: #ff5c6c; }} .blue {{ color: #4aa3ff; }}
  .lead {{ color: #9aa0a6; font-size: 13px; align-self: center; }}
  main {{ padding: 24px 32px; max-width: 1000px; }}
  table {{ border-collapse: collapse; width: 100%; margin-bottom: 32px; }}
  th, td {{ text-align: left; padding: 8px 12px; border-bottom: 1px solid #23242b; font-size: 14px; }}
  th {{ color: #9aa0a6; font-weight: 600; }}
  .tag {{ display: inline-block; padding: 1px 7px; border-radius: 10px; font-size: 12px; }}
  .win-red {{ background: #3a1114; color: #ff8a94; }}
  .win-blue {{ background: #0f2742; color: #8cc3ff; }}
  .win-draw, .win-void {{ background: #26272e; color: #c3c6cc; }}
  .filters {{ margin-bottom: 12px; }}
  .filters button {{ background: #1a1b21; color: #c3c6cc; border: 1px solid #2d2e36;
                     border-radius: 6px; padding: 4px 10px; margin-right: 6px; cursor: pointer; }}
  .filters button.off {{ opacity: .4; }}
  .ev {{ display: grid; grid-template-columns: 70px 70px 1fr; gap: 12px; padding: 5px 0;
        border-bottom: 1px solid #191a20; font-size: 13px; }}
  .ev .k {{ color: #9aa0a6; }}
  .ev .d {{ color: #c9cbd1; white-space: pre-wrap; word-break: break-word; }}
  .dot {{ font-weight: 700; }}
</style>
</head>
<body>
<header>
  <h1>Purple Arena</h1>
  <div class="sub">run {run_id}</div>
  <div class="score">
    <div><div class="n red">{red_total}</div><div class="sub red">RED</div></div>
    <div><div class="n blue">{blue_total}</div><div class="sub blue">BLUE</div></div>
    <div class="lead">{lead} leads</div>
  </div>
</header>
<main>
  <h2>Rounds</h2>
  <table id="rounds"><thead><tr>
    <th>Round</th><th>Red</th><th>Blue</th><th>Winner</th>
    <th>Captures</th><th>Detections</th><th>Patched</th><th>Down</th>
  </tr></thead><tbody></tbody></table>

  <h2>Replay</h2>
  <div class="filters" id="filters"></div>
  <div id="timeline"></div>
</main>
<script>
  const ROUNDS = {rounds_json};
  const TIMELINE = {timeline_json};
  const COLORS = {actor_colors};

  const tbody = document.querySelector('#rounds tbody');
  for (const r of ROUNDS) {{
    const tr = document.createElement('tr');
    const j = a => (a && a.length) ? a.join(', ') : '-';
    tr.innerHTML = `<td>${{r.round}}</td><td class="red">${{r.red}}</td>`
      + `<td class="blue">${{r.blue}}</td>`
      + `<td><span class="tag win-${{r.winner}}">${{r.winner}}</span></td>`
      + `<td>${{j(r.captures)}}</td><td>${{j(r.detections)}}</td>`
      + `<td>${{j(r.patched)}}</td><td>${{j(r.downed)}}</td>`;
    tbody.appendChild(tr);
  }}

  const actors = [...new Set(TIMELINE.map(e => e.actor))];
  const active = new Set(actors);
  const filters = document.getElementById('filters');
  const tl = document.getElementById('timeline');
  function draw() {{
    tl.innerHTML = '';
    for (const e of TIMELINE) {{
      if (!active.has(e.actor)) continue;
      const row = document.createElement('div');
      row.className = 'ev';
      const c = COLORS[e.actor] || '#c3c6cc';
      const data = Object.entries(e.data || {{}})
        .map(([k,v]) => `${{k}}=${{typeof v === 'object' ? JSON.stringify(v) : v}}`).join('  ');
      row.innerHTML = `<div class="k">r${{e.round}}</div>`
        + `<div class="dot" style="color:${{c}}">${{e.actor}}</div>`
        + `<div><b>${{e.kind}}</b> <span class="d">${{data}}</span></div>`;
      tl.appendChild(row);
    }}
  }}
  for (const a of actors) {{
    const b = document.createElement('button');
    b.textContent = a; b.style.borderColor = COLORS[a] || '#2d2e36';
    b.onclick = () => {{ active.has(a) ? active.delete(a) : active.add(a);
      b.classList.toggle('off'); draw(); }};
    filters.appendChild(b);
  }}
  draw();
</script>
</body>
</html>
"""
