"""The replay log — an append-only stream of everything that happens in a round.

Every meaningful act (a red tool run, a blue detection, a flag plant, a capture,
a health check, a score) becomes one :class:`Event`. The orchestrator, referee
and agents all emit into the same :class:`EventLog`, which writes JSON lines to
``runs/<run_id>/events.jsonl``. The scoreboard is built entirely from this file,
so a round is fully reconstructable after the fact.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Event:
    kind: str                     # e.g. "red.tool", "blue.detect", "ref.capture"
    actor: str                    # "red", "blue", "referee", "orchestrator"
    round: int
    data: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)

    def to_json(self) -> str:
        return json.dumps(asdict(self), default=str)


class EventLog:
    """Append-only JSONL event sink for one run."""

    def __init__(self, path: str | Path, on_emit=None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._events: list[Event] = []
        # optional callback(Event) fired after each emit — used for live console output
        self.on_emit = on_emit

    def emit(self, kind: str, actor: str, round: int, **data: Any) -> Event:
        ev = Event(kind=kind, actor=actor, round=round, data=data)
        self._events.append(ev)
        with open(self.path, "a") as fh:
            fh.write(ev.to_json() + "\n")
        if self.on_emit is not None:
            try:
                self.on_emit(ev)
            except Exception:  # never let display break a run
                pass
        return ev

    @property
    def events(self) -> list[Event]:
        return list(self._events)

    @classmethod
    def read(cls, path: str | Path) -> list[Event]:
        """Load events back from a replay file."""
        out: list[Event] = []
        for line in Path(path).read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                out.append(Event(**d))
        return out
