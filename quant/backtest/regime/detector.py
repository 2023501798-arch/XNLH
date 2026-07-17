"""
Regime Detector
===============
每天自动运行，输出 Trend x Volatility 二维矩阵，
保存到 history.db 供 Dashboard 和长期验证使用。

用法:
    python detector.py                  # 跑昨天
    python detector.py --date 2026-07-07  # 跑指定日期
    python detector.py --all            # 跑全量数据
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ob_signals
ob_signals.DB_PATH = os.environ.get('OB_DB_PATH', '/opt/xnlh/data/orderbook.db')

import sqlite3
import argparse
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from ob_signals import SignalFactory, load_orderbook, split_by_symbol

# ============================================================
#  Regime Computation
# ============================================================

def compute_regime(df_sym: pd.DataFrame,
                   trend_window: int = 450,
                   trend_thresh: float = 0.003,
                   vol_window: int = 450,
                   vol_mult: float = 2.0) -> pd.DataFrame:
    """为单个标的计算 regime 标签。全部 backward-looking，无未来函数。"""
    df_sym = df_sym.copy()

    # 15min trend
    price_15m_ago = df_sym['last_price'].shift(trend_window)
    ret_15m = (df_sym['last_price'] - price_15m_ago) / price_15m_ago
    df_sym['ret_15m'] = ret_15m
    df_sym['trend'] = 'ranging'
    df_sym.loc[ret_15m > trend_thresh, 'trend'] = 'uptrend'
    df_sym.loc[ret_15m < -trend_thresh, 'trend'] = 'downtrend'

    # 15min volatility
    high = df_sym['last_price'].rolling(vol_window, min_periods=50).max()
    low = df_sym['last_price'].rolling(vol_window, min_periods=50).min()
    range_15m = (high - low) / df_sym['last_price']
    vol_median = range_15m.median()
    df_sym['range_15m'] = range_15m
    df_sym['vol_regime'] = 'normal'
    df_sym.loc[range_15m > vol_median * vol_mult, 'vol_regime'] = 'high_vol'
    df_sym.loc[range_15m < vol_median * 0.5, 'vol_regime'] = 'low_vol'

    # Combined
    df_sym['regime'] = df_sym['trend'] + '_' + df_sym['vol_regime']
    return df_sym


# ============================================================
#  Trade Simulation
# ============================================================

def sim_trades(df: pd.DataFrame, tp: float = 0.005, sl: float = 0.01,
               max_hold: float = 4.0, slip_bps: float = 2.0,
               us_hours_only: bool = True) -> list:
    """模拟 ask_pressure<-0.3 做空交易，记录 regime。"""
    factory = SignalFactory()
    short_fn = factory.get('ask_pressure')
    coins = split_by_symbol(df)

    # Add regime + signals
    all_rows = []
    for sym, df_sym in coins.items():
        df_sym = compute_regime(df_sym)
        df_sym['sig'] = short_fn(df_sym, threshold=0.3).values
        all_rows.append(df_sym)

    merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)

    slip = slip_bps / 10000
    positions = {}
    trades = []

    for _, row in merged.iterrows():
        sym = row['symbol']
        price = row['last_price']
        t = row['timestamp']

        # Exit
        if sym in positions:
            pos = positions[sym]
            ret = (pos['entry_price'] - price) / pos['entry_price']
            hours = (t - pos['entry_time']) / pd.Timedelta(hours=1)
            exit_reason = None
            if ret >= tp:
                exit_reason = 'tp'
            elif ret <= -sl:
                exit_reason = 'sl'
            elif hours >= max_hold:
                exit_reason = 'timeout'

            if exit_reason:
                exit_price = price * (1 + slip)
                actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
                trades.append({
                    'symbol': sym, 'pnl_pct': actual_ret * 100,
                    'trend': pos['trend'], 'vol': pos['vol'],
                    'regime': pos['regime'], 'reason': exit_reason,
                    'entry_time': pos['entry_time'], 'exit_time': t,
                })
                del positions[sym]

        # Entry
        if sym not in positions and row['sig'] == 1:
            if us_hours_only:
                hour = t.hour + t.minute / 60.0
                if not (hour >= 22.0 or hour < 4.0):
                    continue
            entry_price = price * (1 - slip)
            positions[sym] = {
                'entry_price': entry_price, 'entry_time': t,
                'trend': row['trend'], 'vol': row['vol_regime'],
                'regime': row['regime'],
            }

    # Close remaining
    for sym in list(positions.keys()):
        pos = positions[sym]
        last_price = merged[merged['symbol'] == sym].iloc[-1]['last_price']
        exit_price = last_price * (1 + slip)
        actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
        trades.append({
            'symbol': sym, 'pnl_pct': actual_ret * 100,
            'trend': pos['trend'], 'vol': pos['vol'],
            'regime': pos['regime'], 'reason': 'end_of_data',
            'entry_time': pos['entry_time'], 'exit_time': None,
        })

    return trades


# ============================================================
#  Matrix Builder
# ============================================================

def build_matrix(trades: list) -> dict:
    """从交易列表构建2D矩阵统计。"""
    def _stats(subset):
        if len(subset) < 3:
            return {'trades': len(subset), 'wr': None, 'pf': None, 'pnl': None}
        wins = [t for t in subset if t['pnl_pct'] > 0]
        losses = [t for t in subset if t['pnl_pct'] <= 0]
        wr = len(wins) / len(subset) * 100
        pf = abs(sum(t['pnl_pct'] for t in wins)) / abs(sum(t['pnl_pct'] for t in losses)) \
            if losses and sum(t['pnl_pct'] for t in losses) != 0 else 999
        pnl = sum(t['pnl_pct'] for t in subset)
        return {'trades': len(subset), 'wr': round(wr, 1), 'pf': round(pf, 2), 'pnl': round(pnl, 2)}

    matrix = {}
    for trend in ['downtrend', 'ranging', 'uptrend']:
        for vol in ['normal', 'high_vol', 'low_vol']:
            key = f'{trend}_{vol}'
            matrix[key] = _stats([t for t in trades if t['trend'] == trend and t['vol'] == vol])

    # 1D summaries
    matrix['trend_down'] = _stats([t for t in trades if t['trend'] == 'downtrend'])
    matrix['trend_range'] = _stats([t for t in trades if t['trend'] == 'ranging'])
    matrix['trend_up'] = _stats([t for t in trades if t['trend'] == 'uptrend'])
    matrix['vol_normal'] = _stats([t for t in trades if t['vol'] == 'normal'])
    matrix['vol_high'] = _stats([t for t in trades if t['vol'] == 'high_vol'])
    matrix['vol_low'] = _stats([t for t in trades if t['vol'] == 'low_vol'])
    matrix['all'] = _stats(trades)

    return matrix


# ============================================================
#  Database
# ============================================================

HISTORY_DB = os.environ.get('REGIME_DB', os.path.expanduser('~/regime_history.db'))


def init_db():
    os.makedirs(os.path.dirname(HISTORY_DB), exist_ok=True)
    conn = sqlite3.connect(HISTORY_DB)
    conn.execute('''CREATE TABLE IF NOT EXISTS daily (
        date TEXT PRIMARY KEY,
        total_trades INTEGER,
        total_wr REAL,
        total_pf REAL,
        total_pnl REAL,
        matrix_json TEXT,
        created_at TEXT
    )''')
    conn.commit()
    conn.close()


def save_daily(date_str: str, matrix: dict):
    init_db()
    import json
    conn = sqlite3.connect(HISTORY_DB)
    total = matrix.get('all', {})
    conn.execute('''INSERT OR REPLACE INTO daily
        (date, total_trades, total_wr, total_pf, total_pnl, matrix_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (date_str, total.get('trades', 0), total.get('wr'), total.get('pf'),
         total.get('pnl'), json.dumps(matrix), datetime.utcnow().isoformat()))
    conn.commit()
    conn.close()


# ============================================================
#  Report
# ============================================================

def print_report(date_str: str, matrix: dict):
    print(f"\n{'='*60}")
    print(f"  Regime Report: {date_str}")
    print(f"  Signal: ask_pressure<-0.3 | TP 0.5% | SL 1% | Hold 4h")
    print(f"{'='*60}")

    total = matrix.get('all', {})
    if total.get('trades', 0) == 0:
        print("  No trades today.")
        return

    print(f"\n  Total: {total['trades']} trades | WR={total.get('wr','-')}% | PF={total.get('pf','-')} | PnL={total.get('pnl','-')}%")

    print(f"\n  {'':14s} {'Normal':>14s} {'High Vol':>14s} {'Low Vol':>14s}")
    print(f"  {'-'*60}")
    for trend in ['downtrend', 'ranging', 'uptrend']:
        row = f"  {trend:12s}"
        for vol in ['normal', 'high_vol', 'low_vol']:
            key = f'{trend}_{vol}'
            d = matrix.get(key, {})
            if d.get('trades', 0) >= 3:
                cell = f"{d['trades']:3d} | PF {d['pf']:.1f}"
            elif d.get('trades', 0) > 0:
                cell = f"{d['trades']:3d} | -"
            else:
                cell = "  -"
            row += f" {cell:>14s}"
        print(row)

    # PnL matrix
    print(f"\n  {'':14s} {'Normal':>14s} {'High Vol':>14s} {'Low Vol':>14s}")
    print(f"  {'-'*60}")
    for trend in ['downtrend', 'ranging', 'uptrend']:
        row = f"  {trend:12s}"
        for vol in ['normal', 'high_vol', 'low_vol']:
            key = f'{trend}_{vol}'
            d = matrix.get(key, {})
            if d.get('pnl') is not None:
                cell = f"PnL={d['pnl']:+.2f}%"
            else:
                cell = "  -"
            row += f" {cell:>14s}"
        print(row)

    # Verdict
    vol_n = matrix.get('vol_normal', {})
    vol_h = matrix.get('vol_high', {})
    if vol_n.get('pf') and vol_h.get('pf'):
        if vol_n['pf'] > 1.0 and vol_h['pf'] < 1.0:
            print(f"\n  Regime: Normal vol (PF {vol_n['pf']}) > High vol (PF {vol_h['pf']})")
        elif vol_n['pf'] > vol_h['pf']:
            print(f"\n  Regime: Normal vol still ahead (PF {vol_n['pf']} vs {vol_h['pf']})")
        else:
            print(f"\n  Regime: WARNING - High vol outperformed (PF {vol_h['pf']} vs {vol_n['pf']})")


# ============================================================
#  Main
# ============================================================

def run_for_date(date_str: str):
    """跑指定日期的 regime 分析。"""
    # Parse date and compute time range
    dt = datetime.strptime(date_str, '%Y-%m-%d')
    # US session: 22:00 Beijing (14:00 UTC) to 04:00+1 Beijing (20:00 UTC)
    # We load the full day + buffer for regime computation
    start = (dt - timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S')
    end = (dt + timedelta(hours=29)).strftime('%Y-%m-%d %H:%M:%S')  # next day 05:00

    df = load_orderbook(start=start, end=end)
    if df.empty:
        print(f"  No data for {date_str}")
        return None

    trades = sim_trades(df)
    # Filter to only trades that entered on the target date
    trades = [t for t in trades if t.get('entry_time') and str(t['entry_time'])[:10] == date_str]

    matrix = build_matrix(trades)
    save_daily(date_str, matrix)
    print_report(date_str, matrix)
    return matrix


def run_all():
    """跑全量数据，按天分组。"""
    df = load_orderbook()
    if df.empty:
        print("No data.")
        return

    dates = sorted(df['timestamp'].dt.strftime('%Y-%m-%d').unique())
    print(f"Dates: {dates}")

    for date_str in dates:
        trades = sim_trades(df)
        trades = [t for t in trades if t.get('entry_time') and str(t['entry_time'])[:10] == date_str]
        matrix = build_matrix(trades)
        save_daily(date_str, matrix)
        print_report(date_str, matrix)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Regime Detector')
    parser.add_argument('--date', default=None, help='Date to analyze (YYYY-MM-DD)')
    parser.add_argument('--all', action='store_true', help='Run all dates')
    args = parser.parse_args()

    if args.all:
        run_all()
    elif args.date:
        run_for_date(args.date)
    else:
        # Default: yesterday
        yesterday = (datetime.utcnow() - timedelta(hours=8)).strftime('%Y-%m-%d')
        run_for_date(yesterday)
