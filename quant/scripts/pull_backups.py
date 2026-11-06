#!/usr/bin/env python3
"""Copy the newest server backups to this machine and prove each one opens and holds real data.

    python3 quant/scripts/pull_backups.py            pull, verify, keep the last 30 days
    python3 quant/scripts/pull_backups.py --status   report what is held locally, no network

Run from WSL. It only reads from the server. Exit code 1 means a problem was printed.
"""
import argparse
import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOST = 'admin@8.219.7.110'
KEY = os.path.expanduser('~/.ssh/xnlh-new')
PROXY_PORTS = (10808, 7897)
REMOTE_DIR = '/opt/xnlh/data/backup'
DEFAULT_DEST = '/mnt/d/XNLH-backup'
MAX_BACKUP_AGE = timedelta(hours=36)
MAX_LEDGER_LAG = timedelta(hours=24)
REQUIRED_KEYS = ('peak_equity', 'kill_switch_stopped', 'consecutive_losses', 'capital')
STALE_LOCAL = timedelta(days=3)


class BackupProblem(Exception):
    pass


def open_readonly(path):
    return closing(sqlite3.connect(f'file:{path}?mode=ro', uri=True))


def check_ledger(path, taken_at):
    """Facts from a restored trading_log.db. Raises BackupProblem when it cannot run the engine."""
    with open_readonly(path) as db:
        if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise BackupProblem('ledger failed quick_check')
        try:
            state = dict(db.execute('SELECT key, value FROM shadow_state'))
            trades = db.execute('SELECT COUNT(*) FROM trades').fetchone()[0]
            last_equity = db.execute('SELECT MAX(ts) FROM equity').fetchone()[0]
            pool = db.execute('SELECT COUNT(*) FROM pool_symbols').fetchone()[0]
        except sqlite3.Error as error:
            raise BackupProblem(f'ledger is missing a table: {error}') from error
    missing = [key for key in REQUIRED_KEYS if key not in state]
    if missing:
        raise BackupProblem(f'ledger is missing risk state: {missing}')
    if not pool:
        raise BackupProblem('ledger has an empty trading pool')
    if not last_equity:
        raise BackupProblem('ledger has no equity rows')
    written = datetime.strptime(last_equity, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
    if taken_at - written > MAX_LEDGER_LAG:
        raise BackupProblem(f'ledger stopped recording at {last_equity}')
    return {'trades': trades, 'last_equity': last_equity, 'pool': pool,
            'peak_equity': state['peak_equity'], 'kill_switch_stopped': state['kill_switch_stopped']}


def check_universe(path, _taken_at):
    with open_readonly(path) as db:
        if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise BackupProblem('universe failed quick_check')
        try:
            symbols = db.execute('SELECT COUNT(*) FROM symbols').fetchone()[0]
            production = db.execute("SELECT COUNT(*) FROM symbols WHERE state='PRODUCTION'").fetchone()[0]
            stamp = db.execute("SELECT v FROM kv WHERE k='last_rotation_date'").fetchone()
        except sqlite3.Error as error:
            raise BackupProblem(f'universe is missing a table: {error}') from error
    if not symbols or not production:
        raise BackupProblem(f'universe holds {symbols} symbols and {production} in production')
    return {'symbols': symbols, 'production': production, 'last_rotation_date': stamp[0] if stamp else None}


SOURCES = {'trading_log': check_ledger, 'universe': check_universe}


def verify(archive, check, taken_at):
    """Decompress to a temporary file and run the check, the same steps a restore would take."""
    with tempfile.TemporaryDirectory() as work:
        plain = Path(work) / 'restored.db'
        try:
            with gzip.open(archive, 'rb') as source, open(plain, 'wb') as target:
                shutil.copyfileobj(source, target)
        except (OSError, EOFError) as error:
            raise BackupProblem(f'cannot decompress: {error}') from error
        try:
            return check(plain, taken_at)
        except sqlite3.DatabaseError as error:
            raise BackupProblem(f'not a usable database: {error}') from error


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Server:
    def __init__(self):
        self.proxy = next((p for p in self._candidates() if self._answers(p)), None)
        if self.proxy is None:
            raise BackupProblem('server unreachable through both proxy ports')

    @staticmethod
    def _candidates():
        return [f'nc -X 5 -x 127.0.0.1:{port} %h %p' for port in PROXY_PORTS]

    def _ssh(self, proxy, command, timeout):
        return subprocess.run(
            ['ssh', '-o', f'ProxyCommand={proxy}', '-i', KEY, '-o', 'BatchMode=yes',
             '-o', 'ConnectTimeout=15', '-p', '2222', HOST, command],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, check=False)

    def _answers(self, proxy):
        try:
            return self._ssh(proxy, 'echo pong', 30).stdout.strip() == 'pong'
        except subprocess.TimeoutExpired:
            return False

    def newest(self, name):
        """Return (remote path, sha256, mtime) of the newest daily backup."""
        command = (f'f=$(ls -t {REMOTE_DIR}/{name}_daily_*.db.gz | head -1) && '
                   'echo "$f $(sha256sum "$f" | cut -d" " -f1) $(stat -c %Y "$f")"')
        result = self._ssh(self.proxy, command, 90)
        parts = result.stdout.split()
        if result.returncode != 0 or len(parts) != 3:
            raise BackupProblem(f'no {name} backup on the server')
        return parts[0], parts[1], datetime.fromtimestamp(int(parts[2]), timezone.utc)

    def fetch(self, remote, local):
        result = subprocess.run(
            ['scp', '-O', '-C', '-o', f'ProxyCommand={self.proxy}', '-i', KEY, '-o', 'BatchMode=yes',
             '-o', 'ConnectTimeout=15', '-P', '2222', f'{HOST}:{remote}', str(local)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=600, check=False)
        if result.returncode != 0:
            raise BackupProblem(f'copy failed: {result.stderr.strip()[:200]}')


def pull_one(server, name, dest, now, previous):
    remote, sha, taken_at = server.newest(name)
    if now - taken_at > MAX_BACKUP_AGE:
        raise BackupProblem(f'{name}: newest server backup is from {taken_at:%Y-%m-%d %H:%M} UTC')
    folder = dest / f'{taken_at:%Y-%m-%d}'
    folder.mkdir(parents=True, exist_ok=True)
    final = folder / f'{name}.db.gz'
    partial = folder / f'{name}.db.gz.part'
    server.fetch(remote, partial)
    if file_sha(partial) != sha:
        partial.unlink()
        raise BackupProblem(f'{name}: copy does not match the server digest')
    facts = verify(partial, SOURCES[name], taken_at)
    held = previous.get(name, {}).get('trades')
    if held is not None and facts.get('trades', held) < held:
        partial.unlink()
        raise BackupProblem(f'{name}: {facts["trades"]} trades, down from {held}; earlier copies kept')
    partial.replace(final)
    return dict(facts, sha256=sha, taken_at=taken_at.isoformat(), path=str(final))


def prune(dest, keep):
    """Remove the oldest dated folders. Only names this script creates are ever touched."""
    dated = []
    for child in dest.iterdir():
        try:
            datetime.strptime(child.name, '%Y-%m-%d')
        except ValueError:
            continue
        if child.is_dir():
            dated.append(child)
    for old in sorted(dated, key=lambda p: p.name)[:-keep]:
        shutil.rmtree(old)


def load_latest(dest):
    try:
        return json.loads((dest / 'latest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def pull(server, dest, now, keep):
    dest.mkdir(parents=True, exist_ok=True)
    latest = load_latest(dest)
    problems = []
    for name in SOURCES:
        try:
            latest[name] = pull_one(server, name, dest, now, latest)
            print(f'OK {name}: {latest[name]}')
        except BackupProblem as error:
            problems.append(str(error))
            print(f'PROBLEM {error}')
    (dest / 'latest.json').write_text(json.dumps(latest, indent=1), encoding='utf-8')
    if not problems:
        prune(dest, keep)
    return problems


def status(dest, now):
    latest = load_latest(dest)
    problems = []
    for name in SOURCES:
        entry = latest.get(name)
        if not entry:
            problems.append(f'{name}: nothing held locally')
            continue
        age = now - datetime.fromisoformat(entry['taken_at'])
        print(f'{name}: taken {entry["taken_at"]}, {age.days}d old, {entry["path"]}')
        if age > STALE_LOCAL:
            problems.append(f'{name}: local copy is {age.days} days old')
        if not Path(entry['path']).exists():
            problems.append(f'{name}: {entry["path"]} is gone')
    for problem in problems:
        print(f'PROBLEM {problem}')
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dest', default=DEFAULT_DEST)
    parser.add_argument('--keep', type=int, default=30, help='dated folders to keep')
    parser.add_argument('--status', action='store_true')
    args = parser.parse_args(argv)
    dest = Path(args.dest)
    now = datetime.now(timezone.utc)
    if args.status:
        return 1 if status(dest, now) else 0
    try:
        server = Server()
    except BackupProblem as error:
        print(f'PROBLEM {error}')
        return 1
    return 1 if pull(server, dest, now, args.keep) else 0


if __name__ == '__main__':
    sys.exit(main())
