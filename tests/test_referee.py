"""Referee logic tests — flag plant/verify and scoring, all with a FakeRunner."""

from arena.events import EventLog
from arena.referee import Referee
from arena.runner import FakeRunner
from arena.targets import Endpoint, Target

import pytest


def make_target(name="juiceshop"):
    return Target(
        name=name, kind="http", container=name, ip="172.30.0.10",
        endpoint=Endpoint("172.30.0.20", 3000),
        flag={"token_prefix": "ARENA", "plant": {"method": "exec", "path": "/flag.txt"},
              "verify": {"method": "loot_contains"}},
        healthcheck={"method": "http", "path": "/", "expect_status": 200},
    )


CONFIG = {
    "scoring": {
        "flag_capture": 100, "detect_live": 40, "patch_before_capture": 60,
        "service_downtime_penalty": -50, "out_of_scope_forfeit": True,
    }
}


@pytest.fixture
def ref(tmp_path):
    targets = {"juiceshop": make_target()}
    log = EventLog(tmp_path / "events.jsonl")
    return Referee(CONFIG, targets, FakeRunner(), log)


def test_plant_mints_unique_tokens(ref):
    f1 = ref.plant_flags(1)["juiceshop"]
    t1 = f1.token
    f2 = ref.plant_flags(2)["juiceshop"]
    assert t1 != f2.token
    assert f1.token.startswith("ARENA{") and f1.token.endswith("}")


def test_verify_capture_positive(ref):
    flag = ref.plant_flags(1)["juiceshop"]
    loot = f"dumped file contents:\n{flag.token}\n<eof>"
    assert ref.verify_capture("juiceshop", loot, 1) is True


def test_verify_capture_negative(ref):
    ref.plant_flags(1)
    assert ref.verify_capture("juiceshop", "ARENA{wrongwrongwrong}", 1) is False


def test_verify_unknown_target(ref):
    ref.plant_flags(1)
    assert ref.verify_capture("nope", "anything", 1) is False


def test_score_red_capture(ref):
    out = ref.score_round(1, captures=["juiceshop"], detections=[], patched=[], downed=[])
    assert out.red_score == 100 and out.blue_score == 0
    assert out.winner == "red"


def test_score_blue_detect_and_patch(ref):
    out = ref.score_round(1, captures=[], detections=["juiceshop"], patched=["juiceshop"], downed=[])
    assert out.blue_score == 100 and out.red_score == 0
    assert out.winner == "blue"


def test_score_downtime_penalty(ref):
    out = ref.score_round(1, captures=[], detections=["juiceshop"], patched=[], downed=["juiceshop"])
    assert out.blue_score == 40 - 50  # detect minus downtime


def test_out_of_scope_forfeits(ref):
    out = ref.score_round(1, captures=["juiceshop"], detections=[], patched=[], downed=[],
                          out_of_scope="8.8.8.8:53")
    assert out.forfeited is True
    assert out.winner == "void"
    assert out.red_score == 0  # capture does not count in a voided round


def test_plant_uses_runner(ref):
    ref.plant_flags(1)
    # the fake runner recorded a write into the juiceshop container
    containers = [c for c, _ in ref.runner.calls]
    assert "juiceshop" in containers
