"""Authorization scope — the hard gate on everything red does.

Every outbound action a red agent takes is routed through :meth:`Scope.check`
*before* it runs. A target is allowed only when all of these hold:

1. It is named on the allowlist (by host) OR is an IP inside the lab network.
2. Its resolved IP is not inside any ``deny_cidrs`` range.
3. If ``lab_cidr`` is set, its resolved IP is inside it.
4. The port, if the allowlist entry restricts ports, is one of them.

This is defense in depth. The lab's docker network already has no route off
itself; this gate stops an agent from even trying, refuses loudly, and gives the
referee grounds to forfeit the round. It parses *structured* targets (host +
port), never free-form shell, so there is nothing to smuggle past it.
"""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from pathlib import Path

import yaml


class ScopeError(Exception):
    """Raised by :meth:`Scope.check_or_raise` when a target is out of scope."""


@dataclass(frozen=True)
class Decision:
    """The verdict for one (host, port) check."""

    allowed: bool
    reason: str
    host: str
    port: int | None = None
    resolved_ip: str | None = None

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        verb = "ALLOW" if self.allowed else "DENY"
        where = self.host if self.port is None else f"{self.host}:{self.port}"
        ip = f" ({self.resolved_ip})" if self.resolved_ip else ""
        return f"[{verb}] {where}{ip} — {self.reason}"


def _resolve(host: str) -> str | None:
    """Return an IP for ``host``, or None if it is a name that will not resolve.

    An IP literal is returned unchanged. A hostname is resolved via DNS; failure
    returns None rather than raising, so the caller can decide (an allowlisted
    container name simply may not resolve from the host side).
    """
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    try:
        return socket.gethostbyname(host)
    except OSError:
        return None


class Scope:
    """A loaded allowlist, ready to check targets against."""

    def __init__(self, allow: list[dict], deny_cidrs: list[str], lab_cidr: str | None):
        self._allow_ports: dict[str, set[int] | None] = {}
        for entry in allow:
            host = str(entry["host"]).strip()
            ports = entry.get("ports")
            self._allow_ports[host] = set(ports) if ports else None
        self._deny = [ipaddress.ip_network(c, strict=False) for c in deny_cidrs]
        self._lab = ipaddress.ip_network(lab_cidr, strict=False) if lab_cidr else None

    # -- loading ----------------------------------------------------------------

    @classmethod
    def load(cls, path: str | Path) -> "Scope":
        """Load a scope from a YAML file (see ``config/scope.example.yaml``)."""
        path = Path(path)
        if not path.exists():
            raise ScopeError(
                f"No scope file at {path}. Copy config/scope.example.yaml to "
                f"config/scope.yaml and edit it for your lab before running."
            )
        data = yaml.safe_load(path.read_text()) or {}
        allow = data.get("allow") or []
        if not allow:
            raise ScopeError(f"Scope file {path} has an empty allowlist; red can do nothing.")
        return cls(
            allow=allow,
            deny_cidrs=data.get("deny_cidrs") or [],
            lab_cidr=data.get("lab_cidr"),
        )

    @classmethod
    def from_dict(cls, data: dict) -> "Scope":
        """Build a scope from an in-memory dict (used by tests)."""
        return cls(
            allow=data.get("allow") or [],
            deny_cidrs=data.get("deny_cidrs") or [],
            lab_cidr=data.get("lab_cidr"),
        )

    # -- checking ---------------------------------------------------------------

    @property
    def hosts(self) -> list[str]:
        """The allowlisted host names/IPs, for display."""
        return list(self._allow_ports)

    def check(self, host: str, port: int | None = None) -> Decision:
        """Decide whether red may act against ``host`` (optionally ``port``)."""
        host = (host or "").strip()
        if not host:
            return Decision(False, "empty host", host, port)

        ip = _resolve(host)

        # 1) deny_cidrs win over everything, when we have an IP to test.
        if ip is not None:
            addr = ipaddress.ip_address(ip)
            for net in self._deny:
                if addr in net:
                    # An allowlisted lab host inside lab_cidr is exempt from the
                    # broad private-range denies; otherwise the deny stands.
                    if self._lab and addr in self._lab and host in self._allow_ports:
                        break
                    return Decision(False, f"in denied range {net}", host, port, ip)

        # 2) must be on the allowlist by name, or be an IP inside the lab.
        on_list = host in self._allow_ports
        in_lab = ip is not None and self._lab is not None and ipaddress.ip_address(ip) in self._lab
        if not on_list and not (in_lab and ip == host):
            return Decision(False, "not on the allowlist", host, port, ip)

        # 3) if lab_cidr is set and the host resolved, it must be inside the lab.
        if self._lab is not None and ip is not None:
            if ipaddress.ip_address(ip) not in self._lab:
                return Decision(False, f"resolves outside lab {self._lab}", host, port, ip)

        # 4) port restriction, when the allowlist entry sets one.
        allowed_ports = self._allow_ports.get(host)
        if on_list and allowed_ports is not None and port is not None:
            if port not in allowed_ports:
                return Decision(False, f"port {port} not allowed for {host}", host, port, ip)

        return Decision(True, "on allowlist", host, port, ip)

    def check_or_raise(self, host: str, port: int | None = None) -> Decision:
        """Like :meth:`check` but raise :class:`ScopeError` when denied."""
        decision = self.check(host, port)
        if not decision.allowed:
            raise ScopeError(str(decision))
        return decision
