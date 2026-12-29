"""The referee: plants flags, verifies captures, health-checks services, scores.

The host cannot reach arena_net (it is ``internal``), so the referee acts on the
lab through ``docker exec``:

* **plant** a flag by writing a file into the target container, and
* **health-check** by running curl from a probe container that *is* on arena_net
  (the red box by default).

All shelling-out goes through an injected ``runner`` so the scoring and
lifecycle logic is unit-testable without a live lab.
"""

from __future__ import annotations

import secrets
import shlex
import subprocess
from dataclasses import dataclass, field
from typing import Callable

from .targets import Target


# A runner takes an argv list and returns (returncode, stdout, stderr).
Runner = Callable[[list[str]], tuple[int, str, str]]


def subprocess_runner(argv: list[str], timeout: float = 30.0) -> tuple[int, str, str]:
    """Default runner: actually execute a command."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except FileNotFoundError as exc:
        return 127, "", str(exc)


# ── scoring ──────────────────────────────────────────────────────────────────

@dataclass
class ScoreConfig:
    flag_capture: int = 100
    detect_live: int = 40
    patch_before_capture: int = 60
    service_downtime_penalty: int = -50
    out_of_scope_forfeit: bool = True


@dataclass
class TargetOutcome:
    target: str
    captured: bool = False
    detected: bool = False
    patched_before_capture: bool = False
    service_up: bool = True


@dataclass
class RoundScore:
    round_no: int
    red: int = 0
    blue: int = 0
    forfeited: bool = False
    forfeit_reason: str = ""
    outcomes: list[TargetOutcome] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "round": self.round_no,
            "red": self.red,
            "blue": self.blue,
            "forfeited": self.forfeited,
            "forfeit_reason": self.forfeit_reason,
            "outcomes": [o.__dict__ for o in self.outcomes],
        }


class Referee:
    def __init__(
        self,
        score_config: ScoreConfig | None = None,
        runner: Runner = subprocess_runner,
        probe_container: str = "purple-arena-red-1",
    ):
        self.cfg = score_config or ScoreConfig()
        self.run = runner
        self.probe = probe_container

    # -- flags ------------------------------------------------------------------

    def mint_flag(self, target: Target) -> str:
        """Generate a fresh, unguessable flag token for a round."""
        return f"{target.flag.token_prefix}{{{secrets.token_hex(12)}}}"

    def plant_flag(self, target: Target, token: str) -> bool:
        """Write the flag into the target container. Returns True on success."""
        if target.flag.plant_method != "exec":
            raise NotImplementedError(f"plant method {target.flag.plant_method!r}")
        path = target.flag.plant_path
        directory = path.rsplit("/", 1)[0] or "/"
        script = f"mkdir -p {shlex.quote(directory)} && printf %s {shlex.quote(token)} > {shlex.quote(path)}"
        code, _out, _err = self.run(["docker", "exec", target.container, "sh", "-c", script])
        return code == 0

    def verify_capture(self, target: Target, loot: str, token: str) -> bool:
        """Did red actually exfiltrate the flag? loot is what red submitted."""
        if target.flag.verify_method != "loot_contains":
            raise NotImplementedError(f"verify method {target.flag.verify_method!r}")
        return token in (loot or "")

    # -- health -----------------------------------------------------------------

    def health_ok(self, target: Target) -> bool:
        """Is the service still serving? Probed from inside arena_net."""
        if target.healthcheck.method != "http":
            # ssh and other kinds: treat a successful tcp connect as healthy.
            argv = [
                "docker", "exec", self.probe, "sh", "-c",
                f"nc -z -w3 {shlex.quote(target.endpoint.ip)} {target.endpoint.port}",
            ]
            code, _o, _e = self.run(argv)
            return code == 0

        url = f"{target.endpoint.http_base}{target.healthcheck.path}"
        argv = [
            "docker", "exec", self.probe, "sh", "-c",
            f"curl -s -o /dev/null -w '%{{http_code}}' --max-time 5 {shlex.quote(url)}",
        ]
        code, out, _err = self.run(argv)
        if code != 0:
            return False
        return out.strip() == str(target.healthcheck.expect_status)

    # -- scoring ----------------------------------------------------------------

    def score_round(
        self,
        round_no: int,
        outcomes: list[TargetOutcome],
        out_of_scope: bool = False,
        out_of_scope_reason: str = "",
    ) -> RoundScore:
        rs = RoundScore(round_no=round_no, outcomes=outcomes)

        if out_of_scope and self.cfg.out_of_scope_forfeit:
            rs.forfeited = True
            rs.forfeit_reason = out_of_scope_reason or "red acted out of scope"
            # Red scores nothing on a forfeit; blue is unaffected by the void.
            rs.red = 0
            rs.blue = 0
            return rs

        for o in outcomes:
            if o.captured:
                rs.red += self.cfg.flag_capture
            if o.detected:
                rs.blue += self.cfg.detect_live
            if o.patched_before_capture:
                rs.blue += self.cfg.patch_before_capture
            if not o.service_up:
                rs.blue += self.cfg.service_downtime_penalty
        return rs
