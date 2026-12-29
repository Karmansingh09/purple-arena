"""Command execution backends.

The referee and the red tool layer never shell out directly; they go through a
:class:`Runner`. ``DockerRunner`` runs commands inside lab containers via
``docker exec`` (real containment — those containers sit on the internal
network). ``FakeRunner`` records calls and returns canned results, so the
referee's logic can be unit-tested without Docker or any images pulled.
"""

from __future__ import annotations

import shlex
import subprocess
from dataclasses import dataclass, field


@dataclass
class ExecResult:
    exit_code: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


class Runner:
    def exec(self, container: str, argv: list[str], timeout: int = 60) -> ExecResult:
        raise NotImplementedError

    def copy_to(self, container: str, local_path: str, dest_path: str, timeout: int = 60) -> ExecResult:
        """Copy a host file into a container. Shell-free, so it works on
        distroless targets (Juice Shop has no shell)."""
        raise NotImplementedError


class DockerRunner(Runner):
    """Run argv inside a container with ``docker exec`` (no shell injection: argv list)."""

    def __init__(self, project: str = "purple-arena"):
        self.project = project

    def _resolve(self, service: str) -> str:
        # compose names containers "<project>-<service>-1"; accept either form.
        return f"{self.project}-{service}-1"

    def exec(self, container: str, argv: list[str], timeout: int = 60) -> ExecResult:
        name = self._resolve(container)
        cmd = ["docker", "exec", name, *argv]
        return self._run(cmd, timeout)

    def copy_to(self, container: str, local_path: str, dest_path: str, timeout: int = 60) -> ExecResult:
        name = self._resolve(container)
        cmd = ["docker", "cp", local_path, f"{name}:{dest_path}"]
        return self._run(cmd, timeout)

    def _run(self, cmd: list[str], timeout: int) -> ExecResult:
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            return ExecResult(proc.returncode, proc.stdout, proc.stderr)
        except subprocess.TimeoutExpired:
            return ExecResult(124, "", f"timeout after {timeout}s: {shlex.join(cmd)}")
        except FileNotFoundError as exc:
            return ExecResult(127, "", str(exc))


@dataclass
class FakeRunner(Runner):
    """Records exec calls; returns scripted results keyed by the first argv token."""

    results: dict[str, ExecResult] = field(default_factory=dict)
    calls: list[tuple[str, list[str]]] = field(default_factory=list)
    default: ExecResult = field(default_factory=lambda: ExecResult(0, "", ""))

    def exec(self, container: str, argv: list[str], timeout: int = 60) -> ExecResult:
        self.calls.append((container, argv))
        key = argv[0] if argv else ""
        return self.results.get(key, self.default)

    def copy_to(self, container: str, local_path: str, dest_path: str, timeout: int = 60) -> ExecResult:
        self.calls.append((container, ["__copy__", local_path, dest_path]))
        return self.results.get("__copy__", self.default)
