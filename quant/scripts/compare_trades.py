"""
XNLH 标准化实盘 vs 回测逐笔对账工具
=====================================
用法:
    python quant/scripts/compare_trades.py
    python quant/scripts/compare_trades.py --limit 20
    python quant/scripts/compare_trades.py --days 7

功能:
    1. 直连云端生产数据库 /opt/xnlh/data/trading_log.db 读取真实成交记录
    2. 本地 SLTPEngine 回测引擎在同时间窗口、同资产池上生成孪生模拟交易
    3. 逐笔对齐入场、出场、盈亏、平仓类型及价格滑点，输出标准核验表
"""
import sys
import os
import argparse
import sqlite3
import subprocess
import json
from pathlib import Path
from datetime import datetime, timedelta, timezone
import pandas as pd

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)

if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)
if _PROJECT_DIR not in sys.path:
    sys.path.insert(0, _PROJECT_DIR)

from quant.universe.rolling_backtest import load_ohlcv, backtest_window
from quant.config.paths import get_db_path


def fetch_remote_trades(limit=15):
    """从云端拉取最近已成交平仓的实盘记录"""
    cmd = [
        "ssh", "-p", "2222", "-i", os.path.expanduser("~/.ssh/xnlh-new"),
        "admin@8.219.7.110",
        "/opt/xnlh/.venv/bin/python -"
    ]
    script = f"""
import sqlite3, json
db = '/opt/xnlh/data/trading_log.db'
conn = sqlite3.connect(db)
conn.row_factory = sqlite3.Row
rows = conn.execute("SELECT * FROM trades WHERE exit_time IS NOT NULL AND pnl IS NOT NULL ORDER BY julianday(exit_time) DESC LIMIT {int(limit)}").fetchall()
print(json.dumps([dict(r) for r in rows]))
conn.close()
"""
    try:
        p = subprocess.run(cmd, input=script, capture_output=True, text=True, timeout=15)
        if p.stdout.strip():
            return json.loads(p.stdout.strip())
    except Exception as e:
        print(f"  [WARN] 远程拉取失败: {e}")
    return []


def run_matching_backtest(pool_symbols, start_dt, end_dt):
    """在指定时间区间跑对应标的的回测模拟"""
    alpha_db = get_db_path('alpha_os.db')
    if not os.path.exists(alpha_db):
        alpha_db = os.path.join(_QUANT_DIR, 'data', 'alpha_os.db')
    
    conn = sqlite3.connect(alpha_db)
    start_ts = int(start_dt.timestamp() * 1000)
    end_ts = int(end_dt.timestamp() * 1000)
    
    bt_trades = []
    for sym in pool_symbols:
        df_sym = load_ohlcv(sym, conn)
        if df_sym.empty or len(df_sym) < 200:
            continue
        r = backtest_window(sym, df_sym, start_ts, end_ts)
        if r is not None and len(r['trades']) > 0:
            for t in r['trades']:
                t_dict = dict(t) if isinstance(t, dict) else t.__dict__ if hasattr(t, '__dict__') else {}
                t_dict['symbol'] = sym.replace('USDT', '')
                bt_trades.append(t_dict)
    conn.close()
    return bt_trades


def compare_live_to_backtest(live, backtest, max_entry_delay_s=120, max_price_deviation=0.02):
    """Match each observed lifecycle once; this is not signal-parity proof.

    Extra hypothetical backtest trades are not silently labelled live fills.
    Versions, pool eligibility and execution constraints require separate replay.
    """
    import math
    if not live or not backtest:
        return ['missing live or backtest trade data']
    failures, used, live_ids = [], set(), set()
    normalize = lambda s: str(s).upper().split(':')[-1].removeprefix('XYZ-').removesuffix('USDT')
    direction = lambda value: 1 if str(value).upper() in ('1', 'LONG', 'BUY') else -1 if str(value).upper() in ('-1', 'SHORT', 'SELL') else 0
    for trade in live:
        identity = trade.get('trade_id')
        if not identity or identity in live_ids:
            failures.append(f'duplicate/missing lifecycle ID: {identity}')
            continue
        live_ids.add(identity)
        try:
            entry = pd.to_datetime(trade['entry_time'], utc=True)
            candidates = [(i, t) for i, t in enumerate(backtest) if i not in used
                          and normalize(t.get('symbol')) == normalize(trade.get('symbol'))
                          and direction(t.get('direction')) == direction(trade.get('direction', trade.get('side')))
                          and abs((pd.to_datetime(t['entry_time'], utc=True) - entry).total_seconds()) <= max_entry_delay_s]
            if len(candidates) != 1:
                failures.append(f'{identity}: expected exactly one matching entry, got {len(candidates)}')
                continue
            index, model = candidates[0]
            used.add(index)
            for key in ('entry_price', 'exit_price'):
                actual, expected = float(trade[key]), float(model[key])
                if not math.isfinite(actual) or not math.isfinite(expected) or expected <= 0 or abs(actual / expected - 1) > max_price_deviation:
                    failures.append(f'{identity}: {key} outside tolerance')
        except (KeyError, ValueError, TypeError) as exc:
            failures.append(f'{identity}: invalid/missing data ({exc})')
    return failures


def main():
    parser = argparse.ArgumentParser(description="实盘 vs 回测逐笔对账工具")
    parser.add_argument("--limit", type=int, default=15, help="展示最近交易笔数")
    parser.add_argument("--days", type=int, default=7, help="回测覆盖天数")
    parser.add_argument('--live-db', help='Read a local ledger snapshot without SSH')
    parser.add_argument('--live-only', action='store_true', help='仅查实盘成交记录，不跑本地回测对比 (秒级)')
    args = parser.parse_args()
    if args.limit <= 0 or args.days <= 0:
        parser.error('limit/days must be positive')

    print("=" * 115)
    print(f"  XNLH 实盘 vs 回测 逐笔标准化对账单")
    print("=" * 115)

    if args.live_db:
        with sqlite3.connect(Path(args.live_db).resolve().as_uri() + '?mode=ro', uri=True) as conn:
            conn.row_factory = sqlite3.Row
            raw_live = [dict(r) for r in conn.execute(
                'SELECT * FROM trades WHERE exit_time IS NOT NULL AND pnl IS NOT NULL '
                'ORDER BY julianday(exit_time) DESC LIMIT ?', (args.limit,))]
    else:
        raw_live = fetch_remote_trades(limit=args.limit)
    if not raw_live:
        print('FAIL: no closed live trades available; no parity conclusion')
        return 1

    print(f"\n>>> [1] 云端实盘最近 {len(raw_live)} 笔真实成交记录:")
    df_live = pd.DataFrame(raw_live)
    cols_live = [c for c in ['trade_id', 'symbol', 'side', 'entry_time', 'exit_time', 'entry_price', 'exit_price', 'pnl_pct', 'pnl'] if c in df_live.columns]
    print(df_live[cols_live].to_string(index=False))

    if args.live_only:
        print("\n" + "=" * 115)
        print("  [--live-only] 已展示实盘成交记录，跳过本地模拟回测对比。")
        print("=" * 115)
        return 0

    pool_symbols = sorted({t['symbol'] for t in raw_live if t.get('symbol')})
    now_utc = datetime.now(timezone.utc)
    start_utc = now_utc - timedelta(days=args.days)
    
    bt_raw = run_matching_backtest(pool_symbols, start_utc, now_utc)

    print(f"\n>>> [2] 本地回测引擎同时间段 ({start_utc.strftime('%m-%d')} ~ {now_utc.strftime('%m-%d')}) 模拟交易 ({len(bt_raw)} 笔):")
    if bt_raw:
        df_bt = pd.DataFrame(bt_raw)
        cols_bt = [c for c in ['symbol', 'direction', 'entry_price', 'exit_price', 'net_return', 'exit_type', 'bars_held'] if c in df_bt.columns]
        print(df_bt[cols_bt].to_string(index=False))
    else:
        print("  回测端该窗口内无开仓信号")

    print("\n" + "=" * 115)
    failures = compare_live_to_backtest(raw_live, bt_raw)
    for failure in failures:
        print('[FAIL]', failure)
    print('Observed entry/price comparison:', 'FAIL' if failures else 'PASS within declared tolerances')
    print('Not a claim of complete signal parity: versioned pool and fill replay remain required.')
    print("=" * 115)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
