#!/usr/bin/env python3
"""Replace the production xnlh-real binary with baseline checks and automatic rollback.

Runs on the server through release_real.sh, detached from SSH, using only the standard library.
Exit codes: 0 released, 9 skipped (nothing changed), 10 aborted (old binary restarted),
20 rolled back to the old binary, 21 rollback failed and needs a human.
"""
import argparse
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

GUARDED = ("peak_equity", "kill_switch_stopped")
FATAL_LOG = re.compile(r"panicked|\[Lock\] Fatal|风控状态待恢复|在途订单记录损坏")
HEARTBEAT = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) \[Heartbeat\].*Positions: (\d+)")


def log(message):
    print(f"{datetime.now(timezone.utc):%H:%M:%S} {message}", flush=True)


def run(*command):
    return subprocess.run(command, capture_output=True, text=True, check=False)


def sudo(*command):
    return run("sudo", *command)


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def service_show(service, prop):
    return run("systemctl", "show", "-p", prop, "--value", service).stdout.strip()


def service_active(service):
    return run("systemctl", "is-active", service).stdout.strip() == "active"


def running_sha(service):
    pid = service_show(service, "MainPID")
    if not pid or pid == "0":
        return ""
    output = sudo("sha256sum", f"/proc/{pid}/exe").stdout.split()
    return output[0] if output else ""


def last_heartbeat(log_path, now):
    """Return (positions, age_seconds) from the newest engine heartbeat, or None."""
    lines = Path(log_path).read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
    for line in reversed(lines):
        match = HEARTBEAT.match(line)
        if match:
            stamp = datetime.strptime(match[1], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            return int(match[2]), (now - stamp).total_seconds()
    return None


def read_state(db_path, copy_path):
    """Snapshot the ledger through SQLite's backup API; the live database stays untouched."""
    with closing(sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=10)) as source:
        with closing(sqlite3.connect(copy_path)) as copy:
            source.backup(copy)
    with closing(sqlite3.connect(f"file:{copy_path}?mode=ro", uri=True)) as copy:
        rows = dict(copy.execute("SELECT key, value FROM shadow_state"))
        trades = copy.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
        quick = copy.execute("PRAGMA quick_check").fetchone()[0]
    return {"guarded": {k: rows.get(k) for k in GUARDED}, "losses": rows.get("consecutive_losses"),
            "capital": rows.get("capital"), "trades": trades, "quick_check": quick,
            "open_tracking": sorted(k for k in rows if k.startswith("entry_time_"))}


def log_since(log_path, stamp):
    text = Path(log_path).read_text(encoding="utf-8", errors="replace").splitlines()[-4000:]
    return [line for line in text if line[:19] >= stamp]


def health_failure(args, baseline, started):
    """Return why the new process is unhealthy, or None. Pure reads only."""
    if not service_active(args.service):
        return "service is not active"
    if service_show(args.service, "NRestarts") not in ("0", ""):
        return "service restarted after the swap"
    if running_sha(args.service) != args.new:
        return "running binary is not the new sha"
    fatal = [line for line in log_since(args.log, started) if FATAL_LOG.search(line)]
    if fatal:
        return f"fatal log line: {fatal[-1][:160]}"
    state = read_state(args.db, f"{args.work}/health.db")
    if state["guarded"] != baseline["guarded"]:
        return f"guarded state changed: {state['guarded']}"
    if state["trades"] < baseline["trades"]:
        return "trades shrank"
    return None


def rollback(args, backup):
    log("rolling back to the old binary")
    sudo("systemctl", "stop", args.service)
    stage = f"{args.bin}.rollback-stage"
    steps = [sudo("install", "-m", "755", backup, stage), sudo("mv", "-T", stage, args.bin),
             sudo("systemctl", "start", args.service)]
    time.sleep(args.poll)
    healthy = (all(s.returncode == 0 for s in steps) and service_active(args.service)
               and file_sha(args.bin) == args.old_sha)
    return 20 if healthy else 21


def release(args):
    now = datetime.now(timezone.utc)
    minute = now.minute if args.minute is None else args.minute
    if not args.force_window and not 5 <= minute <= 50:
        log(f"SKIP outside the deployment window, minute={minute}")
        return 9
    heartbeat = last_heartbeat(args.log, now)
    if heartbeat is None or heartbeat[1] > 120:
        log(f"SKIP no fresh engine heartbeat: {heartbeat}")
        return 9
    if heartbeat[0] != 0:
        log(f"SKIP positions open: {heartbeat[0]}")
        return 9
    if file_sha(args.stage) != args.new:
        log("SKIP stage sha mismatch")
        return 9
    args.old_sha = running_sha(args.service)
    if args.old_sha == args.new:
        log("SKIP already running this binary")
        return 9
    if file_sha(args.bin) != args.old_sha:
        log("SKIP disk binary differs from the running binary")
        return 9
    before = read_state(args.db, f"{args.work}/before.db")
    log(f"baseline {json.dumps(before, ensure_ascii=False)}")
    if before["quick_check"] != "ok" or before["guarded"]["kill_switch_stopped"] not in ("0", None):
        log("SKIP ledger unhealthy or kill switch active; a human decides")
        return 9
    if before["open_tracking"] and args.require_no_tracking:
        log(f"SKIP open tracking present: {before['open_tracking']}")
        return 9
    if args.check:
        log(f"CHECK OK old={args.old_sha} new={args.new}")
        return 0

    backup = f"{args.backup_dir}/xnlh-real"
    sudo("install", "-d", args.backup_dir)
    copied = sudo("install", "-m", "755", args.bin, backup)
    if copied.returncode != 0 or file_sha(backup) != args.old_sha:
        log("SKIP could not back up the old binary")
        return 9

    sudo("systemctl", "stop", args.service)
    if service_active(args.service):
        log("ABORT service did not stop")
        return 10
    stopped = read_state(args.db, f"{args.work}/stop.db")
    log(f"stopped {json.dumps(stopped, ensure_ascii=False)}")
    if stopped["guarded"] != before["guarded"] or stopped["open_tracking"] != before["open_tracking"]:
        log("ABORT state changed while stopping; restarting the old binary")
        sudo("systemctl", "start", args.service)
        return 10
    if sudo("mv", "-T", args.stage, args.bin).returncode != 0 or file_sha(args.bin) != args.new:
        log("ABORT swap failed; restarting")
        sudo("systemctl", "start", args.service)
        return 10
    started = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    sudo("systemctl", "start", args.service)
    log(f"started new binary at {started}")

    deadline = time.monotonic() + args.settle
    while True:
        time.sleep(args.poll)
        failure = health_failure(args, stopped, started)
        if failure:
            log(f"UNHEALTHY {failure}")
            return rollback(args, backup)
        if time.monotonic() >= deadline:
            break
    after = read_state(args.db, f"{args.work}/after.db")
    log(f"RELEASED pid={service_show(args.service, 'MainPID')} sha={args.new} backup={backup}")
    log(f"after {json.dumps(after, ensure_ascii=False)}")
    return 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--new", required=True, help="sha256 of the staged binary")
    parser.add_argument("--stage", required=True)
    parser.add_argument("--backup-dir", required=True)
    parser.add_argument("--work", required=True, help="temporary directory for ledger copies")
    parser.add_argument("--bin", default="/opt/xnlh/bin/xnlh-real")
    parser.add_argument("--db", default="/opt/xnlh/data/trading_log.db")
    parser.add_argument("--log", default="/opt/xnlh/data/logs/trading.log")
    parser.add_argument("--service", default="xnlh-real")
    parser.add_argument("--settle", type=float, default=90.0)
    parser.add_argument("--poll", type=float, default=5.0)
    parser.add_argument("--minute", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--force-window", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--require-no-tracking", action="store_true")
    parser.add_argument("--check", action="store_true", help="run every read-only check, change nothing")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    code = release(args)
    print(f"DONE rc={code}", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
