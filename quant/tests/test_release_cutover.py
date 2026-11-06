"""Exercise the real cutover script against stub service commands and a real SQLite ledger."""
import hashlib
import os
import sqlite3
import stat
import subprocess
import sys
from datetime import datetime, timezone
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
         if [ -n "${STUB_ON_START:-}" ]; then eval "$STUB_ON_START"; fi; exit 0;;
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
            "--log", str(log), "--settle", "0.3", "--poll", "0.1", "--minute", "20"]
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
