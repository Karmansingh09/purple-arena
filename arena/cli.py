"""Command-line entry point.  `python -m arena run --dry-run`"""

from __future__ import annotations

import argparse
import sys

from .orchestrator import Arena


def _print_summary(outcomes) -> None:
    try:
        from rich.console import Console
        from rich.table import Table

        table = Table(title="Purple Arena — results")
        for col in ("Round", "Red", "Blue", "Winner", "Captures", "Detect", "Patch", "Down", "Note"):
            table.add_column(col)
        for o in outcomes:
            table.add_row(
                str(o.round), str(o.red_score), str(o.blue_score), o.winner,
                ",".join(o.captures) or "-", ",".join(o.detections) or "-",
                ",".join(o.patched) or "-", ",".join(o.downed) or "-",
                o.forfeit_reason or "",
            )
        Console().print(table)
    except ImportError:
        print(f"{'Round':<6}{'Red':<6}{'Blue':<6}{'Winner':<8}")
        for o in outcomes:
            print(f"{o.round:<6}{o.red_score:<6}{o.blue_score:<8}{o.winner:<8}")

    red = sum(o.red_score for o in outcomes if not o.forfeited)
    blue = sum(o.blue_score for o in outcomes if not o.forfeited)
    lead = "RED" if red > blue else "BLUE" if blue > red else "nobody"
    print(f"\nTotals — red {red}, blue {blue}.  {lead} leads.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="arena", description="Agentic red-vs-blue cyber range.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="run the arena")
    run.add_argument("--dry-run", action="store_true", help="no Docker, no model spend; exercise the pipeline")
    run.add_argument("--rounds", type=int, default=None, help="override round count")
    run.add_argument("--config", default="config/arena.yaml")
    run.add_argument("--scope", default="config/scope.yaml")
    run.add_argument("--targets", default="lab/targets")

    sb = sub.add_parser("scoreboard", help="(re)render the HTML scoreboard for a run")
    sb.add_argument("run_dir", help="path to a runs/<id> directory")

    args = parser.parse_args(argv)

    if args.cmd == "run":
        arena = Arena.build(
            config_path=args.config, scope_path=args.scope, targets_dir=args.targets,
            dry_run=args.dry_run, rounds=args.rounds,
        )
        mode = "DRY-RUN (no Docker, no model calls)" if args.dry_run else "LIVE"
        print(f"Starting Purple Arena [{mode}] — {arena.config['arena']['rounds']} round(s), "
              f"targets: {', '.join(arena.targets)}\n")
        outcomes = arena.run()
        _print_summary(outcomes)
        print(f"\nReplay log:  {arena.events.path}")
        print(f"Scoreboard:  {arena.scoreboard_path}")
        return 0

    if args.cmd == "scoreboard":
        from .scoreboard import render
        out = render(args.run_dir)
        print(f"Scoreboard written: {out}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
