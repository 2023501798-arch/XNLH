import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime

sys.path.insert(0, 'D:/XNLH/quant')
from backtest.engine import SLTPEngine

LOOKBACK = 24
THRESHOLD = 20
FIXED_SL = 0.05
TRAILING_SL = 0.04
TAKE_PROFIT = 0.05
MAX_HOLD = 4
FEE = 0.0007

SYMBOLS = ['BTC', 'HYPE', 'ZEC']
WEIGHTS = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

START_DATE = '2026-01-01'
END_DATE = '2026-07-25'

DB_PATH = 'D:/XNLH/data/alpha_os.db'

def load_data(symbol, start, end):
    conn = sqlite3.connect(DB_PATH)
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(symbol,))
    if len(oi) == 0:
        conn.close()
        return None

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts')

    price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(symbol,))
    conn.close()

    if len(price) == 0:
        return None

    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts')

    merged = oi.join(price, how='inner').dropna()

    merged_6h = merged.resample('6h').agg({
        'oi_value': 'last',
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
    }).dropna()

    merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
    merged_6h = merged_6h['2025-12-01':end]
    return merged_6h

def generate_signals(data):
    factor = data['factor'].dropna()
    if len(factor) < LOOKBACK + 1:
        return pd.Series(0, index=data.index, name='signal')

    signals = pd.Series(0, index=factor.index, name='signal')
    for i in range(LOOKBACK, len(factor)):
        current = factor.iloc[i]
        window = factor.iloc[i - LOOKBACK:i]
        if len(window) < 10:
            continue
        p_high = np.percentile(window, 100 - THRESHOLD)
        p_low = np.percentile(window, THRESHOLD)
        if current >= p_high:
            signals.iloc[i] = 1
        elif current <= p_low:
            signals.iloc[i] = -1

    return signals

def run_half_year_backtest():
    print("====================================================================================================")
    print(f"       【XNLH 官方标准回测引擎 — 2026年上半年全量回测审计 (2026-01-01 至 {END_DATE})】")
    print("====================================================================================================\n")

    results_dict = {}
    equity_curves = {}
    all_trades = []

    engine_master = SLTPEngine(
        fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT,
        pos_size=1.0, fee=FEE, max_hold=MAX_HOLD, bars_per_year=1460
    )

    for sym in SYMBOLS:
        w = WEIGHTS[sym]
        data = load_data(sym, '2025-12-01', END_DATE)
        if data is None or len(data) < LOOKBACK + 20:
            print(f"[WARN] {sym} 数据不足")
            continue

        signals = generate_signals(data)
        
        data_sub = data[START_DATE:END_DATE].copy()
        signals_sub = signals.reindex(data_sub.index).fillna(0).astype(int)

        df = data_sub[['open', 'high', 'low', 'close']].copy()

        engine = SLTPEngine(
            fixed_sl=FIXED_SL,
            trailing_sl=TRAILING_SL,
            take_profit=TAKE_PROFIT,
            pos_size=w,
            fee=FEE,
            max_hold=MAX_HOLD,
            bars_per_year=1460,
        )

        res, trades, eq = engine.run(df, signals_sub)

        for t in trades:
            t['symbol'] = sym
            t['weight'] = w
            t['entry_time'] = df.index[t['entry_idx']]
            t['exit_time'] = df.index[t['exit_idx']]
            all_trades.append(t)

        results_dict[sym] = res
        equity_curves[sym] = eq

    print(">>> 模块一：【分标的绩效汇总 (2026-01-01 至 2026-07-25)】")
    print(f"{'标的':<6} | {'资金权重':<8} | {'总交易笔数':<10} | {'胜率 WR%':<10} | {'盈亏比 PF':<10} | {'总收益率 TotalRet%':<18} | {'最大回撤 MDD%':<14} | {'夏普比率 Sharpe':<12}")
    print("-" * 105)

    for sym in SYMBOLS:
        r = results_dict[sym]
        w_str = f"{WEIGHTS[sym]*100:.1f}%"
        trades_cnt = r.get('Trades', 0)
        wr_str = f"{r.get('WR%', 0):.1f}%"
        pf_str = f"{r.get('PF', 0):.2f}"
        ret_str = f"{r.get('TotalRet%', 0):+9.2f}%"
        mdd_str = f"{r.get('MDD%', 0):.2f}%"
        sharpe_str = f"{r.get('Sharpe', 0):.2f}"
        print(f"{sym:<6} | {w_str:<8} | {trades_cnt:<10} | {wr_str:<10} | {pf_str:<10} | {ret_str:<18} | {mdd_str:<14} | {sharpe_str:<12}")

    eq_df = pd.DataFrame(equity_curves)
    combined_equity = 1.0 + (eq_df['BTC'] - 1.0) + (eq_df['HYPE'] - 1.0) + (eq_df['ZEC'] - 1.0)

    portfolio_perf = engine_master._calc_stats(combined_equity, all_trades)

    print("-" * 105)
    print(f"{'组合总体':<6} | {'100.0%':<8} | {len(all_trades):<10} | {portfolio_perf.get('WR%', 0):.1f}%      | {portfolio_perf.get('PF', 0):.2f}       | {portfolio_perf.get('TotalRet%', 0):+9.2f}%         | {portfolio_perf.get('MDD%', 0):.2f}%        | {portfolio_perf.get('Sharpe', 0):.2f}")
    print("=" * 105)

    print("\n>>> 模块二：【2026年 逐月收益与回撤拆解 (Monthly Breakdown)】")
    print(f"{'月份 (Month)':<12} | {'月度交易笔数':<12} | {'月度胜率 WR%':<12} | {'月度净收益率 NetRet%':<18} | {'月末组合累计权益 (Equity)'}")
    print("-" * 80)

    trades_df = pd.DataFrame(all_trades)
    trades_df['entry_dt'] = pd.to_datetime(trades_df['entry_time'])
    trades_df['month'] = trades_df['entry_dt'].dt.strftime('%Y-%m')

    combined_equity.index = pd.to_datetime(combined_equity.index)
    
    # Calculate monthly return from first to last bar of each month
    monthly_series = combined_equity.resample('1ME').last()

    prev_eq = 1.0
    for m in ['2026-01', '2026-02', '2026-03', '2026-04', '2026-05', '2026-06', '2026-07']:
        m_trades = trades_df[trades_df['month'] == m] if len(trades_df) > 0 else []
        m_cnt = len(m_trades)
        m_wins = (m_trades['return'] > 0).sum() if m_cnt > 0 else 0
        m_wr = (m_wins / m_cnt * 100) if m_cnt > 0 else 0.0

        sub_eq = combined_equity[combined_equity.index.strftime('%Y-%m') == m]
        if len(sub_eq) > 0:
            curr_eq = sub_eq.iloc[-1]
            m_ret = (curr_eq - prev_eq) / prev_eq * 100
        else:
            curr_eq = prev_eq
            m_ret = 0.0

        print(f"{m:<12} | {m_cnt:<12} | {m_wr:<11.1f}% | {m_ret:+17.2f}% | {curr_eq:<10.4f}")
        prev_eq = curr_eq

    print("=" * 80)
    print(f"\n【半年度硬核审计结论】：")
    print(f"  1. 2026年至今 (2026-01-01 -> 2026-07-25) 组合总交易笔数: {len(all_trades)} 笔")
    print(f"  2. 组合累计净收益率: {portfolio_perf.get('TotalRet%', 0):+.2f}%")
    print(f"  3. 组合历史最大回撤 (MDD): {portfolio_perf.get('MDD%', 0):.2f}%")
    print(f"  4. 组合盈亏比 (PF): {portfolio_perf.get('PF', 0):.2f}")
    print(f"  5. 组合夏普比率 (Sharpe): {portfolio_perf.get('Sharpe', 0):.2f}\n")

if __name__ == '__main__':
    run_half_year_backtest()
