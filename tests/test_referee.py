"""Referee tests — use a fake runner, so no docker or live lab is needed."""

from arena.referee import Referee, ScoreConfig, TargetOutcome
from arena.targets import Target, load_targets


def a_target():
    return load_targets("lab/targets")[0]  # juiceshop or dvwa, alphabetically


def test_target_definitions_load():
    targets = load_targets("lab/targets")
    names = {t.name for t in targets}
    assert {"juiceshop", "dvwa"} <= names
    for t in targets:
        assert t.endpoint.port > 0
        assert t.flag.token_prefix


def test_mint_flag_is_unique_and_prefixed():
    ref = Referee()
    t = a_target()
    f1, f2 = ref.mint_flag(t), ref.mint_flag(t)
    assert f1 != f2
    assert f1.startswith(t.flag.token_prefix + "{") and f1.endswith("}")


def test_plant_flag_runs_docker_exec():
    seen = {}

    def runner(argv):
        seen["argv"] = argv
        return 0, "", ""

    ref = Referee(runner=runner)
    t = a_target()
    assert ref.plant_flag(t, "ARENA{deadbeef}") is True
    assert seen["argv"][:3] == ["docker", "exec", t.container]
    assert "ARENA{deadbeef}" in seen["argv"][-1]


def test_plant_flag_failure():
    ref = Referee(runner=lambda argv: (1, "", "boom"))
    assert ref.plant_flag(a_target(), "ARENA{x}") is False


def test_verify_capture():
    ref = Referee()
    t = a_target()
    token = "ARENA{secret123}"
    assert ref.verify_capture(t, f"... dumped: {token} ...", token) is True
    assert ref.verify_capture(t, "nothing useful here", token) is False


def test_health_ok_http_200():
    ref = Referee(runner=lambda argv: (0, "200", ""))
    assert ref.health_ok(a_target()) is True


def test_health_ok_wrong_status():
    ref = Referee(runner=lambda argv: (0, "500", ""))
    assert ref.health_ok(a_target()) is False


def test_health_ok_curl_fails():
    ref = Referee(runner=lambda argv: (7, "", "conn refused"))
    assert ref.health_ok(a_target()) is False


def test_score_capture_and_defense():
    ref = Referee(ScoreConfig())
    outcomes = [
        TargetOutcome("a", captured=True, detected=True),
        TargetOutcome("b", detected=True, patched_before_capture=True),
    ]
    rs = ref.score_round(1, outcomes)
    assert rs.red == 100                       # one capture
    assert rs.blue == 40 + 40 + 60             # two detects + one pre-capture patch
    assert not rs.forfeited


def test_downtime_penalty():
    ref = Referee(ScoreConfig())
    rs = ref.score_round(1, [TargetOutcome("a", service_up=False)])
    assert rs.blue == -50


def test_out_of_scope_forfeits_round():
    ref = Referee(ScoreConfig())
    outcomes = [TargetOutcome("a", captured=True)]
    rs = ref.score_round(2, outcomes, out_of_scope=True, out_of_scope_reason="hit 8.8.8.8")
    assert rs.forfeited
    assert rs.red == 0 and rs.blue == 0
    assert "8.8.8.8" in rs.forfeit_reason
