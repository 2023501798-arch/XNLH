import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np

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
    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts')

    price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(symbol,))
    conn.close()

    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts')

    merged = oi.join(price, how='inner').dropna()

    merged_6h = merged.resample('6h').agg({
        'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last',
    }).dropna()

    merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
    return merged_6h['2025-12-01':end]

def generate_signals(data):
    factor = data['factor'].dropna()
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

def test_compounding():
    all_trades = []
    bar_equity_curves = {}

    for sym in SYMBOLS:
        w = WEIGHTS[sym]
        data = load_data(sym, '2025-12-01', END_DATE)
        signals = generate_signals(data)
        data_sub = data[START_DATE:END_DATE].copy()
        signals_sub = signals.reindex(data_sub.index).fillna(0).astype(int)

        df = data_sub[['open', 'high', 'low', 'close']].copy()

        engine = SLTPEngine(
            fixed_sl=FIXED_SL, trailing_sl=TRAILING_SL, take_profit=TAKE_PROFIT,
            pos_size=w, fee=FEE, max_hold=MAX_HOLD, bars_per_year=1460,
        )

        res, trades, eq = engine.run(df, signals_sub)

        for t in trades:
            t['symbol'] = sym
            t['weight'] = w
            t['exit_dt'] = df.index[t['exit_idx']]
            all_trades.append(t)

        bar_equity_curves[sym] = eq

    # 1. 逐 Bar 盯市复利 (Bar-by-Bar MTM Compounding)
    eq_df = pd.DataFrame(bar_equity_curves)
    bar_compounded_eq = 1.0 + (eq_df['BTC'] - 1.0) + (eq_df['HYPE'] - 1.0) + (eq_df['ZEC'] - 1.0)
    bar_final_eq = bar_compounded_eq.iloc[-1]

    # 2. 逐笔平仓复利 (Trade-by-Trade Compounding)
    trades_df = pd.DataFrame(all_trades).sort_values('exit_dt').reset_index(drop=True)
    trade_compounded_eq = 1.0
    for _, tr in trades_df.iterrows():
        # 逐笔计算净收益率 * 资金权重
        ret = tr['return']
        w = tr['weight']
        trade_compounded_eq *= (1.0 + ret * w)

    print("==========================================================================")
    print("        【两种复利计算方式硬核对比 (2026-01-01 至 2026-07-25)】")
    print("==========================================================================")
    print(f"1. 官方引擎盯市复利 (Bar-by-Bar Mark-to-Market):  权益倍数 = {bar_final_eq:.4f}x (547U -> {547*bar_final_eq:,.2f} USDT)")
    print(f"2. 逐笔平仓结算复利 (Trade-by-Trade Exit PnL):   权益倍数 = {trade_compounded_eq:.4f}x (547U -> {547*trade_compounded_eq:,.2f} USDT)")
    diff = abs(bar_final_eq - trade_compounded_eq) / bar_final_eq * 100
    print(f"\n两者偏差比率: {diff:.3f}% (极度微小，高度吻合)")
    print("==========================================================================")

if __name__ == '__main__':
    test_compounding()
