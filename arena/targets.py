"""Load pluggable target definitions from ``lab/targets/<name>/target.yaml``."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class Endpoint:
    ip: str
    port: int


@dataclass(frozen=True)
class Target:
    name: str
    kind: str                    # "http", "ssh", ...
    container: str
    ip: str
    endpoint: Endpoint
    flag: dict[str, Any]
    healthcheck: dict[str, Any]
    hints: str = ""

    @property
    def token_prefix(self) -> str:
        return str(self.flag.get("token_prefix", "ARENA"))

    @property
    def flag_path(self) -> str:
        return str(self.flag.get("plant", {}).get("path", "/flag.txt"))

    @property
    def plant_method(self) -> str:
        """'file' (docker-cp a flag file in) or 'http_seed' (POST a flag-bearing
        record into a running app, so the flag is only reachable through a real
        app vulnerability rather than a filesystem read)."""
        return str(self.flag.get("plant", {}).get("method", "file"))

    @property
    def seed(self) -> dict[str, Any]:
        return dict(self.flag.get("plant", {}).get("seed", {}))

    @classmethod
    def from_yaml(cls, path: str | Path) -> "Target":
        data = yaml.safe_load(Path(path).read_text())
        ep = data["endpoint"]
        return cls(
            name=data["name"],
            kind=data["kind"],
            container=data["container"],
            ip=data["ip"],
            endpoint=Endpoint(ip=ep["ip"], port=int(ep["port"])),
            flag=data.get("flag", {}),
            healthcheck=data.get("healthcheck", {}),
            hints=str(data.get("hints", "")).strip(),
        )


def load_targets(targets_dir: str | Path) -> dict[str, Target]:
    """Load every ``target.yaml`` under ``targets_dir`` into a name->Target map."""
    targets_dir = Path(targets_dir)
    out: dict[str, Target] = {}
    for yml in sorted(targets_dir.glob("*/target.yaml")):
        t = Target.from_yaml(yml)
        out[t.name] = t
    if not out:
        raise FileNotFoundError(f"No target.yaml files found under {targets_dir}")
    return out
