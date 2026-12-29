"""Command-line entry point.

  arena run [--dry-run] [--rounds N] [--quiet]   run a game (streams live)
  arena replay <run_dir> [--speed X]             re-watch a past round
  arena scoreboard <run_dir>                      (re)render the HTML scoreboard
"""

from __future__ import annotations

import argparse
import sys

from . import resolve_project_path
from .console import make_live_sink, print_scoreboard, replay as replay_run
from .orchestrator import Arena


def _banner(mode: str, arena: Arena) -> None:
    try:
        from rich.console import Console
        from rich.panel import Panel
        Console().print(Panel.fit(
            f"[bold red]RED[/] vs [bold cyan]BLUE[/]  ·  {mode}\n"
            f"rounds: {arena.config['arena']['rounds']}   "
            f"targets: {', '.join(arena.targets)}",
            title="⚔  Purple Arena", border_style="magenta"))
    except ImportError:
        print(f"Purple Arena [{mode}] — {arena.config['arena']['rounds']} round(s), "
              f"targets: {', '.join(arena.targets)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="arena", description="Agentic red-vs-blue cyber range.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="run the arena (streams the fight live)")
    run.add_argument("--dry-run", action="store_true", help="no Docker, no model spend")
    run.add_argument("--rounds", type=int, default=None, help="override round count")
    run.add_argument("--quiet", action="store_true", help="don't stream events, just the final table")
    run.add_argument("--config", default=None, help="defaults to the project's config/arena.yaml")
    run.add_argument("--scope", default=None, help="defaults to the project's config/scope.yaml")
    run.add_argument("--targets", default=None, help="defaults to the project's lab/targets")

    rep = sub.add_parser("replay", help="re-watch a past round in the terminal")
    rep.add_argument("run_dir", help="path to a runs/<id> directory")
    rep.add_argument("--speed", type=float, default=1.0, help="playback speed (e.g. 2 = twice as fast)")

    sb = sub.add_parser("scoreboard", help="(re)render the HTML scoreboard for a run")
    sb.add_argument("run_dir", help="path to a runs/<id> directory")

    args = parser.parse_args(argv)

    if args.cmd == "run":
        sink = None if args.quiet else make_live_sink(True)
        config_path = args.config or resolve_project_path("config/arena.yaml")
        scope_path = args.scope or resolve_project_path("config/scope.yaml")
        targets_dir = args.targets or resolve_project_path("lab/targets")
        arena = Arena.build(
            config_path=config_path, scope_path=scope_path, targets_dir=targets_dir,
            dry_run=args.dry_run, rounds=args.rounds, on_emit=sink,
        )
        _banner("DRY-RUN (no Docker, no model)" if args.dry_run else "LIVE", arena)
        outcomes = arena.run()
        print()
        print_scoreboard(outcomes)
        print(f"\nReplay log:  {arena.events.path}")
        print(f"Re-watch:    arena replay {arena.events.path.parent}")
        print(f"Scoreboard:  {arena.scoreboard_path}")
        return 0

    if args.cmd == "replay":
        replay_run(args.run_dir, speed=args.speed)
        return 0

    if args.cmd == "scoreboard":
        from .scoreboard import render
        out = render(args.run_dir)
        print(f"Scoreboard written: {out}")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
