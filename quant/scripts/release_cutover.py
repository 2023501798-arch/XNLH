#!/usr/bin/env python3
"""Replace the production xnlh-real binary with baseline checks and automatic rollback.

Runs on the server through release_real.sh, detached from SSH, using only the standard library.
Exit codes: 0 released, 9 skipped (nothing changed), 10 aborted before the new binary ran and the
old one is running, 20 rolled back to the old binary, 21 the old binary could not be confirmed
running and a human is needed. Only the old binary is ever started after a failure.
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
STOPPED = ("inactive", "failed")
WAIT_POLLS = 6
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


def disk_sha(path):
    """The digest during recovery, where a missing or unreadable file is an answer, not a crash."""
    try:
        return file_sha(path)
    except OSError:
        return None


def service_show(service, prop):
    return run("systemctl", "show", "-p", prop, "--value", service).stdout.strip()


def service_state(service):
    """The unit state, or None when systemctl gave no answer. None never counts as stopped."""
    return run("systemctl", "is-active", service).stdout.strip() or None


def service_active(service):
    return service_state(service) == "active"


def running_sha(service):
    pid = service_show(service, "MainPID")
    if not pid or pid == "0":
        return ""
    output = sudo("sha256sum", f"/proc/{pid}/exe").stdout.split()
    return output[0] if output else ""


def wait_for(condition, args):
    for _ in range(WAIT_POLLS):
        if condition():
            return True
        time.sleep(args.poll)
    return condition()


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


def heartbeat_since(log_path, offset):
    """True once the log holds a heartbeat written after byte `offset`. Clock-free, so a line the old
    process wrote in the same second never counts. A rotated, shorter log is read from the start."""
    with open(log_path, "rb") as stream:
        size = stream.seek(0, 2)
        stream.seek(offset if offset <= size else 0)
        text = stream.read().decode("utf-8", errors="replace")
    return any(HEARTBEAT.match(line) for line in text.splitlines())


def health_failure(args, baseline, started):
    """Return why the new process is unhealthy, or None. Pure reads; a failed read raises."""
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


def old_is_running(args):
    return (service_active(args.service) and disk_sha(args.bin) == args.old_sha
            and running_sha(args.service) == args.old_sha)


def restore_old(args, backup):
    """Get the old binary running, proven by the process image. False means a human is needed."""
    try:
        if old_is_running(args):
            return True
        sudo("systemctl", "stop", args.service)
        if not wait_for(lambda: service_state(args.service) in STOPPED, args):
            log("RESTORE service is not confirmed stopped; leaving the binary alone")
            return False
        if disk_sha(args.bin) != args.old_sha:
            stage = f"{args.bin}.rollback-stage"
            placed = (sudo("install", "-m", "755", backup, stage).returncode == 0
                      and sudo("mv", "-T", stage, args.bin).returncode == 0)
            if not placed or disk_sha(args.bin) != args.old_sha:
                log("RESTORE the old binary could not be put back; not starting anything")
                return False
        sudo("systemctl", "start", args.service)
        if wait_for(lambda: old_is_running(args), args):
            return True
        log("RESTORE the old binary is not confirmed running")
        return False
    except Exception as error:  # Recovery must always end in an exit code.
        log(f"RESTORE failed: {error!r}")
        return False


def abort(args, backup, reason):
    log(f"ABORT {reason}; restoring the old binary")
    return 10 if restore_old(args, backup) else 21


def roll_back(args, backup, reason):
    log(f"UNHEALTHY {reason}; rolling back")
    return 20 if restore_old(args, backup) else 21


def precheck(args):
    """Every read-only check. Returns the baseline state, or None when a human or later try decides."""
    now = datetime.now(timezone.utc)
    minute = now.minute if args.minute is None else args.minute
    if not args.force_window and not 5 <= minute <= 50:
        log(f"SKIP outside the deployment window, minute={minute}")
        return None
    heartbeat = last_heartbeat(args.log, now)
    if heartbeat is None or not -5 <= heartbeat[1] <= 120:
        log(f"SKIP no fresh engine heartbeat: {heartbeat}")
        return None
    if heartbeat[0] != 0:
        log(f"SKIP positions open: {heartbeat[0]}")
        return None
    if file_sha(args.stage) != args.new:
        log("SKIP stage sha mismatch")
        return None
    args.old_sha = running_sha(args.service)
    if args.old_sha == args.new:
        log("SKIP already running this binary")
        return None
    if file_sha(args.bin) != args.old_sha:
        log("SKIP disk binary differs from the running binary")
        return None
    before = read_state(args.db, f"{args.work}/before.db")
    log(f"baseline {json.dumps(before, ensure_ascii=False)}")
    if before["quick_check"] != "ok" or None in before["guarded"].values():
        log("SKIP ledger unhealthy or a guarded key is missing; a human decides")
        return None
    if before["guarded"]["kill_switch_stopped"] != "0":
        log("SKIP kill switch active; a human decides")
        return None
    if before["open_tracking"] and args.require_no_tracking:
        log(f"SKIP open tracking present: {before['open_tracking']}")
        return None
    return before


def back_up_old(args):
    backup = f"{args.backup_dir}/xnlh-real"
    sudo("install", "-d", args.backup_dir)
    copied = sudo("install", "-m", "755", args.bin, backup)
    if copied.returncode != 0 or file_sha(backup) != args.old_sha:
        log("SKIP could not back up the old binary")
        return None
    return backup


def settle(args, backup, baseline, started, log_offset):
    """Watch the new process until it has proven itself with a heartbeat of its own."""
    deadline = time.monotonic() + args.settle
    last_chance = deadline + args.heartbeat_grace
    beat = False
    read_error = None
    while True:
        time.sleep(args.poll)
        try:
            failure = health_failure(args, baseline, started)
            beat = beat or heartbeat_since(args.log, log_offset)
            read_error = None
        except Exception as error:  # One failed read is not a verdict; it must clear before the end.
            failure, read_error = None, error
        if failure:
            return roll_back(args, backup, failure)
        now = time.monotonic()
        if now >= deadline and beat and read_error is None:
            return 0
        if now >= last_chance:
            reason = f"ledger or log unreadable: {read_error!r}" if read_error else "no heartbeat from the new process"
            return roll_back(args, backup, reason)


def cut_over(args, backup, before):
    sudo("systemctl", "stop", args.service)
    if not wait_for(lambda: service_state(args.service) in STOPPED, args):
        return abort(args, backup, "service is not confirmed stopped")
    try:
        stopped = read_state(args.db, f"{args.work}/stop.db")
    except Exception as error:
        return abort(args, backup, f"ledger unreadable after stopping: {error!r}")
    log(f"stopped {json.dumps(stopped, ensure_ascii=False)}")
    if stopped["guarded"] != before["guarded"] or stopped["open_tracking"] != before["open_tracking"]:
        return abort(args, backup, "state changed while stopping")
    if sudo("mv", "-T", args.stage, args.bin).returncode != 0 or disk_sha(args.bin) != args.new:
        return abort(args, backup, "swap failed or the disk binary has the wrong digest")
    started = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    log_offset = Path(args.log).stat().st_size
    sudo("systemctl", "start", args.service)
    log(f"started new binary at {started}")
    code = settle(args, backup, stopped, started, log_offset)
    if code == 0:
        log(f"RELEASED pid={service_show(args.service, 'MainPID')} sha={args.new} backup={backup}")
    return code


def release(args):
    try:
        before = precheck(args)
        if before is None:
            return 9
        if args.check:
            log(f"CHECK OK old={args.old_sha} new={args.new}")
            return 0
        backup = back_up_old(args)
        if backup is None:
            return 9
    except Exception as error:  # Nothing has been touched yet.
        log(f"SKIP a check could not run: {error!r}")
        return 9
    try:
        return cut_over(args, backup, before)
    except Exception as error:
        return roll_back(args, backup, f"unexpected error: {error!r}")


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
    parser.add_argument("--heartbeat-grace", type=float, default=120.0,
                        help="extra seconds to wait for the first heartbeat after --settle")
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
