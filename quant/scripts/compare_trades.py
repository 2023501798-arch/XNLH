"""
XNLH 标准化实盘 vs 回测逐笔对账工具
=====================================
用法:
    python quant/scripts/compare_trades.py --live-db <账本副本>
    python quant/scripts/compare_trades.py --live-db <账本副本> --limit 20 --days 7

功能:
    1. 只读本地账本副本 (pull_backups.py 拉取)。不连生产库。
    2. 本地 SLTPEngine 回测引擎在同时间窗口、同资产池上生成孪生模拟交易
    3. 逐笔对齐入场、出场、盈亏、平仓类型及价格滑点，输出标准核验表
"""
import sys
import os
import argparse
import math
import sqlite3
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


def run_matching_backtest(pool_symbols, start_dt, end_dt):
    """在指定时间区间跑对应标的的回测模拟"""
    alpha_db = get_db_path('alpha_os.db')
    if not os.path.exists(alpha_db):
        alpha_db = os.path.join(_QUANT_DIR, 'data', 'alpha_os.db')
    
    conn = sqlite3.connect(Path(alpha_db).resolve().as_uri() + '?mode=ro', uri=True)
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


def load_closed_trades(path, *, limit=None, start=None, end=None):
    """Read closed lifecycles from a local copy; explicit bounds are UTC [start, end)."""
    clauses = ['exit_time IS NOT NULL', 'pnl IS NOT NULL']
    params = []
    if start is not None:
        clauses.append('julianday(entry_time) >= julianday(?)')
        params.append(start.isoformat())
    if end is not None:
        clauses.append('julianday(exit_time) < julianday(?)')
        params.append(end.isoformat())
    query = 'SELECT * FROM trades WHERE ' + ' AND '.join(clauses) + ' ORDER BY julianday(exit_time) DESC'
    if limit is not None:
        query += ' LIMIT ?'
        params.append(limit)
    with sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute(query, params)]


def match_trade_entries(live, backtest, max_entry_delay_s=120):
    """One shared, unambiguous lifecycle matcher for the CLI and research replay."""
    if not live or not backtest:
        return [], ['missing live or backtest trade data']
    pairs, failures, used, live_ids = [], [], set(), set()
    normalize = lambda s: str(s).upper().split(':')[-1].removeprefix('XYZ-').removesuffix('USDT')
    direction = lambda v: 1 if str(v).upper() in ('1', '1.0', 'LONG', 'BUY') else -1 if str(v).upper() in ('-1', '-1.0', 'SHORT', 'SELL') else 0
    for trade in live:
        identity = trade.get('trade_id')
        if not identity or identity in live_ids:
            failures.append(f'duplicate/missing lifecycle ID: {identity}')
            continue
        live_ids.add(identity)
        try:
            entry = pd.to_datetime(trade['entry_time'], utc=True)
            side = direction(trade.get('direction', trade.get('side')))
            if not side or pd.isna(entry):
                raise ValueError('invalid entry direction/time')
            candidates = []
            for i, model in enumerate(backtest):
                if i in used or normalize(model.get('symbol')) != normalize(trade.get('symbol')):
                    continue
                if direction(model.get('direction', model.get('pos'))) != side:
                    continue
                stamp = pd.to_datetime(model['entry_time'], utc=True)
                if pd.notna(stamp) and abs((stamp - entry).total_seconds()) <= max_entry_delay_s:
                    candidates.append((i, model))
            if len(candidates) != 1:
                failures.append(f'{identity}: expected exactly one matching entry, got {len(candidates)}')
                continue
            index, model = candidates[0]
            used.add(index)
            pairs.append((trade, model))
        except (KeyError, ValueError, TypeError) as exc:
            failures.append(f'{identity}: invalid/missing data ({exc})')
    return pairs, failures


def compare_live_to_backtest(live, backtest, max_entry_delay_s=120, max_price_deviation=0.02):
    """Compare paired entry/exit prices; no assertion of complete strategy parity."""
    import math
    pairs, failures = match_trade_entries(live, backtest, max_entry_delay_s)
    for trade, model in pairs:
        try:
            for key in ('entry_price', 'exit_price'):
                actual, expected = float(trade[key]), float(model[key])
                if not math.isfinite(actual) or not math.isfinite(expected) or expected <= 0 or abs(actual / expected - 1) > max_price_deviation:
                    failures.append(f'{trade["trade_id"]}: {key} outside tolerance')
        except (KeyError, ValueError, TypeError) as exc:
            failures.append(f'{trade["trade_id"]}: invalid/missing data ({exc})')
    return failures


def utc_argument(value):
    stamp = pd.to_datetime(value, utc=True)
    if pd.isna(stamp):
        raise ValueError('empty UTC timestamp')
    return stamp.to_pydatetime()


def main(argv=None):
    parser = argparse.ArgumentParser(description="实盘 vs 回测逐笔对账工具")
    parser.add_argument("--limit", type=int, default=None, help="展示笔数；默认最近15笔，显式区间默认全部")
    parser.add_argument("--days", type=int, default=7, help="回测覆盖天数")
    parser.add_argument('--live-db', required=True, help='Local ledger copy; this tool never connects to production')
    parser.add_argument('--live-only', action='store_true', help='仅查实盘成交记录，不跑本地回测对比 (秒级)')
    parser.add_argument('--start', help='UTC起点（含）；须与--end一起提供')
    parser.add_argument('--end', help='UTC终点（不含）；按已平仓生命周期筛选')
    parser.add_argument('--max-entry-delay-s', type=float, default=120, help='配对时间容差（秒），默认120；研究小时回放可显式使用3600')
    args = parser.parse_args(argv)
    if not math.isfinite(args.max_entry_delay_s) or args.max_entry_delay_s < 0:
        parser.error('max-entry-delay-s must be finite and nonnegative')
    if (args.start is None) != (args.end is None):
        parser.error('--start and --end must be supplied together')
    start_bound = end_bound = None
    if args.start is not None:
        try:
            start_bound, end_bound = utc_argument(args.start), utc_argument(args.end)
        except (ValueError, TypeError, OverflowError) as error:
            parser.error(f'invalid UTC interval: {error}')
        if start_bound >= end_bound:
            parser.error('--start must be before --end')
    if (args.limit is not None and args.limit <= 0) or args.days <= 0:
        parser.error('limit/days must be positive')

    print("=" * 115)
    print(f"  XNLH 实盘 vs 回测 逐笔标准化对账单")
    print("=" * 115)

    limit = args.limit if args.limit is not None else (None if start_bound is not None else 15)
    raw_live = load_closed_trades(args.live_db, limit=limit, start=start_bound, end=end_bound)
    if not raw_live:
        print('FAIL: no closed live trades available; no parity conclusion')
        return 1

    print(f"\n>>> [1] 账本副本最近 {len(raw_live)} 笔真实成交记录:")
    df_live = pd.DataFrame(raw_live)
    cols_live = [c for c in ['trade_id', 'symbol', 'direction', 'side', 'entry_time', 'exit_time', 'entry_price', 'exit_price', 'pnl_pct', 'pnl'] if c in df_live.columns]
    print(df_live[cols_live].to_string(index=False))

    if args.live_only:
        print("\n" + "=" * 115)
        print("  [--live-only] 已展示实盘成交记录，跳过本地模拟回测对比。")
        print("=" * 115)
        return 0

    pool_symbols = sorted({t['symbol'] for t in raw_live if t.get('symbol')})
    now_utc = end_bound if end_bound is not None else datetime.now(timezone.utc)
    start_utc = start_bound if start_bound is not None else now_utc - timedelta(days=args.days)
    from quant.backtest.presets import BREAKOUT_V20
    print("研究口径成本（高于实盘配置费率，不等于实付费用）：",
          {k: v for k, v in BREAKOUT_V20.items() if 'fee' in k or 'slip' in k})
    
    bt_raw = run_matching_backtest(pool_symbols, start_utc, now_utc)

    print(f"\n>>> [2] 本地回测引擎同时间段 ({start_utc.strftime('%m-%d')} ~ {now_utc.strftime('%m-%d')}) 模拟交易 ({len(bt_raw)} 笔):")
    if bt_raw:
        df_bt = pd.DataFrame(bt_raw)
        cols_bt = [c for c in ['symbol', 'direction', 'entry_price', 'exit_price', 'net_return', 'exit_type', 'bars_held'] if c in df_bt.columns]
        print(df_bt[cols_bt].to_string(index=False))
    else:
        print("  回测端该窗口内无开仓信号")

    print("\n" + "=" * 115)
    pairs, _ = match_trade_entries(raw_live, bt_raw, args.max_entry_delay_s)
    print(f'Entry matches: {len(pairs)}/{len(raw_live)} (same symbol/direction, delay <= {args.max_entry_delay_s:g}s)')
    failures = compare_live_to_backtest(raw_live, bt_raw, max_entry_delay_s=args.max_entry_delay_s)
    for failure in failures:
        print('[FAIL]', failure)
    print('Observed entry/price comparison:', 'FAIL' if failures else 'PASS within declared tolerances')
    print('Not a claim of complete signal parity: versioned pool and fill replay remain required.')
    print("=" * 115)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
