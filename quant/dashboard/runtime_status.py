"""Read-only observations for the dashboard host, never an engine/control client."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import math
import os
import re
import socket
import sqlite3
import subprocess
import time

UNITS = ('xnlh-real', 'xnlh-dashboard', 'xnlh-market-collector')
STAMP = '%Y-%m-%d %H:%M:%S'

def utc_stamp(value):
    return value.astimezone(timezone.utc).strftime(STAMP)

def parse_stamp(value):
    if not isinstance(value, str) or re.fullmatch(r'\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?', value) is None:
        raise ValueError('时间缺失或格式无效')
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)

def unique_json(raw):
    if not isinstance(raw, str) or len(raw.encode('utf-8')) > 65536:
        raise ValueError('状态大小无效')
    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise ValueError('状态字段重复')
            result[key] = value
        return result
    def invalid(_):
        raise ValueError('非有限 JSON')
    result = json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)
    if not isinstance(result, dict):
        raise ValueError('状态结构无效')
    return result

def read_rows(path, query, args=()):
    # No get_conn/init_db helpers: those can create schemas or enable WAL.
    uri = Path(path).resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True, timeout=.15)) as conn:
        deadline = time.monotonic() + .35
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(query, args).fetchmany(513)
        if len(rows) > 512:
            raise ValueError('超出本页读取上限')
        return [dict(row) for row in rows]

def item(key, title, status, detail, source, at=None):
    return dict(id=key, title=title, status=status, detail=detail,
                source=source, at=utc_stamp(at) if at else None)

def collect_services():
    result = {name: dict(name=name, status='unknown', memory_mb=None) for name in UNITS}
    try:
        probe = subprocess.run(
            ['systemctl', 'show', *(name+'.service' for name in UNITS),
             '--property=Id,LoadState,ActiveState,SubState,MemoryCurrent', '--no-pager'],
            capture_output=True, text=True, timeout=1.5)
        if probe.returncode != 0 or len(probe.stdout) > 16384:
            return list(result.values())
        for block in re.split(r'\n\s*\n', probe.stdout.strip()):
            fields = dict(line.split('=', 1) for line in block.splitlines() if '=' in line)
            name = fields.get('Id', '').removesuffix('.service')
            if name not in result:
                continue
            state = fields.get('ActiveState')
            if fields.get('LoadState') == 'not-found':
                state = 'not-found'
            if state not in ('active', 'inactive', 'failed', 'activating', 'deactivating', 'not-found'):
                state = 'unknown'
            memory = fields.get('MemoryCurrent', '')
            result[name].update(status=state, memory_mb=round(int(memory)/1024**2, 1) if memory.isdigit() else None)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return list(result.values())

def engine_heartbeat(trading, now):
    rows = read_rows(trading, 'SELECT ts FROM equity ORDER BY ts DESC LIMIT 1')
    if not rows:
        raise ValueError('尚无权益落盘时间')
    at = parse_stamp(rows[0]['ts'])
    age = (now-at).total_seconds()
    status = 'error' if age < 0 else 'ok' if age <= 600 else 'warn'
    detail = '落盘时间来自未来' if age < 0 else '权益记录持续落盘' if age <= 600 else '权益落盘超过 10 分钟'
    return item('engine_heartbeat', '引擎落盘', status, detail, 'trading_log.db / equity.ts', at)

def engine_candles(trading, alpha, now):
    pool = read_rows(trading, 'SELECT symbol FROM pool_symbols ORDER BY symbol')
    symbols = [row['symbol'] for row in pool]
    if not symbols or len(symbols) > 64 or any(not isinstance(s, str) or not s.strip() for s in symbols) or len(set(symbols)) != len(symbols):
        raise ValueError('生效池缺失或无效')
    placeholders = ','.join('?' for _ in symbols)
    latest = read_rows(alpha, f'SELECT symbol, MAX(ts) AS ts FROM ohlcv_1h WHERE symbol IN ({placeholders}) GROUP BY symbol', symbols)
    if len(latest) != len(symbols):
        raise ValueError('部分池内标的没有 K 线')
    if any(parse_stamp(row['ts']) > now for row in latest):
        return item('engine_candles', '引擎 K 线', 'error', '发现未来 K 线时间', 'alpha_os.db / ohlcv_1h')
    end = utc_stamp(now.replace(minute=0, second=0, microsecond=0)-timedelta(hours=1))
    closed = read_rows(alpha, f'SELECT symbol, MAX(ts) AS ts FROM ohlcv_1h WHERE symbol IN ({placeholders}) AND ts<=? GROUP BY symbol', [*symbols, end])
    if len(closed) != len(symbols):
        raise ValueError('部分标的缺少已闭合 K 线')
    oldest = min(parse_stamp(row['ts']) for row in closed)
    status = 'ok' if (now-oldest).total_seconds() <= 150*60 else 'warn'
    detail = f"{len(closed)}/{len(symbols)} 个标的有闭合 K 线"
    if status == 'warn':
        detail += '，部分超过 150 分钟窗口'
    return item('engine_candles', '引擎 K 线', status, detail, 'alpha_os.db / ohlcv_1h（闭合 bar 起点）', oldest)

def sample_files(root, name, title, now):
    directory = Path(root)/name
    if directory.is_symlink():
        raise ValueError('采样目录为软链，未扫描')
    newest = None
    files = directories = 0
    deadline = time.monotonic() + .35
    with os.scandir(directory) as children:
        for child in children:
            if child.is_symlink():
                raise ValueError('采样目录含软链，未扫描')
            if not child.is_dir(follow_symlinks=False):
                continue
            directories += 1
            if directories > 256:
                raise ValueError('采样目录超出扫描上限')
            with os.scandir(child.path) as parts:
                for part in parts:
                    if time.monotonic() > deadline:
                        raise ValueError('目录扫描超时')
                    if not part.name.endswith('.jsonl.gz'):
                        continue
                    files += 1
                    if files > 20000 or part.is_symlink() or not part.is_file(follow_symlinks=False):
                        raise ValueError('采样文件超出扫描范围')
                    stat = part.stat(follow_symlinks=False)
                    if newest is None or stat.st_mtime > newest.st_mtime:
                        newest = stat
    if newest is None:
        raise ValueError('没有采样分片')
    at = datetime.fromtimestamp(newest.st_mtime, timezone.utc)
    age = (now-at).total_seconds()
    if age < 0:
        status, detail = 'error', '文件修改时间来自未来'
    elif newest.st_size == 0:
        status, detail = 'warn', '最新分片为空'
    elif age <= 180:
        status, detail = 'ok', f'发现 {files} 个分片，最近 3 分钟有文件更新'
    elif name == 'trades':
        status, detail = 'idle', '暂无近期逐笔样本'
    else:
        status, detail = 'warn', '盘口文件超过 3 分钟未更新'
    return item('l2_samples' if name == 'market_data' else 'trade_samples', title,
                status, detail, name+' / *.jsonl.gz / 文件修改时间', at)

def gate_state(trading, now):
    rows = read_rows(trading, "SELECT value FROM shadow_state WHERE key='breadth_gate_state'")
    if len(rows) != 1:
        raise ValueError('门禁状态缺失或重复')
    value = unique_json(rows[0]['value'])
    at = parse_stamp(value.get('asof'))
    breadth = value.get('b_now')
    age = (now-at).total_seconds()
    if type(breadth) not in (int, float) or not math.isfinite(breadth) or not 0 <= breadth <= 1 or value.get('state') not in ('ON', 'OFF'):
        raise ValueError('门禁状态无效')
    status = 'error' if age < 0 else 'warn' if age > 36*3600 else 'blocked' if value['state'] == 'ON' else 'ok'
    detail = '拦截新开仓' if value['state'] == 'ON' else '此门禁放行'
    if age < 0:
        detail = '门禁时间来自未来'
    elif age > 36*3600:
        detail = '门禁超过 36 小时未更新'
    result = item('gate', '广度门禁', status, f'{detail} · B {breadth:.1%}', 'trading_log.db / breadth_gate_state', at)
    result.update(value=value['state'], breadth=breadth, day=value.get('day') if isinstance(value.get('day'), str) else '', needs_human=value.get('needs_human') is True)
    return result


def inspect_gate(trading, now):
    try:
        return gate_state(trading, now)
    except (OSError, ValueError, TypeError, OverflowError, RecursionError, sqlite3.Error):
        return item('gate', '广度门禁', 'unknown', '来源缺失、格式无效或无法读取',
                    'trading_log.db / breadth_gate_state')

def pool_bridge(trading, universe, now):
    rows = read_rows(trading, 'SELECT symbol, updated_at FROM pool_symbols ORDER BY symbol')
    if not rows or any(not isinstance(row['symbol'], str) or not row['symbol'] for row in rows):
        raise ValueError('没有已提交的池配置')
    times = [parse_stamp(row['updated_at']) for row in rows]
    if max(times) > now:
        raise ValueError('池配置时间来自未来')
    kv_rows = read_rows(universe, "SELECT k,v FROM kv WHERE k IN ('last_rotation_date','rotation_bridge_pending')")
    kv = {}
    for row in kv_rows:
        if row['k'] in kv:
            raise ValueError('轮换状态字段重复')
        kv[row['k']] = row['v']
    if 'rotation_bridge_pending' in kv:
        return item('pool_bridge', '选股 → 池配置', 'warn', '桥接尚未完成；保留现有配置', 'universe.db / kv → pool_symbols', max(times))
    last = datetime.strptime(kv.get('last_rotation_date', ''), '%Y-%m-%d').date()
    if last > now.date():
        raise ValueError('轮换登记日来自未来')
    due = last+timedelta(days=14)
    due += timedelta(days=(1-due.weekday()) % 7)
    due_time = datetime.combine(due, datetime.min.time(), timezone.utc).replace(hour=12, minute=15)
    status = 'warn' if now >= due_time else 'ok'
    detail = f'已提交 {len(rows)} 个标的；轮换登记日 {last}；引擎整点读取'
    if status == 'warn':
        detail += '；已到下次轮换时点'
    return item('pool_bridge', '选股 → 池配置', status, detail, 'universe.db / kv → pool_symbols（提交记录）', max(times))

def log_tail(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('日志缺失或不是普通文件')
    with path.open('rb') as stream:
        size = os.fstat(stream.fileno()).st_size
        start = max(0, size-65536)
        stream.seek(start)
        if start:
            stream.readline()
        lines = stream.read(65536).decode('utf-8', errors='replace').splitlines()
    return [line.strip() for line in lines if line.strip()], path.stat().st_mtime

def heartbeat_job(root, now):
    lines, mtime = log_tail(Path(root)/'logs/heartbeat.log')
    written = datetime.fromtimestamp(mtime, timezone.utc)
    if written > now:
        raise ValueError('日志文件时间来自未来')
    valid = []
    for i, line in enumerate(lines):
        if line.startswith('[OK] '):
            if re.fullmatch(r'\[OK\] \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}', line) is None:
                raise ValueError('巡检成功行时间损坏')
            valid.append((i, parse_stamp(line[5:])))
    last, at = valid[-1] if valid else (-1, written)
    later = lines[last+1:]
    failed = any(re.search(r'(^|\s)(\[FAIL[ \]]|\[ERROR\]|Error:|panic:|Caused by:)', line) for line in later)
    if failed:
        status, detail, at = 'error', '最新输出包含失败', written
    elif not valid:
        status, detail = 'unknown', '没有完整的巡检终态'
    elif later:
        status, detail = 'warn', '新一轮有输出，尚未见完成终态'
    else:
        age = (now-at).total_seconds()
        if age < 0:
            status, detail = 'error', '巡检成功时间来自未来'
        elif age > 3600:
            status, detail = 'error', '巡检成功记录超过 60 分钟'
        elif age > 900:
            status, detail = 'warn', '巡检成功记录超过 15 分钟'
        else:
            status, detail = 'ok', '最近一次巡检完成'
    return item('heartbeat_job', '定时巡检', status, detail, 'logs/heartbeat.log（最后完成块）', at)

def alerts(root, now):
    path = Path(root)/'real_heartbeat_state.json'
    if path.is_symlink() or path.stat().st_size > 65536:
        raise ValueError('告警状态文件不可读取')
    with path.open('rb') as stream:
        value = unique_json(stream.read(65537).decode('utf-8'))
    count, sent = value.get('fail_count'), value.get('last_alert')
    if type(count) is not int or not 0 <= count <= 10**9 or type(sent) not in (int, float) or not math.isfinite(sent) or sent < 0:
        raise ValueError('告警状态字段无效')
    if not sent:
        return item('alerts', '巡检告警回执', 'unknown', f'连续失败 {count} 次；尚无发送回执', 'real_heartbeat_state.json / last_alert')
    at = datetime.fromtimestamp(sent, timezone.utc)
    if at > now:
        raise ValueError('告警回执时间来自未来')
    return item('alerts', '巡检告警回执', 'recorded', f'已有发送回执；连续失败 {count} 次', 'real_heartbeat_state.json / last_alert（发送接口回执）', at)

def scheduled_jobs():
    names = [('heartbeat', '巡检'), ('breadth', '广度更新'), ('doctor', '深度诊断'),
             ('fills', '成交采集'), ('report', '日报'), ('signals', '信号报表'),
             ('preflight', '开盘前检查'), ('run_daily', '选股管线'),
             ('trading_backup', '账本备份'), ('universe_backup', '选股库备份')]
    schedules = {key: [] for key, _ in names}
    available = False
    try:
        result = subprocess.run(['crontab', '-l'], capture_output=True, text=True, timeout=1)
        available = result.returncode == 0 and len(result.stdout) <= 65536
        if available:
            for line in result.stdout.splitlines():
                fields = line.split(None, 5)
                if len(fields) != 6 or any(re.fullmatch(r'[0-9*/,\-]+', value) is None for value in fields[:5]):
                    continue
                timing, command = ' '.join(fields[:5]), fields[5]
                match = re.search(r'(^|\s)(?:\S*/)?xnlh-ops\s+(heartbeat|breadth|doctor|fills|report|signals|preflight)(\s|$)', command)
                key = match[2] if match else 'run_daily' if re.search(r'-m\s+quant\.universe\.run_daily(\s|$)', command) else None
                if key is None and '.backup' in command:
                    key = 'trading_backup' if 'trading_log.db' in command else 'universe_backup' if 'universe.db' in command else None
                if key:
                    schedules[key].append(timing)
    except (OSError, subprocess.SubprocessError):
        pass
    return [dict(id=key, title=title, status='configured' if available and schedules[key] else 'unknown',
                 schedules=schedules[key], source='当前面板用户 crontab',
                 detail='已登记，执行结果另看运行记录' if schedules[key] else '未读取到对应登记')
            for key, title in names]

def build_runtime_status(data_dir, trading, alpha, universe, now=None):
    now = now or datetime.now(timezone.utc)
    definitions = [
        ('engine_heartbeat', '引擎落盘', 'trading_log.db / equity.ts', lambda: engine_heartbeat(trading, now)),
        ('engine_candles', '引擎 K 线', 'alpha_os.db / ohlcv_1h', lambda: engine_candles(trading, alpha, now)),
        ('l2_samples', '盘口样本文件', 'market_data / 文件修改时间', lambda: sample_files(data_dir, 'market_data', '盘口样本文件', now)),
        ('trade_samples', '逐笔样本文件', 'trades / 文件修改时间', lambda: sample_files(data_dir, 'trades', '逐笔样本文件', now)),
        ('pool_bridge', '选股 → 池配置', 'universe.db / kv → pool_symbols', lambda: pool_bridge(trading, universe, now)),
        ('gate', '广度门禁', 'trading_log.db / breadth_gate_state', lambda: inspect_gate(trading, now)),
        ('heartbeat_job', '定时巡检', 'logs/heartbeat.log', lambda: heartbeat_job(data_dir, now)),
        ('alerts', '巡检告警回执', 'real_heartbeat_state.json', lambda: alerts(data_dir, now)),
    ]
    checks = []
    for key, title, source, inspect in definitions:
        try:
            checks.append(inspect())
        except (OSError, ValueError, TypeError, OverflowError, RecursionError, sqlite3.Error):
            # Never return raw logs/errors: upstream exceptions may contain credential-bearing URLs.
            checks.append(item(key, title, 'unknown', '来源缺失、格式无效或无法读取', source))
    return dict(valid=True, scope='dashboard_host', observed_at=utc_stamp(now),
                host=socket.gethostname(), data_root=str(Path(data_dir).resolve()),
                checks=checks, jobs=scheduled_jobs())
