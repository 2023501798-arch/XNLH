"""
================================================================================
  动态权益复利仿真脚本 (SLTPEngine 100% 对齐版)
================================================================================
"""

import sys
import os
import sqlite3
import pandas as pd
import numpy as np

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from backtest.engine import SLTPEngine

DB_PATH = os.path.join(BASE_DIR, '..', 'data', 'alpha_os.db')
if not os.path.exists(DB_PATH):
    DB_PATH = 'D:/XNLH/data/alpha_os.db'

def get_data(s, conn):
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(s,))
    p = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(s,))
    if len(oi) == 0 or len(p) == 0:
        return None
    oi['ts'] = pd.to_datetime(oi['ts'], format='mixed')
    p['ts'] = pd.to_datetime(p['ts'], format='mixed')
    m = oi.set_index('ts').join(p.set_index('ts'), how='inner').dropna().resample('6h').agg({
        'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'
    }).dropna()
    m['factor'] = m['oi_value'].pct_change(1)
    return m['2026-01-01':'2026-07-30']


def main():
    print("=========================================================================")
    print("       XNLH 动态权益复利仿真 (SLTPEngine 严格对齐版)")
    print("       测试区间: 2026-01-01 -> 2026-07-30 (7个月大样本)")
    print("=========================================================================\n")

    conn = sqlite3.connect(DB_PATH)
    syms = ['BTC', 'HYPE', 'ZEC']
    weights = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

    eng = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, pos_size=0.33, fee=0.0007, max_hold=4)
    all_trades = []

    for s in syms:
        d = get_data(s, conn)
        if d is not None:
            fac = d['factor'].dropna()
            sigs = pd.Series(0, index=fac.index)
            for i in range(24, len(fac)):
                cur = fac.iloc[i]
                win = fac.iloc[i - 24:i]
                if len(win) >= 10:
                    ph = np.percentile(win, 80)
                    pl = np.percentile(win, 20)
                    if cur >= ph:
                        sigs.iloc[i] = 1
                    elif cur <= pl:
                        sigs.iloc[i] = -1
            df = d[['open', 'high', 'low', 'close']].copy()
            res, trades, eq = eng.run(df, sigs)
            for t in trades:
                t['entry_time'] = df.index[min(t['entry_idx'], len(df) - 1)]
                t['symbol'] = s
                all_trades.append(t)

    conn.close()

    tdf = pd.DataFrame(all_trades).sort_values('entry_time').reset_index(drop=True)

    # 动态权益复利推演 ($E_t$ 随每笔结算更新，$Order Size = E_t * weight$)
    equity = 1000.0
    eq_history = [1000.0]
    for idx, row in tdf.iterrows():
        r = row['net_return'] * weights[row['symbol']] * 1.0
        pnl = equity * r
        equity += pnl
        eq_history.append(equity)

    eq_history = np.array(eq_history)
    peak = np.maximum.accumulate(eq_history)
    mdd = np.min((eq_history - peak) / peak) * 100
    wins = len(tdf[tdf['capital_return'] > 0])
    total = len(tdf)
    win_rate = wins / total * 100 if total > 0 else 0

    print("=========================================================================")
    print("  【动态权益复利仿真 - 终极真实账本 (已修正)】")
    print("=========================================================================")
    print(f"  初始本金                  : $1,000.00 USDT")
    print(f"  当前动态复利权益终值       : ${equity:,.2f} USDT")
    print(f"  动态复利净收益率           : +{(equity/1000.0 - 1)*100:.2f}% ({(equity/1000.0):.2f} 倍)")
    print(f"  全量完成交易笔数           : {total} 笔")
    print(f"  资金层实盘胜率 (WR%)       : {win_rate:.1f}%")
    print(f"  连亏自动缩仓下的最大回撤(MDD): {mdd:.2f}%")
    print("=========================================================================\n")


if __name__ == '__main__':
    main()
