"""Exercise the real cutover script against stub service commands and a real SQLite ledger."""
import hashlib
import os
import sqlite3
import stat
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "release_cutover.py"
OLD_BYTES, NEW_BYTES = b"old-binary", b"new-binary"

# systemctl stub: state lives in files so the "process" follows the binary on disk.
SYSTEMCTL = r"""#!/usr/bin/env bash
S=$STUB_DIR
case "$1" in
  stop) rm -f "$S/active"; exit 0;;
  start) echo "$(cat "$S/starts" 2>/dev/null)x" > "$S/starts"; cp "$STUB_BIN" "$S/exe"
         if [ "$(sha256sum "$STUB_BIN" | cut -d' ' -f1)" != "$STUB_BAD_SHA" ]; then touch "$S/active"; else rm -f "$S/active"; fi
         if [ -n "${STUB_ON_START:-}" ]; then eval "$STUB_ON_START"; fi
         if [ -z "${STUB_NO_HEARTBEAT:-}" ]; then echo "$(date -u +'%F %T') [Heartbeat] Equity: $750.00 | Margin: $0.00 | Positions: 0 | Exposure: 0%" >> "$STUB_LOG"; fi
         exit 0;;
  is-active) [ -e "$S/active" ] && echo active || echo inactive; exit 0;;
  show) case "$3" in MainPID) echo 4242;; NRestarts) echo 0;; esac; exit 0;;
esac
"""
# sudo stub: run the command unprivileged, mapping the running process image to the stub file.
SUDO = r"""#!/usr/bin/env bash
if [ "$1" = "sha256sum" ] && [ "$2" = "/proc/4242/exe" ]; then
  [ -e "$STUB_DIR/active" ] || exit 1
  sha256sum "$STUB_DIR/exe"; exit 0
fi
if [ "$1" = "install" ] && [ "$2" = "-m" ]; then shift 3; cp "$1" "$2"; exit $?; fi
if [ "$1" = "install" ] && [ "$2" = "-d" ]; then mkdir -p "$3"; exit $?; fi
exec "$@"
"""


def sha(data):
    return hashlib.sha256(data).hexdigest()


def make_env(tmp_path, kill="0", heartbeat_positions=0, bad_sha="", on_start=""):
    stub = tmp_path / "stub"
    stub.mkdir()
    for name, body in (("systemctl", SYSTEMCTL), ("sudo", SUDO)):
        path = stub / name
        path.write_text(body, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    binary, stage = tmp_path / "xnlh-real", tmp_path / "stage"
    binary.write_bytes(OLD_BYTES)
    stage.write_bytes(NEW_BYTES)
    (stub / "exe").write_bytes(OLD_BYTES)
    (stub / "active").touch()
    db = tmp_path / "trading_log.db"
    with sqlite3.connect(db) as conn:
        conn.executescript("CREATE TABLE shadow_state(key TEXT PRIMARY KEY, value TEXT);"
                           "CREATE TABLE trades(trade_id TEXT);"
                           "INSERT INTO trades VALUES('a'),('b');")
        conn.executemany("INSERT INTO shadow_state VALUES(?,?)",
                         [("peak_equity", "800.0"), ("kill_switch_stopped", kill),
                          ("consecutive_losses", "1"), ("capital", "750.0")])
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    log = tmp_path / "trading.log"
    log.write_text(f"{now} [Heartbeat] Equity: $750.00 | Margin: $0.00 | Positions: {heartbeat_positions} | Exposure: 0%\n",
                   encoding="utf-8")
    env = dict(os.environ, PATH=f"{stub}{os.pathsep}{os.environ['PATH']}", STUB_DIR=str(stub), STUB_BIN=str(binary),
               STUB_BAD_SHA=bad_sha, STUB_ON_START=on_start, STUB_DB=str(db), STUB_LOG=str(log))
    work = tmp_path / "work"
    work.mkdir()
    argv = [sys.executable, "-I", str(SCRIPT), "--new", sha(NEW_BYTES), "--stage", str(stage),
            "--backup-dir", str(tmp_path / "backup"), "--work", str(work), "--bin", str(binary), "--db", str(db),
            "--log", str(log), "--settle", "0.3", "--heartbeat-grace", "0.5", "--poll", "0.1", "--minute", "20"]
    return argv, env, binary, stage, stub


def run(argv, env):
    return subprocess.run(argv, env=env, capture_output=True, text=True, timeout=60, check=False)


def test_healthy_release_swaps_binary(tmp_path):
    argv, env, binary, stage, stub = make_env(tmp_path)
    result = run(argv, env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert binary.read_bytes() == NEW_BYTES
    assert not stage.exists()
    assert (tmp_path / "backup" / "xnlh-real").read_bytes() == OLD_BYTES
    assert (stub / "active").exists()


def test_open_position_skips_without_touching_service(tmp_path):
    argv, env, binary, stage, stub = make_env(tmp_path, heartbeat_positions=1)
    result = run(argv, env)
    assert result.returncode == 9
    assert "positions open" in result.stdout
    assert binary.read_bytes() == OLD_BYTES and stage.exists()
    assert not (stub / "starts").exists() and (stub / "active").exists()


def test_active_kill_switch_is_left_for_a_human(tmp_path):
    argv, env, binary, _, stub = make_env(tmp_path, kill="1")
    result = run(argv, env)
    assert result.returncode == 9
    assert binary.read_bytes() == OLD_BYTES and (stub / "active").exists()


def test_outside_window_skips(tmp_path):
    argv, env, binary, *_ = make_env(tmp_path)
    argv[argv.index("--minute") + 1] = "57"
    result = run(argv, env)
    assert result.returncode == 9
    assert binary.read_bytes() == OLD_BYTES


def test_check_mode_changes_nothing(tmp_path):
    argv, env, binary, stage, stub = make_env(tmp_path)
    result = run(argv + ["--check"], env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "CHECK OK" in result.stdout
    assert binary.read_bytes() == OLD_BYTES and stage.exists()
    assert not (tmp_path / "backup").exists() and not (stub / "starts").exists()


def test_crash_on_start_rolls_back_to_old_binary(tmp_path):
    argv, env, binary, _, stub = make_env(tmp_path, bad_sha=sha(NEW_BYTES))
    result = run(argv, env)
    assert result.returncode == 20, result.stdout + result.stderr
    assert binary.read_bytes() == OLD_BYTES
    assert (stub / "active").exists()


def test_fatal_log_line_rolls_back(tmp_path):
    line = "$(date -u +'%Y-%m-%d %H:%M:%S') [Entry] 全账户暂停入场：风控状态待恢复：x"
    argv, env, binary, *_ = make_env(tmp_path, on_start=f'[ "$(sha256sum "$STUB_BIN" | cut -d" " -f1)" = "{sha(NEW_BYTES)}" ] && echo "{line}" >> "$STUB_LOG"')
    result = run(argv, env)
    assert result.returncode == 20, result.stdout + result.stderr
    assert binary.read_bytes() == OLD_BYTES


def test_guarded_state_change_rolls_back(tmp_path):
    update = """python3 -c "import os,sqlite3;c=sqlite3.connect(os.environ['STUB_DB']);c.execute(\\"UPDATE shadow_state SET value='1' WHERE key='kill_switch_stopped'\\");c.commit()" """
    argv, env, binary, *_ = make_env(tmp_path, on_start=f'[ "$(sha256sum "$STUB_BIN" | cut -d" " -f1)" = "{sha(NEW_BYTES)}" ] && {update}')
    result = run(argv, env)
    assert result.returncode == 20, result.stdout + result.stderr
    assert binary.read_bytes() == OLD_BYTES


def edit_stub(stub, name, old, new):
    path = stub / name
    body = path.read_text(encoding="utf-8")
    assert old in body
    path.write_text(body.replace(old, new), encoding="utf-8")


def assert_old_running(binary, stub):
    assert binary.read_bytes() == OLD_BYTES
    assert (stub / "active").exists()
    assert (stub / "exe").read_bytes() == OLD_BYTES


def test_every_outcome_prints_done(tmp_path):
    argv, env, _, stage, _ = make_env(tmp_path)
    stage.unlink()
    result = run(argv, env)
    assert result.returncode == 9, result.stdout + result.stderr
    assert result.stdout.count("DONE rc=9") == 1


def test_future_heartbeat_is_not_fresh(tmp_path):
    argv, env, binary, *_ = make_env(tmp_path)
    later = (datetime.now(timezone.utc) + timedelta(hours=2)).strftime("%Y-%m-%d %H:%M:%S")
    Path(env["STUB_LOG"]).write_text(f"{later} [Heartbeat] Positions: 0\n", encoding="utf-8")
    result = run(argv, env)
    assert result.returncode == 9, result.stdout + result.stderr
    assert binary.read_bytes() == OLD_BYTES


def test_missing_guarded_key_is_left_for_a_human(tmp_path):
    argv, env, binary, *_ = make_env(tmp_path)
    with closing(sqlite3.connect(env["STUB_DB"])) as conn:
        conn.execute("DELETE FROM shadow_state WHERE key='peak_equity'")
        conn.commit()
    result = run(argv, env)
    assert result.returncode == 9, result.stdout + result.stderr
    assert "guarded key is missing" in result.stdout
    assert binary.read_bytes() == OLD_BYTES


def test_ledger_lost_after_a_heartbeat_still_rolls_back(tmp_path):
    lose_ledger = '(sleep 0.25; rm -f "$STUB_DB") > /dev/null 2>&1 &'
    argv, env, binary, _, stub = make_env(tmp_path, on_start=lose_ledger)
    argv[argv.index("--settle") + 1] = "0.6"
    result = run(argv, env)
    assert result.returncode == 20, result.stdout + result.stderr
    assert "unreadable" in result.stdout
    assert_old_running(binary, stub)


def test_ledger_unreadable_after_stop_restarts_old_binary(tmp_path):
    argv, env, binary, _, stub = make_env(tmp_path)
    edit_stub(stub, "systemctl", 'stop) rm -f "$S/active";', 'stop) rm -f "$S/active" "$STUB_DB";')
    result = run(argv, env)
    assert result.returncode == 10, result.stdout + result.stderr
    assert result.stdout.count("DONE rc=10") == 1
    assert_old_running(binary, stub)


def test_ledger_unreadable_after_start_rolls_back(tmp_path):
    argv, env, binary, _, stub = make_env(tmp_path, on_start='rm -f "$STUB_DB"')
    result = run(argv, env)
    assert result.returncode == 20, result.stdout + result.stderr
    assert result.stdout.count("DONE rc=20") == 1
    assert_old_running(binary, stub)


def test_unknown_service_state_never_swaps(tmp_path):
    argv, env, binary, stage, stub = make_env(tmp_path)
    edit_stub(stub, "systemctl", 'stop) rm -f "$S/active"; exit 0;;', "stop) exit 1;;")
    edit_stub(stub, "systemctl", 'is-active) [ -e "$S/active" ] && echo active || echo inactive; exit 0;;',
              "is-active) exit 1;;")
    result = run(argv, env)
    assert result.returncode == 21, result.stdout + result.stderr
    assert binary.read_bytes() == OLD_BYTES and stage.exists()
    assert not (stub / "starts").exists()


def test_bad_digest_after_swap_restores_old_and_never_starts_it(tmp_path):
    argv, env, binary, _, stub = make_env(tmp_path)
    edit_stub(stub, "sudo", 'exec "$@"',
              'if [ "$1" = "mv" ] && [[ "$3" != *rollback-stage ]]; then "$@"; printf BROKEN > "$4"; exit 0; fi\n'
              'exec "$@"')
    result = run(argv, env)
    assert result.returncode == 10, result.stdout + result.stderr
    assert (stub / "starts").read_text(encoding="utf-8").strip() == "x"
    assert_old_running(binary, stub)


def test_failed_rollback_install_never_starts_the_bad_binary(tmp_path):
    argv, env, binary, _, stub = make_env(tmp_path, bad_sha=sha(NEW_BYTES))
    edit_stub(stub, "sudo", 'if [ "$1" = "install" ] && [ "$2" = "-m" ]; then',
              'if [ "$1" = "install" ] && [[ "$5" == *rollback-stage ]]; then exit 1; fi\n'
              'if [ "$1" = "install" ] && [ "$2" = "-m" ]; then')
    result = run(argv, env)
    assert result.returncode == 21, result.stdout + result.stderr
    assert binary.read_bytes() == NEW_BYTES
    assert not (stub / "active").exists()
    assert (stub / "starts").read_text(encoding="utf-8").strip() == "x"


def test_rollback_checks_the_running_process(tmp_path):
    new_sha = sha(NEW_BYTES)
    wrong_process = (f'if [ "$(sha256sum "$STUB_BIN" | cut -d" " -f1)" = "{new_sha}" ]; then rm -f "$S/active"; '
                     'else printf OTHER > "$S/exe"; fi')
    argv, env, binary, *_ = make_env(tmp_path, on_start=wrong_process)
    result = run(argv, env)
    assert result.returncode == 21, result.stdout + result.stderr
    assert binary.read_bytes() == OLD_BYTES


def test_no_new_heartbeat_rolls_back(tmp_path):
    argv, env, binary, _, stub = make_env(tmp_path)
    env["STUB_NO_HEARTBEAT"] = "1"
    result = run(argv, env)
    assert result.returncode == 20, result.stdout + result.stderr
    assert "no heartbeat" in result.stdout
    assert_old_running(binary, stub)


def test_transient_ledger_read_failure_does_not_roll_back(tmp_path):
    hide_then_restore = ('mv "$STUB_DB" "$STUB_DB.hidden"; (sleep 0.25; mv "$STUB_DB.hidden" "$STUB_DB") '
                         '> /dev/null 2>&1 &')
    argv, env, binary, *_ = make_env(tmp_path, on_start=hide_then_restore)
    argv[argv.index("--settle") + 1] = "0.8"
    result = run(argv, env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert binary.read_bytes() == NEW_BYTES


def test_orphan_tracking_key_is_reported_but_allowed_by_default(tmp_path):
    # Deliberate: a stuck tracking key is what some fixes must be deployed to repair.
    argv, env, binary, *_ = make_env(tmp_path)
    with closing(sqlite3.connect(env["STUB_DB"])) as conn:
        conn.execute("INSERT INTO shadow_state VALUES('entry_time_X','fixture')")
        conn.commit()
    result = run(argv, env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "entry_time_X" in result.stdout
    assert binary.read_bytes() == NEW_BYTES
    tmp2 = tmp_path / "strict"
    tmp2.mkdir()
    argv, env, binary, *_ = make_env(tmp2)
    with closing(sqlite3.connect(env["STUB_DB"])) as conn:
        conn.execute("INSERT INTO shadow_state VALUES('entry_time_X','fixture')")
        conn.commit()
    result = run(argv + ["--require-no-tracking"], env)
    assert result.returncode == 9
    assert binary.read_bytes() == OLD_BYTES


# release_real.sh runs against stubs for every outside command, so nothing here reaches a network.
SHELL_STUB = r"""#!/usr/bin/env python3
import gzip, hashlib, os, pathlib, shutil, sys
root = pathlib.Path(os.environ["FIXTURE"])
mode = os.environ["FIXTURE_MODE"]
cmd = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
SHA = "e764f445724ff03891999d0eb30e51d2365bcce9"
if cmd == "sleep":
    sys.exit(0)
if cmd == "cargo":
    sys.exit(0)
if cmd == "git":
    with (root / "git-trace").open("a") as f:
        f.write(" ".join(args) + "\n")
    if "rev-parse" in args:
        print(SHA)
    elif "ls-remote" in args:
        print((SHA if (root / "pushed").exists() else "0" * 40) + "\trefs/heads/main")
    elif "status" in args:
        pass
    elif "push" in args:
        (root / "pushed").touch()
    sys.exit(0)
if cmd == "scp":
    shutil.copyfile(args[-2], root / pathlib.Path(args[-1].split(":", 1)[1]).name)
    sys.exit(0)
if cmd == "ssh":
    a = args[args.index("fixture.invalid") + 1:]
    s = " ".join(a)
    with (root / "trace").open("a") as f:
        f.write(s + "\n")
    if s == "echo pong":
        print("pong")
    elif a[0] == "sha256sum":
        name = pathlib.Path(a[1]).name
        data = b"old-file" if name == "xnlh-real" else (root / name).read_bytes()
        print(hashlib.sha256(data).hexdigest(), a[1])
    elif s.startswith("rm -rf /tmp") and "mkdir" in s:
        (root / "remote-work").touch()
    elif s.startswith("gzip -dc "):
        (root / "remote-stage").write_bytes(gzip.decompress((root / "xnlh-real.gz").read_bytes()))
        if mode == "stage_disconnect":
            sys.exit(255)
        print("STAGED")
    elif s.startswith("python3 -I "):
        print("CHECK OK")
    elif s.startswith("cd /tmp"):
        print("started")
    elif s.startswith("cat "):
        print({"released": "DONE rc=0", "rolled_back": "DONE rc=20", "no_done": "still running"}[mode])
    elif s.startswith("sudo rm -f ") or (s.startswith("rm -rf ") and "/tmp" in s):
        if mode == "cleanup_denied":
            sys.exit(70)
        for name in ("remote-work", "remote-stage", "xnlh-real.gz", "release_cutover.py"):
            (root / name).unlink(missing_ok=True)
    else:
        sys.exit(92)
    sys.exit(0)
sys.exit(93)
"""
SHELL_SCRIPT = SCRIPT.with_name("release_real.sh")
GATE_PASS = 'print("RESULT: 12/12 PASS")'
GATE_LIES = 'print("RESULT: 12/12 PASS"); raise SystemExit(1)'


def run_shell(tmp_path, mode, release_mode="--check", gate=GATE_PASS):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("git", "ssh", "scp", "sleep", "cargo"):
        path = bin_dir / name
        path.write_text(SHELL_STUB, encoding="utf-8")
        path.chmod(0o755)
    tree = tmp_path / "tree"
    built = tree / "quant-rs" / "target" / "release"
    built.mkdir(parents=True)
    (tree / "quant" / "universe").mkdir(parents=True)
    (tree / "quant" / "scripts").mkdir(parents=True)
    (tree / "quant" / "scripts" / "code_check.py").write_text(gate, encoding="utf-8")
    (built / "xnlh-real").write_bytes(b"fixture-binary")
    (built / "xnlh-real").chmod(0o755)
    target = tmp_path / "target" / "release"
    target.mkdir(parents=True)
    for name in ("xnlh-real", "xnlh-ops", "backtest-cli"):
        (target / name).write_bytes(b"fixture-binary")
    source = tmp_path / "input-src"
    (source / "live").mkdir(parents=True)
    (source / "pinned-baseline").mkdir()
    (source / "live" / "universe.db").write_bytes(b"x")
    (source / "pinned-baseline" / "x").write_bytes(b"x")
    env = dict(os.environ, PATH=f"{bin_dir}:/usr/bin:/bin", XNLH_REPO=str(tree), XNLH_GATE_WT=str(tree),
               XNLH_SSH_HOST="fixture.invalid", XNLH_SSH_KEY=str(tmp_path / "never-read"), FIXTURE=str(tmp_path),
               FIXTURE_MODE=mode, CARGO_TARGET_DIR=str(tmp_path / "target"), XNLH_GATE_INPUT=str(tmp_path / "input"),
               XNLH_GATE_INPUT_SRC=str(source), XNLH_PYTHON=sys.executable, XNLH_RELEASE_POLLS="2")
    args = ["bash", str(SHELL_SCRIPT), "e764f44"] + ([release_mode] if release_mode else [])
    result = subprocess.run(args, env=env, capture_output=True, text=True, timeout=60, check=False)
    trace = (tmp_path / "trace").read_text() if (tmp_path / "trace").exists() else ""
    git_trace = (tmp_path / "git-trace").read_text() if (tmp_path / "git-trace").exists() else ""
    return result, trace, git_trace


def test_shell_check_leaves_nothing_and_never_touches_the_bin_directory(tmp_path):
    result, trace, _ = run_shell(tmp_path, "ok")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "/opt/xnlh/bin/.xnlh-real" not in trace and "sudo" not in trace
    assert not (tmp_path / "remote-work").exists() and not (tmp_path / "remote-stage").exists()


def test_shell_check_cleanup_failure_is_not_success(tmp_path):
    result, _, _ = run_shell(tmp_path, "cleanup_denied")
    assert result.returncode != 0
    assert "leftovers" in result.stderr


def test_shell_check_cleans_up_after_a_lost_connection(tmp_path):
    result, _, _ = run_shell(tmp_path, "stage_disconnect")
    assert result.returncode != 0
    assert not (tmp_path / "remote-work").exists() and not (tmp_path / "remote-stage").exists()


def test_shell_gate_exit_code_blocks_the_merge_even_with_a_pass_line(tmp_path):
    result, _, git_trace = run_shell(tmp_path, "released", "--no-deploy", gate=GATE_LIES)
    assert result.returncode != 0
    assert "nothing merged" in result.stderr
    assert " push " not in git_trace and "push" not in git_trace


def test_shell_passing_gate_merges(tmp_path):
    result, _, git_trace = run_shell(tmp_path, "released", "--no-deploy")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "push" in git_trace


def test_shell_worker_without_done_keeps_everything_for_a_human(tmp_path):
    result, trace, _ = run_shell(tmp_path, "no_done", None)
    assert result.returncode == 3, result.stdout + result.stderr
    assert "RELEASE_UNKNOWN" in result.stdout
    assert "sudo rm -f" not in trace


def test_shell_rolled_back_release_keeps_the_evidence(tmp_path):
    result, trace, _ = run_shell(tmp_path, "rolled_back", None)
    assert result.returncode == 20, result.stdout + result.stderr
    assert "RELEASE_NOT_COMPLETED rc=20" in result.stdout
    assert "sudo rm -f" not in trace


def test_shell_released_cleans_up(tmp_path):
    result, trace, _ = run_shell(tmp_path, "released", None)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "RELEASE_OK" in result.stdout
    assert "sudo rm -f" in trace
