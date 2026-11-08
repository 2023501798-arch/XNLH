#!/usr/bin/env python3
"""Copy the newest server backups to this machine and prove each one opens and holds real data.

    python3 quant/scripts/pull_backups.py            pull, verify, keep the last 30 days
    python3 quant/scripts/pull_backups.py --status   report what is held locally, no network

Run from WSL. On the server it only reads backups, marks a good pull and sends failure alerts.
Exit code 1 means a problem was printed.
"""
import argparse
import gzip
import hashlib
import html
import json
import math
import os
import re
import shutil
import sqlite3
import sys
import tarfile
import tempfile
import zlib
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_link import LinkDown, Server  # noqa: E402

REMOTE_DIR = '/opt/xnlh/data/backup'
DEFAULT_DEST = '/mnt/d/XNLH-backup'
MAX_BACKUP_AGE = timedelta(hours=36)
OPS = '/opt/xnlh/bin/xnlh-ops'
# xnlh-ops preflight reads the age of this file.
PULL_MARKER = '/opt/xnlh/data/last_local_pull'
MAX_LEDGER_LAG = timedelta(hours=24)
MAX_CLOCK_SKEW = timedelta(minutes=5)
REQUIRED_KEYS = ('peak_equity', 'kill_switch_stopped', 'consecutive_losses', 'capital')
STALE_LOCAL = timedelta(days=3)
CANDLES_REMOTE = '/opt/xnlh/data/candles_1m'
CANDLE_HEADER = 't,o,h,l,c,v,n'
CANDLE_NAME = re.compile(r'[A-Za-z0-9_-]+/\d{8}\.csv\.gz')
# The newest day file is two days old just before the 08:00 UTC run. Older means a run was missed,
# and the exchange only keeps 3.5 days, so this cannot wait for a person to notice.
CANDLES_MAX_AGE_DAYS = 2
ONCHAIN_REMOTE = '/opt/xnlh/data/onchain'
ONCHAIN_NAME = re.compile(r'(book|trade|ctx|meta|settle)/[A-Za-z0-9_.-]+/(\d{8}_\d{2})\.jsonl\.gz')
# The recorder keeps 3 days on the server. An hour is copied once it is over; older than this means it stopped.
ONCHAIN_MAX_AGE = timedelta(hours=4)


class BackupProblem(Exception):
    pass


def open_readonly(path):
    return closing(sqlite3.connect(f'file:{path}?mode=ro', uri=True))


def _money(raw):
    try:
        return math.isfinite(float(raw)) and float(raw) >= 0
    except (TypeError, ValueError):
        return False


def _day(raw):
    try:
        return datetime.strptime(raw, '%Y-%m-%d').strftime('%Y-%m-%d') == raw
    except (TypeError, ValueError):
        return False


def _instant(raw):
    try:
        return datetime.fromisoformat(raw).tzinfo is not None
    except (TypeError, ValueError):
        return False


# Keep in step with validate_saved_state in xnlh-real breaker.rs, which refuses to start on any of these.
RISK_RULES = {
    'kill_switch_stopped': lambda raw: raw in ('0', '1'),
    'consecutive_losses': lambda raw: isinstance(raw, str) and raw.isascii() and raw.isdigit() and int(raw) < 2**32,
    'peak_equity': _money,
    'day_start_equity': _money,
    'capital': _money,
    'daily_anchor_day': _day,
    'stopped_at': _instant,
}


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
    invalid = sorted(key for key, valid in RISK_RULES.items() if key in state and not valid(state[key]))
    if invalid:
        raise BackupProblem(f'ledger has risk state the engine would refuse: {invalid}')
    if not pool:
        raise BackupProblem('ledger has an empty trading pool')
    if not last_equity:
        raise BackupProblem('ledger has no equity rows')
    try:
        written = datetime.strptime(last_equity, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
    except ValueError as error:
        raise BackupProblem(f'ledger has an unreadable equity time {last_equity!r}') from error
    if taken_at - written > MAX_LEDGER_LAG:
        raise BackupProblem(f'ledger stopped recording at {last_equity}')
    if written - taken_at > MAX_CLOCK_SKEW:
        raise BackupProblem(f'ledger has equity after the backup was taken: {last_equity}')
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


class BackupServer(Server):
    def newest(self, name):
        """Return (remote path, sha256, mtime) of the newest daily backup."""
        command = (f'f=$(ls -t {REMOTE_DIR}/{name}_daily_*.db.gz | head -1) && '
                   'echo "$f $(sha256sum "$f" | cut -d" " -f1) $(stat -c %Y "$f")"')
        result = self.run(command)
        parts = result.stdout.split()
        if result.returncode != 0 or len(parts) != 3:
            raise BackupProblem(f'no {name} backup on the server')
        return parts[0], parts[1], datetime.fromtimestamp(int(parts[2]), timezone.utc)

    def candle_sizes(self):
        result = self.run(f'cd {CANDLES_REMOTE} && find . -name "*.csv.gz" -printf "%P %s\\n"')
        if result.returncode != 0:
            raise BackupProblem('1m candles: folder not readable on the server')
        pairs = (line.split() for line in result.stdout.splitlines())
        return {pair[0]: int(pair[1]) for pair in pairs if len(pair) == 2 and pair[1].isdigit()}

    def fetch_candles(self, names, local):
        self._fetch_bundle(CANDLES_REMOTE, names, local, '1m candles', '/tmp/xnlh-candles-pull.tar')

    def onchain_sizes(self):
        result = self.run(f'cd {ONCHAIN_REMOTE} && find . -name "*.jsonl.gz" -printf "%P %s\\n"')
        if result.returncode != 0:
            raise BackupProblem('onchain: folder not readable on the server')
        pairs = (line.split() for line in result.stdout.splitlines())
        return {pair[0]: int(pair[1]) for pair in pairs if len(pair) == 2 and pair[1].isdigit()}

    def fetch_onchain(self, names, local):
        self._fetch_bundle(ONCHAIN_REMOTE, names, local, 'onchain', '/tmp/xnlh-onchain-pull.tar')

    def _fetch_bundle(self, folder, names, local, label, bundle):
        try:
            result = self.run(f'cd {folder} && tar -cf {bundle} -T -', stdin_text='\n'.join(names) + '\n')
            if result.returncode != 0:
                raise BackupProblem(f'{label}: could not bundle on the server')
            self.fetch(bundle, local)
        finally:
            self.run(f'rm -f {bundle}')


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


def check_candles(data):
    lines = gzip.decompress(data).decode().splitlines()
    if len(lines) < 2 or lines[0] != CANDLE_HEADER:
        raise ValueError('not a candle file')


def pull_candles(server, dest, now):
    """Copy day files not held yet, or whose size differs because the server filled in a short day."""
    sizes = {name: size for name, size in server.candle_sizes().items() if CANDLE_NAME.fullmatch(name)}
    names = list(sizes)
    if not names:
        return ['1m candles: none on the server']
    problems = []
    newest = max(datetime.strptime(name[-15:-7], '%Y%m%d').date() for name in names)
    age = (now.date() - newest).days
    if age > CANDLES_MAX_AGE_DAYS:
        problems.append(f'1m candles: newest day is {newest}, {age} days old')
    missing = sorted(name for name in names
                     if not (dest / name).exists() or (dest / name).stat().st_size != sizes[name])
    if not missing:
        return problems
    dest.mkdir(parents=True, exist_ok=True)
    bundle = dest / 'incoming.tar'
    try:
        server.fetch_candles(missing, bundle)
        with tarfile.open(bundle) as tar:
            for name in missing:
                data = tar.extractfile(name).read()
                check_candles(data)
                final = dest / name
                final.parent.mkdir(parents=True, exist_ok=True)
                partial = final.with_name(final.name + '.part')
                partial.write_bytes(data)
                partial.replace(final)
        print(f'OK 1m candles: {len(missing)} new day files')
    except (tarfile.TarError, KeyError, AttributeError, OSError, ValueError, EOFError, zlib.error) as error:
        problems.append(f'1m candles: {type(error).__name__}: {error}'[:200])
    finally:
        bundle.unlink(missing_ok=True)
    return problems


def check_onchain(data):
    json.loads(gzip.decompress(data).decode().split('\n', 1)[0])


def pull_onchain(server, dest, now):
    """Copy recorder hours that are over and not held yet, or that grew after a late write."""
    done = (now - timedelta(hours=1)).strftime('%Y%m%d_%H')
    sizes = {}
    for name, size in server.onchain_sizes().items():
        match = ONCHAIN_NAME.fullmatch(name)
        if match and match.group(2) < done:
            sizes[name] = size
    if not sizes:
        return ['onchain: no finished hour on the server']
    problems = []
    newest = max(datetime.strptime(ONCHAIN_NAME.fullmatch(n).group(2), '%Y%m%d_%H').replace(tzinfo=timezone.utc)
                 for n in sizes)
    if now - newest > ONCHAIN_MAX_AGE:
        problems.append(f'onchain: newest hour is {newest:%Y-%m-%d %H}:00 UTC, the recorder may have stopped')
    missing = sorted(n for n in sizes if not (dest / n).exists() or (dest / n).stat().st_size != sizes[n])
    if not missing:
        return problems
    dest.mkdir(parents=True, exist_ok=True)
    bundle = dest / 'incoming.tar'
    try:
        server.fetch_onchain(missing, bundle)
        bad = 0
        with tarfile.open(bundle) as tar:
            for name in missing:
                data = tar.extractfile(name).read()
                try:
                    check_onchain(data)
                except (OSError, ValueError, EOFError, zlib.error):
                    bad += 1
                    continue
                final = dest / name
                final.parent.mkdir(parents=True, exist_ok=True)
                partial = final.with_name(final.name + '.part')
                partial.write_bytes(data)
                partial.replace(final)
        if bad:
            problems.append(f'onchain: {bad} damaged hour files not kept')
        print(f'OK onchain: {len(missing) - bad} new hour files')
    except (tarfile.TarError, KeyError, AttributeError, OSError) as error:
        problems.append(f'onchain: {type(error).__name__}: {error}'[:200])
    finally:
        bundle.unlink(missing_ok=True)
    return problems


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
        except (BackupProblem, LinkDown) as error:
            problems.append(str(error))
            print(f'PROBLEM {error}')
    (dest / 'latest.json').write_text(json.dumps(latest, indent=1), encoding='utf-8')
    if not problems:
        prune(dest, keep)
    try:
        candle_problems = pull_candles(server, dest / 'candles_1m', now)
    except (BackupProblem, LinkDown) as error:
        candle_problems = [str(error)]
    try:
        onchain_problems = pull_onchain(server, dest / 'onchain', now)
    except (BackupProblem, LinkDown) as error:
        onchain_problems = [str(error)]
    for problem in candle_problems + onchain_problems:
        print(f'PROBLEM {problem}')
    return problems + candle_problems + onchain_problems


def report(server, problems):
    """Leave a mark the server can age-check, or alert. This machine being off is caught by xnlh-ops preflight."""
    try:
        if problems:
            text = '💾 <b>本机备份失败</b>\n' + html.escape('\n'.join(problems))
            result = server.run(f'{OPS} notify', stdin_text=text)
        else:
            result = server.run(f'touch {PULL_MARKER}')
    except LinkDown as error:
        print(f'PROBLEM could not tell the server: {error}')
        return False
    if result.returncode != 0:
        print(f'PROBLEM could not tell the server: {result.stdout.strip()[-200:]}')
    return result.returncode == 0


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
        server = BackupServer()
    except LinkDown as error:
        print(f'PROBLEM {error}')
        return 1
    problems = pull(server, dest, now, args.keep)
    reported = report(server, problems)
    return 1 if problems or not reported else 0


if __name__ == '__main__':
    sys.exit(main())
