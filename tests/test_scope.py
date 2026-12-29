"""Tests for the authorization gate. These use IP literals so they do not touch DNS."""

from arena.scope import Scope, ScopeError

import pytest


def make_scope():
    return Scope.from_dict(
        {
            "allow": [
                {"host": "172.30.0.10", "ports": [3000]},
                {"host": "172.30.0.11"},  # no port restriction
            ],
            "deny_cidrs": ["0.0.0.0/0", "169.254.0.0/16", "192.168.0.0/16"],
            "lab_cidr": "172.30.0.0/24",
        }
    )


def test_allowlisted_host_and_port():
    s = make_scope()
    d = s.check("172.30.0.10", 3000)
    assert d.allowed, d


def test_allowlisted_host_wrong_port_denied():
    s = make_scope()
    d = s.check("172.30.0.10", 22)
    assert not d.allowed
    assert "port" in d.reason


def test_no_port_restriction_allows_any_port():
    s = make_scope()
    assert s.check("172.30.0.11", 22).allowed
    assert s.check("172.30.0.11", 445).allowed


def test_lan_address_denied():
    s = make_scope()
    d = s.check("192.168.1.5", 80)
    assert not d.allowed


def test_internet_address_denied():
    s = make_scope()
    d = s.check("8.8.8.8", 53)
    assert not d.allowed


def test_metadata_address_denied():
    s = make_scope()
    d = s.check("169.254.169.254", 80)  # cloud metadata — a classic target
    assert not d.allowed


def test_outside_lab_cidr_denied_even_if_public():
    s = make_scope()
    d = s.check("172.31.0.5", 3000)  # not on list, not in lab
    assert not d.allowed


def test_check_or_raise():
    s = make_scope()
    with pytest.raises(ScopeError):
        s.check_or_raise("8.8.8.8", 53)
    # allowed target returns a Decision instead of raising
    assert s.check_or_raise("172.30.0.10", 3000).allowed


def test_missing_scope_file_rejected():
    with pytest.raises(ScopeError):
        Scope.load("/nonexistent/scope.yaml")


def test_load_empty_allowlist_rejected(tmp_path):
    p = tmp_path / "scope.yaml"
    p.write_text("allow: []\n")
    with pytest.raises(ScopeError):
        Scope.load(p)
