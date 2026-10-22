"""Rollback tests never connect SSH or execute production commands."""
import importlib.util
from pathlib import Path
import pytest
import hashlib
import json
import os
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def load_deployer():
    spec = importlib.util.spec_from_file_location(
        "guarded_deploy_test", ROOT / "quant/scripts/deploy_rust_binary.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rollback_runner(*, missing_ops=False, activation_failure=False):
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        if command.startswith("ls -t "):
            return True, "/opt/xnlh/bin/xnlh-real.bak-aaaaaaaa", ""
        if command.startswith("sha256sum "):
            if missing_ops:
                return False, "", "ops backup missing"
            return True, "\n".join([
                "a" * 64 + "  /opt/xnlh/bin/xnlh-real.bak-aaaaaaaa",
                "b" * 64 + "  /opt/xnlh/bin/xnlh-ops.bak-aaaaaaaa",
                "c" * 64 + "  /opt/xnlh/bin/xnlh-real",
                "d" * 64 + "  /opt/xnlh/bin/xnlh-ops",
            ]), ""
        if activation_failure:
            # Old code ignores these failures and then reports success.
            if "is-active" in command:
                return True, "active", ""
            return False, "", "simulated remote command failure"
        return True, "active", ""
    return run, commands


def test_rollback_rejects_missing_ops_backup_before_mutation(monkeypatch):
    module = load_deployer()
    runner, commands = rollback_runner(missing_ops=True)
    monkeypatch.setattr(module, "test_connectivity", lambda **kw: True)
    monkeypatch.setattr(module, "run_ssh", runner)
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    with pytest.raises(RuntimeError):
        module.execute_rollback("aaaaaaaa")
    assert not any("systemctl stop" in c or "cp -f " in c for c in commands)


def test_rollback_remote_failure_is_never_reported_success(monkeypatch):
    module = load_deployer()
    runner, _ = rollback_runner(activation_failure=True)
    monkeypatch.setattr(module, "test_connectivity", lambda **kw: True)
    monkeypatch.setattr(module, "run_ssh", runner)
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    with pytest.raises(RuntimeError):
        module.execute_rollback("aaaaaaaa")


def test_rollback_dry_run_performs_readonly_preflight(monkeypatch):
    module = load_deployer()
    runner, commands = rollback_runner()
    monkeypatch.setattr(module, "test_connectivity", lambda **kw: True)
    monkeypatch.setattr(module, "run_ssh", runner)
    module.execute_rollback("aaaaaaaa", dry_run=True)
    assert len(commands) == 2
    assert commands[0].startswith("ls -t ")
    assert commands[1].startswith("sha256sum -- ")


def test_rollback_ambiguous_selection_is_rejected(monkeypatch):
    module = load_deployer()
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        return True, "\n".join([
            "/opt/xnlh/bin/xnlh-real.bak-aaaaaaaa1",
            "/opt/xnlh/bin/xnlh-real.bak-aaaaaaaa2",
        ]), ""
    monkeypatch.setattr(module, "test_connectivity", lambda **kw: True)
    monkeypatch.setattr(module, "run_ssh", run)
    with pytest.raises(RuntimeError, match="exactly one"):
        module.execute_rollback("aaaaaaaa")
    assert len(calls) == 1


def test_rollback_missing_completion_receipt_is_rejected(monkeypatch):
    module = load_deployer()
    runner, _ = rollback_runner()
    monkeypatch.setattr(module, "test_connectivity", lambda **kw: True)
    monkeypatch.setattr(module, "run_ssh", runner)
    with pytest.raises(RuntimeError, match="not confirmed"):
        module.execute_rollback("aaaaaaaa")


FAKE_TOOLS = r"""#!/usr/bin/env python3
import hashlib,json,os,sys
from pathlib import Path
name=Path(sys.argv[0]).name
args=sys.argv[1:]
root=Path(os.environ["ROLLBACK_FIXTURE"])
p=root/"state.json"
state=json.loads(p.read_text())
with (root/"commands.log").open("a") as f:f.write(name+" "+" ".join(args)+"\n")
mode=os.environ.get("ROLLBACK_CASE","healthy")
def save():p.write_text(json.dumps(state))
if name=="sudo":
    assert args[0]=="-n"
    os.execvpe(args[1],args[1:],os.environ)
elif name=="systemctl":
    if args[0]=="show":
        keys=[args[i+1] for i,x in enumerate(args) if x=="-p"]
        values={"MainPID":str(state["pid"]),"ActiveState":state["active"],"NRestarts":"0"}
        for key in keys:
            print(values[key] if "--value" in args else key+"="+values[key])
    elif args[0]=="stop":
        if mode=="stop_refused":sys.exit(7)
        if mode!="stop_ignored":state.update(pid=0,active="inactive")
        save()
    elif args[0]=="start":
        if mode=="start_failed":sys.exit(8)
        state.update(pid=100 if mode=="same_pid" else 101,active="active")
        state["running_sha"]=hashlib.sha256(Path(state["real"]).read_bytes()).hexdigest()
        if mode=="wrong_started_exe":state["running_sha"]="0"*64
        save()
    else:sys.exit(90)
elif name=="sha256sum":
    target=args[-1]
    if target.startswith("/proc/"):
        print(state["running_sha"]+"  "+target)
    else:os.execv("/usr/bin/sha256sum",["sha256sum",*args])
elif name=="pgrep":
    sys.exit(2 if mode=="pgrep_failed" else 0 if mode=="residual_process" else 1)
elif name=="sleep":
    pass
elif name=="install":
    if mode=="stage_failed":sys.exit(9)
    if mode=="pid_drift_after_stage":
        state["pid"]=199
        save()
    os.execv("/usr/bin/install",["install",*args])
elif name=="mv":
    if mode=="replace_real_failed" and args[-1]==state["real"]:sys.exit(10)
    os.execv("/usr/bin/mv",["mv",*args])
else:sys.exit(91)
"""


def shell_fixture(tmp_path, case):
    root = tmp_path / "rollback fixture"
    root.mkdir()
    targets = root / "bin space"
    targets.mkdir()
    backups = root / "backup"
    backups.mkdir()
    tools = root / "tools"
    tools.mkdir()
    for name in ["sudo", "systemctl", "sha256sum", "pgrep", "sleep", "install", "mv"]:
        tool = tools / name
        tool.write_text(FAKE_TOOLS)
        tool.chmod(0o755)
    real, ops = targets / "xnlh-real", targets / "xnlh-ops"
    backup_real, backup_ops = backups / "old real", backups / "old ops"
    real.write_bytes(b"current-real")
    ops.write_bytes(b"current-ops")
    backup_real.write_bytes(b"old-real")
    backup_ops.write_bytes(b"old-ops")
    sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    kwargs = dict(
        backup_real=str(backup_real), backup_ops=str(backup_ops),
        expected_real_sha=sha(backup_real), expected_ops_sha=sha(backup_ops),
        current_real_sha=sha(real), current_ops_sha=sha(ops), bin_dir=str(targets),
    )
    state = dict(pid=0 if case=="initially_inactive" else 100,
                 active="inactive" if case=="initially_inactive" else "active",
                 running_sha=kwargs["current_real_sha"],real=str(real))
    if case=="wrong_current_exe":
        state["running_sha"]="0"*64
    (root/"state.json").write_text(json.dumps(state))
    if case=="bad_backup":
        backup_ops.write_bytes(b"corrupt-backup")
    if case=="disk_drift":
        ops.write_bytes(b"changed-current-ops")
    env = dict(os.environ, PATH=str(tools)+os.pathsep+os.environ["PATH"],
               ROLLBACK_FIXTURE=str(root), ROLLBACK_CASE=case)
    return root, real, ops, kwargs, env


@pytest.mark.parametrize("case", [
    "healthy", "initially_inactive", "bad_backup", "disk_drift", "wrong_current_exe",
    "stage_failed", "pid_drift_after_stage", "stop_refused", "stop_ignored",
    "residual_process", "pgrep_failed", "replace_real_failed", "start_failed", "wrong_started_exe",
    "same_pid",
])
def test_generated_rollback_runs_real_file_operations_and_guards(tmp_path, case):
    module = load_deployer()
    root, real, ops, kwargs, env = shell_fixture(tmp_path, case)
    script = root / "rollback.sh"
    script.write_text(module.render_guarded_rollback_script(**kwargs))
    syntax = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
    assert syntax.returncode == 0, syntax.stderr
    result = subprocess.run(["bash", str(script)], env=env, capture_output=True,
                            text=True, timeout=20)
    commands = (root/"commands.log").read_text()
    state = json.loads((root/"state.json").read_text())
    if case in ("healthy", "initially_inactive"):
        assert result.returncode == 0, result.stdout+result.stderr
        assert "ROLLBACK_VERIFIED " in result.stdout
        assert real.read_bytes() == b"old-real" and ops.read_bytes() == b"old-ops"
        assert state["pid"] == 101 and state["active"] == "active"
        assert commands.index("install ") < commands.index("systemctl stop ")
        assert commands.index("systemctl stop ") < commands.index("mv ")
        assert commands.index("mv ") < commands.index("systemctl start ")
        assert not list(real.parent.glob("*.rollback-stage-*"))
    else:
        assert result.returncode != 0
        assert "ROLLBACK_VERIFIED " not in result.stdout
    if case in ("bad_backup", "disk_drift", "wrong_current_exe", "stage_failed",
                "pid_drift_after_stage"):
        assert "systemctl stop " not in commands
        assert real.read_bytes() == b"current-real"
    if case in ("stop_refused", "stop_ignored", "residual_process", "pgrep_failed"):
        assert "\nmv " not in commands
        assert real.read_bytes() == b"current-real" and ops.read_bytes() == b"current-ops"
    if case == "replace_real_failed":
        assert "systemctl start " not in commands
        assert state["pid"] == 0
        assert real.read_bytes() == b"current-real" and ops.read_bytes() == b"old-ops"
    assert (root/"backup/old real").read_bytes() == b"old-real"


@pytest.mark.parametrize("field,value", [
    ("expected_real_sha", "short"),
    ("current_ops_sha", "G"*64),
    ("backup_ops", "/tmp/invalid\npath"),
    ("backup_real", "relative/path"),
])
def test_renderer_rejects_untrusted_parameters_before_execution(tmp_path, field, value):
    module = load_deployer()
    _, _, _, kwargs, _ = shell_fixture(tmp_path, "healthy")
    kwargs[field] = value
    with pytest.raises(ValueError):
        module.render_guarded_rollback_script(**kwargs)


@pytest.mark.parametrize("valid", [True, False])
def test_execute_rollback_validates_exact_target_receipt(monkeypatch, valid):
    module = load_deployer()
    runner, calls = rollback_runner()
    def run(command, **kwargs):
        if command.startswith("#!/usr/bin/env bash"):
            calls.append(command)
            real_sha = "a"*64 if valid else "0"*64
            return True, "ROLLBACK_VERIFIED real="+real_sha+" ops="+"b"*64+" pid=101", ""
        return runner(command, **kwargs)
    monkeypatch.setattr(module, "test_connectivity", lambda **kw: True)
    monkeypatch.setattr(module, "run_ssh", run)
    if valid:
        module.execute_rollback("aaaaaaaa")
    else:
        with pytest.raises(RuntimeError, match="not confirmed"):
            module.execute_rollback("aaaaaaaa")


@pytest.mark.parametrize("duplicate", [False, True])
def test_rollback_rejects_incomplete_or_duplicate_sha_receipt(monkeypatch, duplicate):
    module = load_deployer()
    runner, calls = rollback_runner()
    def run(command, **kwargs):
        ok, output, err = runner(command, **kwargs)
        if command.startswith("sha256sum "):
            output = output+"\n"+output.splitlines()[0] if duplicate else "not-a-sha"
        return ok, output, err
    monkeypatch.setattr(module, "test_connectivity", lambda **kw: True)
    monkeypatch.setattr(module, "run_ssh", run)
    with pytest.raises(RuntimeError):
        module.execute_rollback("aaaaaaaa")
    assert len(calls) == 2
