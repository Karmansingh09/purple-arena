"""End-to-end dry-run smoke test — no Docker, no model calls."""

import textwrap

from arena.orchestrator import Arena


def write_config(tmp_path):
    cfg = tmp_path / "arena.yaml"
    cfg.write_text(textwrap.dedent(f"""
        arena:
          name: test
          rounds: 2
          round_seconds: 30
          red_action_budget: 5
          blue_action_budget: 5
          carry_over_defenses: true
        model:
          provider: anthropic
          name: claude-sonnet-5-6
        scoring:
          flag_capture: 100
          detect_live: 40
          patch_before_capture: 60
          service_downtime_penalty: -50
          out_of_scope_forfeit: true
        paths:
          runs_dir: "{tmp_path / 'runs'}"
    """))
    return cfg


def test_dry_run_completes(tmp_path):
    arena = Arena.build(
        config_path=write_config(tmp_path),
        scope_path="config/scope.example.yaml",
        targets_dir="lab/targets",
        dry_run=True,
    )
    outcomes = arena.run()
    assert len(outcomes) == 2
    # dry-run agents take no actions: no captures, no downtime, a clean draw
    for o in outcomes:
        assert o.red_score == 0 and o.blue_score == 0
        assert o.winner == "draw"
        assert not o.forfeited
    assert arena.events.path.exists()
