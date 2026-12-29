# Purple Arena

**An agentic red-vs-blue cyber range.** Two teams of LLM agents fight over a set of
deliberately vulnerable targets on an isolated network. A **red** team does recon and
exploitation; a **blue** team watches the logs, writes detections, and patches holes —
live, at the same time, without seeing each other's reasoning. A **referee** verifies
flag captures, checks that blue kept services alive, scores each round, and records a
full replay.

It is a *purple* range: the point is to watch attack and defense co-evolve round over
round. Easy holes close, and both sides are forced to get more creative.

```
          ┌─────────── isolated docker network (no egress) ───────────┐
          │                                                            │
   RED ───┼──►  target A   target B   target C   ...   (allowlisted)   │
  agents  │        │           │          │                           │
          │        └───────────┴──────────┴────────► sensor (suricata) │
          │                                               │            │
          └───────────────────────────────────────────────┼───────────┘
                                                            ▼
                                                      BLUE agents
                                                   (logs + traffic only)
                     REFEREE  ◄── verifies flags, scores, writes replay
```

## Why it is not "just Juice Shop"

Targets are **pluggable**. Each target is a self-contained definition (a container, a
flag to plant, and how the referee verifies capture). Juice Shop is one bundled target;
so are DVWA, a weak-SSH box, and a vulnerable API. You add your own by dropping a folder
in `lab/targets/` — no core changes.

## ⚠️ Authorization boundary — read this

Red agents can **only** act against hosts on an explicit allowlist in `config/scope.yaml`.
Every outbound action an agent takes is checked against that allowlist by `arena.scope`
*before* it runs; anything off-list is refused and logged, and the round is forfeited.
The bundled lab network has **no route to the internet or your LAN**.

Only ever add a target to the allowlist if it is:

- part of this project's isolated lab, **or**
- a system you own, **or**
- a system you have explicit, written authorization to test.

Attacking systems you do not own or have permission to test is illegal in most
jurisdictions. This tool is for a lab you control and for authorized engagements. You are
responsible for what you point it at.

## Status

Runs end to end. Built incrementally — see the commit history.

| Component          | State                                             |
|--------------------|---------------------------------------------------|
| Scope gate         | done — allowlist + deny-CIDRs + lab containment   |
| Lab (docker)       | done — isolated net, Juice Shop + DVWA, sensor    |
| Referee / scoring  | done — flags, captures, health checks, scoring    |
| Model layer        | done — Anthropic + dry-run, swappable             |
| Tool layer         | done — scope-gated red tools, blue tools          |
| Agents             | done — red/blue turn loop with budgets            |
| Orchestrator + CLI | done — `python -m arena run`                      |
| Scoreboard         | done — self-contained HTML replay                 |
| Suricata sensor    | planned — opt-in packet-level IDS mode            |

## Quick start

```bash
pip install -r requirements.txt
cp config/scope.example.yaml config/scope.yaml      # your local allowlist

# 1) Exercise the whole pipeline for free — no Docker, no model calls:
python -m arena run --dry-run --rounds 3

# 2) A live run (needs the lab up and an API key):
cd lab && docker compose pull
docker compose --profile targets --profile sensor --profile red up -d
docker exec purple-arena-red-1 bash /provision.sh
cd .. && export ANTHROPIC_API_KEY=sk-...
python -m arena run --rounds 5

# open the scoreboard the run prints, e.g. runs/<id>/index.html
```

A live run calls the model many times across six-plus agent turns per round,
so it costs tokens. Start with a small `--rounds` and one target.

## Requirements

- Docker + Docker Compose
- Python 3.11+
- An Anthropic API key for the agents (`ANTHROPIC_API_KEY`), or run in `--dry-run` to
  exercise the plumbing without any model calls. The model layer is swappable so a local
  model can be slotted in later.

## License

MIT — see [LICENSE](LICENSE).
