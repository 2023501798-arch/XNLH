#!/usr/bin/env python3
"""Server watch: checks what the panel shows and sends Telegram when something is wrong, and once a day a summary.

    python -m quant.scripts.watch             every 5 minutes from cron
    python -m quant.scripts.watch --summary   once a day

A new or changed problem is sent at once, an unchanged one again every 6 hours, and the all-clear when it ends.
State lives in <data dir>/watch_state.json. Read-only otherwise: it never trades or cancels.
"""
import argparse
import html
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(_ROOT), str(_ROOT / 'quant')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from quant.core.alert import TelegramAlert  # noqa: E402
from quant.dashboard import status  # noqa: E402

REPEAT_S = 6 * 3600
LIMITS = {'recorder': 600, 'collector': 600, 'backup': 36 * 3600, 'pull': 36 * 3600}
DISK_LIMIT = 0.85
NAMES = {'xnlh-onchain-recorder': '链上录制器', 'xnlh-market-collector': 'xyz 采集器', 'xnlh-dashboard': '面板'}
PARTS = {'account': '账户', 'recorder': '录制器', 'outcomes': '结果市场', 'data': '数据', 'services': '服务'}


def problems(o, disk_used, today):
    out = []
    for key, name in PARTS.items():
        if not o[key].get('ok'):
            out.append(f'{name}读不到：{o[key].get("error", "")}')
    for unit, state in (o['services'].get('units') or {}).items():
        if state != 'active':
            out.append(f'{NAMES.get(unit, unit)}没在运行（{state}）')
    r, d, a = o['recorder'], o['data'], o['account']
    if r.get('ok') and (r.get('last_write_age_s') is None or r['last_write_age_s'] > LIMITS['recorder']):
        out.append('录制器超过 10 分钟没有新数据')
    if d.get('ok'):
        if d.get('collector_age_s') is None or d['collector_age_s'] > LIMITS['collector']:
            out.append('xyz 采集器超过 10 分钟没有新数据')
        day = d.get('candles_1m_day')
        if not day or (datetime.strptime(today, '%Y%m%d') - datetime.strptime(day, '%Y%m%d')).days > 2:
            out.append(f'1m K 线最新一天是 {day or "没有"}，每天的抓取可能没跑')
        if d.get('server_backup_age_s') is None or d['server_backup_age_s'] > LIMITS['backup']:
            out.append('服务器备份超过 36 小时没更新')
        if d.get('local_pull_age_s') is None or d['local_pull_age_s'] > LIMITS['pull']:
            out.append('超过 36 小时没拉回本机')
    if a.get('ok') and a.get('configured'):
        held = a.get('perp_positions', 0) + a.get('outcome_positions', 0)
        if held or a.get('open_orders', 0):
            out.append(f'没有策略在跑，账户却有 {held} 个持仓、{a.get("open_orders", 0)} 笔挂单')
    if disk_used > DISK_LIMIT:
        out.append(f'磁盘用了 {disk_used:.0%}')
    return out


def decide(state, found, now):
    """Return (message or None, new state)."""
    before = state.get('problems', [])
    if found:
        if found != before or now - state.get('alerted_at', 0) >= REPEAT_S:
            text = '⚠️ <b>XNLH 巡检</b>\n' + '\n'.join('· ' + html.escape(p) for p in found)
            return text, {'problems': found, 'alerted_at': now}
        return None, state
    if before:
        return '✅ <b>XNLH 巡检</b>\n之前的问题都已恢复', {'problems': [], 'alerted_at': now}
    return None, state


def summary(o):
    a, r, d, s = o['account'], o['recorder'], o['data'], o['services']
    lines = ['📒 <b>XNLH 日报</b>']
    if a.get('ok') and a.get('configured'):
        lines.append(f'权益 ${a["equity"]:,.2f}，持仓 {a["perp_positions"] + a["outcome_positions"]}，挂单 {a.get("open_orders", 0)}')
    if r.get('ok'):
        lines.append(f'录制：在售合约 {r["outcomes_live"]} 份，今天 {r["today_files"]} 个文件、{r["today_mb"]} MB')
    if d.get('ok'):
        lines.append(f'1m K 线最新 {d.get("candles_1m_day") or "没有"}')
    down = [NAMES.get(u, u) for u, v in (s.get('units') or {}).items() if v != 'active']
    lines.append('服务都在运行' if s.get('ok') and not down else '没在运行：' + '、'.join(down or ['读不到']))
    return '\n'.join(lines)


def account_address(env_file=Path('/opt/xnlh/.env.dashboard')):
    """The public account address the panel uses; only that one key is taken from its env file."""
    if os.environ.get('XNLH_ACCOUNT_ADDRESS'):
        return os.environ['XNLH_ACCOUNT_ADDRESS']
    try:
        for line in env_file.read_text(encoding='utf-8').splitlines():
            key, _, value = line.partition('=')
            if key.strip() == 'XNLH_ACCOUNT_ADDRESS':
                return value.strip().strip('"').strip("'")
    except OSError:
        pass
    return ''


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--summary', action='store_true')
    a = ap.parse_args(argv)
    data_dir = Path(os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data'))
    o = status.overview(data_dir, account_address(), None)
    alert = TelegramAlert()
    if a.summary:
        return 0 if alert.send(summary(o)) else 1
    usage = shutil.disk_usage(data_dir)
    found = problems(o, usage.used / usage.total, datetime.now(timezone.utc).strftime('%Y%m%d'))
    path = data_dir / 'watch_state.json'
    try:
        state = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        state = {}
    text, new_state = decide(state, found, time.time())
    if text and not alert.send(text):
        return 1  # state stays, so the next run tries again
    if new_state != state:
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(new_state, ensure_ascii=False), encoding='utf-8')
        tmp.replace(path)
    print(f'{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} problems={len(found)}' + (' sent' if text else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
