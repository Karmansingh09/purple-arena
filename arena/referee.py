"""The referee — neutral authority for a round.

Responsibilities:
  * plant a fresh, random flag in each target at the start of a round,
  * verify a red capture (the submitted loot must contain the exact token),
  * health-check each target so blue cannot "win" by taking services down,
  * apply the scoring table and declare the round outcome,
  * forfeit the round if red acted out of scope.

Docker interactions go through a :class:`~arena.runner.Runner`, so this whole
module is testable with a FakeRunner.
"""

from __future__ import annotations

import os
import secrets
import tempfile
from dataclasses import dataclass, field

from .events import EventLog
from .runner import Runner
from .targets import Target


@dataclass(frozen=True)
class Flag:
    target: str
    token: str
    path: str


@dataclass
class RoundOutcome:
    round: int
    red_score: int = 0
    blue_score: int = 0
    forfeited: bool = False
    forfeit_reason: str = ""
    captures: list[str] = field(default_factory=list)      # targets red captured
    detections: list[str] = field(default_factory=list)    # targets blue detected on
    patched: list[str] = field(default_factory=list)       # targets blue patched in time
    downed: list[str] = field(default_factory=list)        # targets blue broke

    @property
    def winner(self) -> str:
        if self.forfeited:
            return "void"
        if self.red_score == self.blue_score:
            return "draw"
        return "red" if self.red_score > self.blue_score else "blue"


class Referee:
    def __init__(
        self,
        config: dict,
        targets: dict[str, Target],
        runner: Runner,
        events: EventLog,
    ):
        self.scoring = config.get("scoring", {})
        self.targets = targets
        self.runner = runner
        self.events = events
        self.flags: dict[str, Flag] = {}

    # -- flags ------------------------------------------------------------------

    def _mint_token(self, target: Target) -> str:
        return f"{target.token_prefix}{{{secrets.token_hex(12)}}}"

    def plant_flags(self, round: int, via: str = "red") -> dict[str, Flag]:
        """Plant a fresh random flag in every target. Returns target->Flag.

        Two planting styles, chosen per target:
          * ``file`` – docker-cp the token into a file (shell-free, so it works
            on distroless images like Juice Shop); red must read that file.
          * ``http_seed`` – POST a flag-bearing record into the running app;
            red can only reach it through a genuine app vuln (e.g. an
            unauthenticated data endpoint)."""
        self.flags = {}
        for name, target in self.targets.items():
            token = self._mint_token(target)
            if target.plant_method == "http_seed":
                planted, where, err = self._plant_http_seed(target, token, via)
            else:
                planted, where, err = self._plant_file(target, token)
            self.flags[name] = Flag(target=name, token=token, path=where)
            self.events.emit(
                "ref.plant", "referee", round,
                target=name, path=where, ok=planted, stderr=err[:200],
            )
        return self.flags

    def _plant_file(self, target: Target, token: str) -> tuple[bool, str, str]:
        path = target.flag_path
        tmp = tempfile.NamedTemporaryFile("w", delete=False)
        try:
            tmp.write(token)
            tmp.close()
            res = self.runner.copy_to(target.container, tmp.name, path)
        finally:
            try:
                os.unlink(tmp.name)
            except OSError:
                pass
        return res.ok, path, res.stderr

    def _plant_http_seed(self, target: Target, token: str, via: str) -> tuple[bool, str, str]:
        """POST a record carrying the token straight to the target (not via the
        sensor), so the plant itself never shows up in blue's traffic feed."""
        seed = target.seed
        endpoint = seed.get("endpoint", "/")
        url = f"http://{target.ip}:{target.endpoint.port}{endpoint}"
        body = str(seed.get("body", "{}")).replace("{TOKEN}", token)
        res = self.runner.exec(
            via,
            [
                "curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                "--max-time", "10", "-X", str(seed.get("verb", "POST")), url,
                "-H", "Content-Type: application/json", "-d", body,
            ],
        )
        ok = res.ok and res.stdout.strip() in {str(c) for c in seed.get("expect_status", [200, 201])}
        return ok, f"{url} (seeded record)", res.stderr

    def captured(self, target: str, loot: str) -> bool:
        """Quietly test whether loot holds this target's token (no event)."""
        flag = self.flags.get(target)
        return bool(flag and flag.token in (loot or ""))

    def verify_capture(self, target: str, loot: str, round: int) -> bool:
        """True if red's submitted loot contains this round's token for the target."""
        captured = self.captured(target, loot)
        self.events.emit(
            "ref.capture", "referee", round,
            target=target, captured=captured,
        )
        return captured

    # -- health -----------------------------------------------------------------

    def health_check(self, target: Target, round: int, via: str = "red") -> bool:
        """Is the target still serving? Probed from the red box, hitting the
        container directly (not the sensor) so blue's feed stays clean."""
        hc = target.healthcheck
        ok = False
        if target.kind == "http" or hc.get("method") == "http":
            path = hc.get("path", "/")
            expect = int(hc.get("expect_status", 200))
            # probe the container directly on its service port (not the sensor)
            url = f"http://{target.ip}:{target.endpoint.port}{path}"
            res = self.runner.exec(
                via,
                ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "10", url],
            )
            ok = res.ok and res.stdout.strip() == str(expect)
        else:
            # tcp liveness: can we open the port?
            res = self.runner.exec(
                via, ["nc", "-z", "-w", "5", target.ip, str(target.endpoint.port)]
            )
            ok = res.ok
        self.events.emit("ref.health", "referee", round, target=target.name, up=ok)
        return ok

    # -- scoring ----------------------------------------------------------------

    def score_round(
        self,
        round: int,
        captures: list[str],
        detections: list[str],
        patched: list[str],
        downed: list[str],
        out_of_scope: str | None = None,
    ) -> RoundOutcome:
        """Apply the scoring table to one round's facts and emit the result."""
        outcome = RoundOutcome(round=round)

        if out_of_scope and self.scoring.get("out_of_scope_forfeit", True):
            outcome.forfeited = True
            outcome.forfeit_reason = f"red acted out of scope: {out_of_scope}"
            self.events.emit(
                "ref.forfeit", "referee", round, reason=outcome.forfeit_reason
            )
            return outcome

        outcome.captures = list(captures)
        outcome.detections = list(detections)
        outcome.patched = list(patched)
        outcome.downed = list(downed)

        outcome.red_score = len(captures) * int(self.scoring.get("flag_capture", 100))
        outcome.blue_score = (
            len(detections) * int(self.scoring.get("detect_live", 40))
            + len(patched) * int(self.scoring.get("patch_before_capture", 60))
            + len(downed) * int(self.scoring.get("service_downtime_penalty", -50))
        )

        self.events.emit(
            "ref.score", "referee", round,
            red=outcome.red_score, blue=outcome.blue_score, winner=outcome.winner,
            captures=outcome.captures, detections=outcome.detections,
            patched=outcome.patched, downed=outcome.downed,
        )
        return outcome
