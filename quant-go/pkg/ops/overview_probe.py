"""Bounded, read-only observations. Embedded in Go; never installed on the host."""
import datetime
import json
import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import sys
import time

root = Path(sys.argv[1]).resolve()

def command(args):
    process = None
    try:
        process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        deadline = time.monotonic()+1
        output = bytearray()
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while True:
                remaining = deadline-time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    return None
                block = os.read(process.stdout.fileno(), min(8192, 65537-len(output)))
                if not block:
                    code = process.wait(timeout=max(.001, deadline-time.monotonic()))
                    return output.decode('utf-8') if code == 0 else None
                output.extend(block)
                if len(output) > 65536:
                    return None
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
        return None
    finally:
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            if process.stdout is not None:
                process.stdout.close()


def service(name):
    raw = command(['systemctl', 'show', name+'.service', '--property=LoadState,ActiveState,SubState,MainPID', '--no-pager'])
    if raw is None:
        return {}
    fields = dict(line.split('=', 1) for line in raw.splitlines() if '=' in line)
    pid = fields.get('MainPID', '')
    return dict(load=fields.get('LoadState', ''), active=fields.get('ActiveState', ''), sub=fields.get('SubState', ''), pid=int(pid) if pid.isdigit() else 0)

def log_tail(name):
    path = root/'logs'/name
    try:
        if path.parent.is_symlink() or path.is_symlink():
            return dict(status='unavailable')
        info = path.stat()
        if not stat.S_ISREG(info.st_mode):
            return dict(status='unavailable')
        with path.open('rb') as stream:
            start = max(0, os.fstat(stream.fileno()).st_size-32768)
            stream.seek(start)
            if start:
                stream.readline()
            tail = stream.read(32768).decode('utf-8', errors='replace')
        return dict(status='ok' if tail.strip() else 'empty', mtime=int(info.st_mtime), tail=tail)
    except (OSError, ValueError, OverflowError):
        return dict(status='unavailable')

def samples(name):
    directory = root/name
    newest = None
    files = 0
    folders = 0
    deadline = time.monotonic()+.5
    try:
        if directory.is_symlink():
            return dict(status='unavailable')
        with os.scandir(directory) as children:
            for child in children:
                if time.monotonic() > deadline or child.is_symlink():
                    return dict(status='unavailable')
                if not child.is_dir(follow_symlinks=False):
                    continue
                folders += 1
                if folders > 256:
                    return dict(status='unavailable')
                with os.scandir(child.path) as parts:
                    for part in parts:
                        if time.monotonic() > deadline:
                            return dict(status='unavailable')
                        if not part.name.endswith('.jsonl.gz'):
                            continue
                        files += 1
                        if files > 20000 or part.is_symlink() or not part.is_file(follow_symlinks=False):
                            return dict(status='unavailable')
                        info = part.stat(follow_symlinks=False)
                        if newest is None or info.st_mtime > newest.st_mtime:
                            newest = info
        if newest is None:
            return dict(status='missing')
        return dict(status='ok', files=files, mtime=int(newest.st_mtime), bytes=newest.st_size)
    except (OSError, ValueError, OverflowError):
        return dict(status='unavailable')

def jobs():
    raw = command(['crontab', '-l'])
    entries = dict(heartbeat=[], selection=[])
    timezone = 'UNKNOWN'
    localtime = os.path.realpath('/etc/localtime')
    if localtime.endswith(('/zoneinfo/Etc/UTC', '/zoneinfo/UTC')):
        timezone = 'UTC'
    if raw is None:
        return dict(status='unavailable', timezone=timezone, entries=entries)
    seen_timezones = set()
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('CRON_TZ='):
            timezone = line.partition('=')[2].strip().strip('"').strip("'")
            if timezone in ('Etc/UTC', 'Etc/GMT', 'GMT'):
                timezone = 'UTC'
            continue
        fields = line.split(None, 5)
        if len(fields) != 6 or any(re.fullmatch(r'[0-9*/,\-]+', x) is None for x in fields[:5]):
            continue
        schedule, body = ' '.join(fields[:5]), fields[5]
        key = 'heartbeat' if re.search(r'(^|\s)(?:\S*/)?xnlh-ops\s+heartbeat(\s|$)', body) else 'selection' if re.search(r'-m\s+quant\.universe\.run_daily(\s|$)', body) else None
        if key:
            entries[key].append(schedule)
            seen_timezones.add(timezone)
    return dict(status='ok', timezone=next(iter(seen_timezones)) if len(seen_timezones)==1 else 'UNKNOWN', entries=entries)

snapshot = dict(schema_version=1, data_root=str(root), services={name:service(name) for name in ('xnlh-real', 'xnlh-dashboard', 'xnlh-market-collector')}, logs={key:log_tail(name) for key,name in (('heartbeat','heartbeat.log'),('selection','universe.log'))}, samples={key:samples(name) for key,name in (('l2','market_data'),('trades','trades'))}, jobs=jobs())
snapshot['observed_at_utc'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
print(json.dumps(snapshot, ensure_ascii=False))
