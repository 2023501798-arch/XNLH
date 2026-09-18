"""
Real Engine Heartbeat — xnlh-real 存活监控 (Phase 4)
====================================================
判定依据 (双信号, 任一过期即故障):
  1. alpha_os.db: 池内标的最新 1H bar 距今 <= 90 分钟 (数据管道活)
  2. trading_log.db: equity 最新一行距今 <= 10 分钟 (引擎 sync 循环活, 60s 节流)

用法: python scripts/heartbeat_real.py   (cron 每 5 分钟)
告警: 连续 3 次故障且距上次告警 > 15 分钟 → Telegram
报平安: 每个 UTC 日首次检查成功 → 发一条日报 (2026-08-24)。
  告警通道自身静默死 (token 吊销/出网被墙/bot 被删) 无任何机制可自检,
  唯一防线 = 这条每日必到消息, 收不到即视为告警体系故障。
"""
import os
import sys
import json
import time
import sqlite3
import requests
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))

from trading.db import get_db_path  # noqa: E402
from data.market_store import get_latest_bars  # noqa: E402  # P# 修复 (2026-08-22 回炉): OHLCV 读取收口 market_store

STATE_FILE = os.path.join(os.path.dirname(get_db_path('t.db')), 'real_heartbeat_state.json')
BAR_MAX_AGE_MIN = 150  # 60m 跨度 + 60m 下根收盘 + 30m 容差 (防整点后半段假警)
EQUITY_MAX_AGE_MIN = 10
FAIL_THRESHOLD = 3
ALERT_COOLDOWN_S = 900


def _pool_symbols():
    """活跃交易池动态解析 (2026-08-23 审计修复 P1: 硬编码 SNDK/SPCX 在换池后
    监控永久失明/误报 — run_real 拉数已跟池, 心跳必须同口径)。
    优先级: trading_log.db pool_symbols 表 → universe.db PRODUCTION → 代码默认。
    返回 (标的列表, 来源标签)。"""
    try:
        conn = sqlite3.connect(get_db_path('trading_log.db'))
        try:
            rows = conn.execute('SELECT symbol, config FROM pool_symbols').fetchall()
        finally:
            conn.close()
        out = []
        for s, c in rows:
            active = True
            try:
                active = (json.loads(c) or {}).get('active', True)
            except Exception:
                pass
            if active and s not in out:
                out.append(s)
        if out:
            return out, 'pool_symbols'
    except Exception:
        pass
    try:
        udb = os.path.join(os.path.dirname(os.path.dirname(
            get_db_path('trading_log.db'))), 'quant', 'universe', 'universe.db')
        conn = sqlite3.connect(udb)
        try:
            out = [r[0] for r in conn.execute(
                'SELECT base_asset FROM symbols WHERE state = ?',
                ('PRODUCTION',)).fetchall() if r[0]]
        finally:
            conn.close()
        if out:
            return out, 'PRODUCTION'
    except Exception:
        pass
    return ['SNDK', 'SPCX'], 'code-default'


def _age_minutes(ts_str):
    dt = datetime.fromisoformat(ts_str.replace('T', ' ').replace('Z', '+00:00'))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).total_seconds() / 60.0


def check():
    problems = []
    symbols, pool_src = _pool_symbols()
    print(f"[heartbeat] 监控池 ({pool_src}): {symbols}")
    # P# 修复 (2026-08-22 回炉): 最新 bar 查询改用 market_store.get_latest_bars (OHLCV 只读走 market_store 规范通道)
    db_path = get_db_path('alpha_os.db')
    for sym in symbols:
        rows = get_latest_bars(db_path, "1h", sym, 1, "ts")
        row = rows[0] if rows else None
        if not row or not row[0]:
            problems.append(f'{sym}: no bars')
            continue
        age = _age_minutes(row[0])
        if age > BAR_MAX_AGE_MIN:
            problems.append(f'{sym}: bar stale {age:.0f}min')

    conn = sqlite3.connect(get_db_path('trading_log.db'))
    row = conn.execute("SELECT MAX(ts) FROM equity").fetchone()
    conn.close()
    if not row or not row[0]:
        problems.append('equity: no rows')
    else:
        age = _age_minutes(row[0])
        if age > EQUITY_MAX_AGE_MIN:
            problems.append(f'engine equity stale {age:.0f}min')
    return problems, symbols, pool_src


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding='utf-8') as f:
            return json.load(f)
    return {'fail_count': 0, 'last_alert': 0, 'last_ok': 0}


def _load_dotenv():
    """cron 环境无 TELEGRAM_* 变量 — 从 /opt/xnlh/.env 自加载 (2026-08-24)。
    手动 KEY=VALUE 解析, 不引依赖; 已存在的环境变量不覆盖。"""
    if os.environ.get('TELEGRAM_BOT_TOKEN'):
        return
    for path in ('/opt/xnlh/.env', os.path.join(HERE, '..', '..', '.env')):
        try:
            with open(path, encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#') and '=' in line:
                        k, v = line.split('=', 1)
                        os.environ.setdefault(k.strip(), v.strip())
            if os.environ.get('TELEGRAM_BOT_TOKEN'):
                return
        except Exception:
            continue


def send_telegram(text):
    token = os.environ.get('TELEGRAM_BOT_TOKEN', '')
    chat = os.environ.get('TELEGRAM_CHAT_ID', '')
    if not token or not chat:
        print('[WARN] telegram not configured, alert skipped')
        return False
    try:
        r = requests.post(
            f'https://api.telegram.org/bot{token}/sendMessage',
            json={'chat_id': chat, 'text': text, 'parse_mode': 'HTML'}, timeout=10)
        ok = bool(r.ok and (r.json().get('ok')))
        if not ok:
            print(f'[WARN] telegram rejected: HTTP {r.status_code} {r.text[:150]}')
        return ok
    except Exception as e:
        print(f'[WARN] telegram send failed: {type(e).__name__}')
        return False


def main():
    _load_dotenv()
    state = load_state()
    now = time.time()
    problems, symbols, pool_src = check()
    if not problems:
        state['fail_count'] = 0
        state['last_ok'] = now
        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        if state.get('last_daily_ping') != today:
            # 每日报平安 (2026-08-24): 每个 UTC 日首次成功检查发一条 —
            # 这条没到 = 告警通道本身挂了, 主动可察觉。发送失败不记日期, 下轮重试。
            if send_telegram(
                    f"✅ <b>xnlh 每日报平安</b> {today} UTC\n"
                    f"引擎存活 · 数据新鲜 · 监控池({pool_src}): {', '.join(symbols)}"):
                state['last_daily_ping'] = today
                print('[telegram] daily ping sent')
        with open(STATE_FILE, 'w', encoding='utf-8') as f:
            json.dump(state, f)
        print(f"[OK] {time.strftime('%Y-%m-%d %H:%M:%S')}")
        return
    state['fail_count'] = state.get('fail_count', 0) + 1
    downtime = int(now - state.get('last_ok', now)) // 60
    if state['fail_count'] >= FAIL_THRESHOLD and now - state.get('last_alert', 0) > ALERT_COOLDOWN_S:
        send_telegram(
            "🚨 <b>xnlh-real 异常</b>\n"
            + "\n".join(f'· {p}' for p in problems)
            + f"\n连续失败 {state['fail_count']} 次 / 疑似宕机 {downtime} 分钟")
        state['last_alert'] = now
    with open(STATE_FILE, 'w', encoding='utf-8') as f:
        json.dump(state, f)
    print(f"[FAIL {state['fail_count']}] " + '; '.join(problems))


if __name__ == '__main__':
    main()
