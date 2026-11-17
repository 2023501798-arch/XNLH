#!/usr/bin/env python3
"""Copy the server's 1m candles and on-chain recorder hours to this machine, check each file opens, and say so.

    python quant/scripts/pull_backups.py            pull and check
    python quant/scripts/pull_backups.py --status   report what is held locally, no network

Run natively on Windows (or POSIX) by the daily scheduled task. On the server it only reads, marks a good pull and sends failure alerts.
Exit code 1 means a problem was printed. The old trading ledger and selection database stopped changing on
2026-11-08; their last copies are under D:\\XNLH-backup\\2026-11-08.
"""
import argparse
import gzip
import html
import json
import os
import re
import subprocess
import sys
import tarfile
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_link import LinkDown, Server  # noqa: E402

DEFAULT_DEST = r'D:\XNLH-backup' if os.name == 'nt' else '/mnt/d/XNLH-backup'
OPS = '/opt/xnlh/bin/xnlh-ops'
# The server watch reads the age of this file.
PULL_MARKER = '/opt/xnlh/data/last_local_pull'
CANDLES_REMOTE = '/opt/xnlh/data/candles_1m'
CANDLE_HEADER = 't,o,h,l,c,v,n'
CANDLE_NAME = re.compile(r'[A-Za-z0-9_-]+/\d{8}\.csv\.gz')
# The newest day file is two days old just before the 08:00 UTC run. Older means a run was missed,
# and the exchange only keeps 3.5 days, so this cannot wait for a person to notice.
CANDLES_MAX_AGE_DAYS = 2
ONCHAIN_REMOTE = '/opt/xnlh/data/onchain'
ONCHAIN_NAME = re.compile(r'(book|trade|ctx|meta|settle)/[A-Za-z0-9_.-]+/(\d{8}_\d{2})\.jsonl\.gz')
# The recorder keeps 14 days on the server. An hour is copied once it is over; older than this means it stopped.
ONCHAIN_MAX_AGE = timedelta(hours=4)
ONCHAIN_BATCH_BYTES = 60 * 1024 * 1024
STALE_LOCAL = timedelta(days=3)


class BackupProblem(Exception):
    pass


class BackupServer(Server):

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


def check_candles(data):
    lines = gzip.decompress(data).decode('utf-8').splitlines()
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
    json.loads(gzip.decompress(data).decode('utf-8').split('\n', 1)[0])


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
    # Oldest first, in batches small enough to cross the proxy in time: the server deletes after 14 days,
    # so after an outage the hours closest to deletion go first, and a slow link still saves part of the backlog.
    batches, batch, held = [], [], 0
    for name in sorted(missing, key=lambda n: (ONCHAIN_NAME.fullmatch(n).group(2), n)):
        if batch and held + sizes[name] > ONCHAIN_BATCH_BYTES:
            batches.append(batch)
            batch, held = [], 0
        batch.append(name)
        held += sizes[name]
    batches.append(batch)
    kept = bad = 0
    bundle = dest / 'incoming.tar'
    for batch in batches:
        try:
            server.fetch_onchain(batch, bundle)
            with tarfile.open(bundle) as tar:
                for name in batch:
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
                    kept += 1
        except (tarfile.TarError, KeyError, AttributeError, OSError, subprocess.TimeoutExpired) as error:
            problems.append(f'onchain: {type(error).__name__} after {kept} of {len(missing)} files: {error}'[:200])
            break
        finally:
            bundle.unlink(missing_ok=True)
    if bad:
        problems.append(f'onchain: {bad} damaged hour files not kept')
    print(f'OK onchain: {kept} new hour files in {len(batches)} batches')
    return problems


def pull(server, dest, now):
    problems = []
    for name, job in (('1m candles', lambda: pull_candles(server, dest / 'candles_1m', now)),
                      ('onchain', lambda: pull_onchain(server, dest / 'onchain', now))):
        try:
            problems += job()
        except (BackupProblem, LinkDown) as error:
            problems.append(f'{name}: {error}')
    for problem in problems:
        print(f'PROBLEM {problem}')
    return problems


def report(server, problems):
    """Leave a mark the server can age-check, or alert. This machine being off is caught by the server watch."""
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
    """What is held locally: the newest candle day and the newest recorder hour."""
    problems = []
    days = sorted(f.name[:8] for f in (dest / 'candles_1m').glob('*/*.csv.gz'))
    hours = sorted(f.name[:11] for f in (dest / 'onchain').glob('*/*/*.jsonl.gz'))
    print(f'1m candles: {len(days)} files, newest day {days[-1] if days else "none"}')
    print(f'onchain: {len(hours)} files, newest hour {hours[-1] if hours else "none"}')
    if not days or now.date() - datetime.strptime(days[-1], '%Y%m%d').date() > STALE_LOCAL:
        problems.append('1m candles: nothing recent held locally')
    if not hours or now - datetime.strptime(hours[-1], '%Y%m%d_%H').replace(tzinfo=timezone.utc) > STALE_LOCAL:
        problems.append('onchain: nothing recent held locally')
    for problem in problems:
        print(f'PROBLEM {problem}')
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dest', default=DEFAULT_DEST)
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
    problems = pull(server, dest, now)
    reported = report(server, problems)
    return 1 if problems or not reported else 0


if __name__ == '__main__':
    sys.exit(main())
