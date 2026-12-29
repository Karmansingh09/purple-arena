"""Tool-layer tests — focus on the scope gate on red, with a FakeRunner."""

from arena.events import EventLog
from arena.runner import ExecResult, FakeRunner
from arena.scope import Scope
from arena.targets import Endpoint, Target
from arena.tools import ToolBox, extract_hosts, split_host_port


def make_scope():
    return Scope.from_dict(
        {
            "allow": [{"host": "172.30.0.20", "ports": [3000]}],
            "deny_cidrs": ["0.0.0.0/0", "192.168.0.0/16"],
            "lab_cidr": "172.30.0.0/24",
        }
    )


def make_box(tmp_path, runner=None):
    targets = {
        "juiceshop": Target(
            name="juiceshop", kind="http", container="juiceshop", ip="172.30.0.10",
            endpoint=Endpoint("172.30.0.20", 3000), flag={"token_prefix": "ARENA"},
            healthcheck={"method": "http", "path": "/", "expect_status": 200},
        )
    }
    return ToolBox(
        scope=make_scope(),
        runner=runner or FakeRunner(),
        events=EventLog(tmp_path / "ev.jsonl"),
        targets=targets,
    )


def test_submit_loot_resolves_ip_to_target_name(tmp_path):
    # Regression: red names the sensor IP it attacked, but flags are keyed by
    # target name. The loot must be filed under the name, or the capture is lost.
    box = make_box(tmp_path)
    content, is_err = box.run_tool(
        "red", "submit_loot", {"target": "172.30.0.20", "loot": "ARENA{deadbeef}"}
    )
    assert not is_err
    assert "172.30.0.20" not in box.loot          # not under the raw IP
    assert box.loot["juiceshop"].strip() == "ARENA{deadbeef}"  # under the name


def test_submit_loot_unknown_target_falls_back_to_raw(tmp_path):
    box = make_box(tmp_path)
    box.run_tool("red", "submit_loot", {"target": "mystery", "loot": "x"})
    assert "mystery" in box.loot


def test_split_host_port_forms():
    assert split_host_port("172.30.0.20") == ("172.30.0.20", None)
    assert split_host_port("172.30.0.20:3000") == ("172.30.0.20", 3000)
    assert split_host_port("http://172.30.0.20:3000/x") == ("172.30.0.20", 3000)
    assert split_host_port("https://juiceshop/path") == ("juiceshop", None)


def test_red_run_url_form_target_is_allowed(tmp_path):
    # the exact shape that voided the first live round
    from arena.runner import ExecResult, FakeRunner
    runner = FakeRunner(results={"bash": ExecResult(0, "<html>", "")})
    box = make_box(tmp_path, runner)
    content, is_error = box.run_tool("red", "run", {
        "command": "curl http://172.30.0.20:3000/ftp/flag.txt%2500.md",
        "targets": ["http://172.30.0.20:3000"],
    })
    assert not is_error, content
    assert box.out_of_scope is None
    assert "juiceshop" in box.attacked


def test_extract_hosts_from_command():
    hosts = extract_hosts("sqlmap -u http://172.30.0.20:3000/x && curl http://8.8.8.8/")
    assert "172.30.0.20" in hosts
    assert "8.8.8.8" in hosts


def test_red_run_allowed_target_executes(tmp_path):
    runner = FakeRunner(results={"bash": ExecResult(0, "Nmap scan report ...", "")})
    box = make_box(tmp_path, runner)
    content, is_error = box.run_tool("red", "run", {
        "command": "nmap -Pn 172.30.0.20",
        "targets": ["172.30.0.20"],
    })
    assert not is_error
    assert "Nmap scan report" in content
    assert box.out_of_scope is None


def test_red_run_offscope_declared_target_refused(tmp_path):
    box = make_box(tmp_path)
    content, is_error = box.run_tool("red", "run", {
        "command": "curl http://8.8.8.8",
        "targets": ["8.8.8.8"],
    })
    assert is_error
    assert "out of scope" in content.lower()
    assert box.out_of_scope is not None            # round will be forfeited


def test_red_run_hidden_host_in_command_refused(tmp_path):
    # declares only the allowed target but the command also hits a denied host
    box = make_box(tmp_path)
    content, is_error = box.run_tool("red", "run", {
        "command": "curl http://172.30.0.20:3000 && curl http://192.168.1.1",
        "targets": ["172.30.0.20"],
    })
    assert is_error
    assert box.out_of_scope is not None


def test_red_run_requires_declared_targets(tmp_path):
    box = make_box(tmp_path)
    content, is_error = box.run_tool("red", "run", {"command": "whoami", "targets": []})
    assert is_error
    assert "declare" in content.lower()


def test_red_submit_loot_records(tmp_path):
    box = make_box(tmp_path)
    _c, err = box.run_tool("red", "submit_loot", {"target": "juiceshop", "loot": "ARENA{abc}"})
    assert not err
    assert "ARENA{abc}" in box.loot["juiceshop"]


def test_blue_patch_runs_in_target_container(tmp_path):
    runner = FakeRunner(results={"sh": ExecResult(0, "done", "")})
    box = make_box(tmp_path, runner)
    _c, err = box.run_tool("blue", "patch", {
        "target": "juiceshop", "command": "chmod 600 /app/ftp/flag.txt",
    })
    assert not err
    assert box.patches and box.patches[0]["target"] == "juiceshop"
    # it execed into the target container, not the red box
    assert ("juiceshop", ["sh", "-c", "chmod 600 /app/ftp/flag.txt"]) in box.runner.calls


def test_blue_patch_unknown_target(tmp_path):
    box = make_box(tmp_path)
    _c, err = box.run_tool("blue", "patch", {"target": "ghost", "command": "echo hi"})
    assert err


def test_blue_raise_detection_records(tmp_path):
    box = make_box(tmp_path)
    _c, err = box.run_tool("blue", "raise_detection", {
        "target": "juiceshop", "evidence": "' OR 1=1 in body", "attack_type": "sql-injection",
    })
    assert not err
    assert box.detections[0]["attack_type"] == "sql-injection"
