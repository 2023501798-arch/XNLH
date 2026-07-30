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
        'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last',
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

def analyze_exit_reasons():
    all_trades = []

    for sym in SYMBOLS:
        w = WEIGHTS[sym]
        data = load_data(sym, '2025-12-01', END_DATE)
        if data is None or len(data) < LOOKBACK + 20:
            continue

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
            all_trades.append(t)

    df_trades = pd.DataFrame(all_trades)
    
    # Standardize exit type labels
    def map_exit_label(exit_type):
        if 'take_profit' in exit_type:
            return '固定 5% 止盈 (Take Profit)'
        elif 'trailing_sl' in exit_type:
            return '移动 4% 跟踪止损 (Trailing SL)'
        elif 'fixed_sl' in exit_type:
            return '固定 5% 硬止损 (Fixed SL)'
        elif exit_type == 'signal_exit':
            return '信号离场 (Signal Exit)'
        elif exit_type == 'signal_reversal':
            return '信号反转 (Signal Reversal)'
        elif exit_type == 'max_hold':
            return '满 24 小时出场 (Max Hold)'
        else:
            return exit_type

    df_trades['exit_label'] = df_trades['exit_type'].apply(map_exit_label)

    print("====================================================================================================")
    print("      【2026 上半年 706 笔交易 平仓类型与止盈止损硬核拆解 (2026-01-01 至 2026-07-25)】")
    print("====================================================================================================\n")

    print(f"{'离场类型 (Exit Type)':<30} | {'笔数':<6} | {'占比 %':<8} | {'胜率 %':<8} | {'单笔平均收益 %':<14} | {'总收益贡献 %'}")
    print("-" * 95)

    total_cnt = len(df_trades)
    grouped = df_trades.groupby('exit_label')

    for label, group in grouped:
        cnt = len(group)
        pct = (cnt / total_cnt) * 100
        wins = (group['return'] > 0).sum()
        wr = (wins / cnt) * 100
        avg_ret = group['return'].mean() * 100
        sum_ret = group['return'].sum() * 100
        print(f"{label:<30} | {cnt:<6} | {pct:<7.1f}% | {wr:<7.1f}% | {avg_ret:+13.2f}% | {sum_ret:+12.2f}%")

    print("-" * 95)
    print(f"{'合计 (Total)':<30} | {total_cnt:<6} | 100.0%  | {(df_trades['return'] > 0).sum()/total_cnt*100:.1f}%   | {df_trades['return'].mean()*100:+13.2f}% | {df_trades['return'].sum()*100:+12.2f}%\n")

if __name__ == '__main__':
    analyze_exit_reasons()
