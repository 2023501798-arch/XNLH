"""
================================================================================
  WorldQuant 101 加密货币 (Crypto 6H) 因子回测研究脚本
================================================================================
测试对象：
  1. Alpha #6 : 量价相关性背减 (-1 * corr(close, volume, 24))
  2. Alpha #12: 成交量变率与逆向动量 (sign(vol_change) * -1 * price_change)
  3. Alpha #33: 波动率挤压放量突破 ((body/range) * vol_percentile)
  4. Alpha #53: 多空力量极值偏移 (pressure_shift)
  5. Alpha #101: 收盘价实体比例 ((close-open)/(high-low))
  6. 组合因子: oiv_chg_6h + Alpha #33 波动率挤压过滤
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

def load_data(symbol, start='2026-01-01', end='2026-07-30'):
    conn = sqlite3.connect(DB_PATH)
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(symbol,))
    price = pd.read_sql('SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(symbol,))
    conn.close()

    if len(oi) == 0 or len(price) == 0:
        return None

    oi['ts'] = pd.to_datetime(oi['ts'], format='mixed')
    price['ts'] = pd.to_datetime(price['ts'], format='mixed')

    merged = oi.set_index('ts').join(price.set_index('ts'), how='inner').dropna()
    merged_6h = merged.resample('6h').agg({
        'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'
    }).dropna()

    return merged_6h[start:end]


def compute_worldquant_factors(df):
    """计算 5 个适配 6H 周期 WorldQuant Alpha 因子"""
    o, h, l, c, v = df['open'], df['high'], df['low'], df['close'], df['volume']
    
    # 1. Alpha #6: 量价相关性
    rolling_corr = c.rolling(24).corr(v).fillna(0)
    alpha_6 = -1.0 * rolling_corr

    # 2. Alpha #12: 成交量变率逆向动量
    vol_change = v.pct_change(1).fillna(0)
    price_change = c.pct_change(1).fillna(0)
    alpha_12 = np.sign(vol_change) * (-1.0 * price_change)

    # 3. Alpha #33: 波动率挤压放量突破
    body = (c - o).abs()
    rng = (h - l).replace(0, 1e-5)
    vol_perc = v.rolling(24).apply(lambda x: pd.Series(x).rank(pct=True).iloc[-1] if len(x)>0 else 0.5, raw=False).fillna(0.5)
    alpha_33 = (body / rng) * vol_perc

    # 4. Alpha #53: 多空力量极值偏移
    pressure = (2 * c - h - l) / (rng + 1e-5)
    alpha_53 = pressure - pressure.shift(4).fillna(0)

    # 5. Alpha #101: 实体占 K 线比例
    alpha_101 = (c - o) / (rng + 1e-5)

    # 原有 oiv_chg_6h 因子
    oiv_factor = df['oi_value'].pct_change(1).fillna(0)

    return {
        'Alpha_6': alpha_6,
        'Alpha_12': alpha_12,
        'Alpha_33': alpha_33,
        'Alpha_53': alpha_53,
        'Alpha_101': alpha_101,
        'OIV_6H': oiv_factor
    }


def generate_signal_from_factor(factor_series, lookback=24, threshold=20):
    signals = pd.Series(0, index=factor_series.index)
    for i in range(lookback, len(factor_series)):
        cur = factor_series.iloc[i]
        win = factor_series.iloc[i - lookback:i]
        if len(win) < 10:
            continue
        p_high = np.percentile(win, 100 - threshold)
        p_low = np.percentile(win, threshold)
        if cur >= p_high:
            signals.iloc[i] = 1
        elif cur <= p_low:
            signals.iloc[i] = -1
    return signals


def main():
    print("=========================================================================")
    print("   WorldQuant 101 Crypto 6H 因子回测测试 (2026.01.01 ~ 2026.07.30)")
    print("=========================================================================\n")

    symbols = ['BTC', 'HYPE', 'ZEC']
    weights = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

    datasets = {}
    factors_dict = {}

    for sym in symbols:
        df = load_data(sym)
        if df is not None:
            datasets[sym] = df
            factors_dict[sym] = compute_worldquant_factors(df)

    factor_names = ['Alpha_6', 'Alpha_12', 'Alpha_33', 'Alpha_53', 'Alpha_101', 'OIV_6H']

    results = []

    for fname in factor_names:
        eng = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, pos_size=0.33, fee=0.0007, max_hold=4)
        all_trades = []

        for sym in symbols:
            df = datasets[sym]
            fac = factors_dict[sym][fname]
            sigs = generate_signal_from_factor(fac)
            df_price = df[['open', 'high', 'low', 'close']].copy()
            res, trades, eq = eng.run(df_price, sigs)
            for t in trades:
                t['symbol'] = sym
                t['entry_time'] = df.index[min(t['entry_idx'], len(df) - 1)]
                all_trades.append(t)

        tdf = pd.DataFrame(all_trades).sort_values('entry_time').reset_index(drop=True)
        if len(tdf) == 0:
            continue

        # 逐笔串行复利计算
        equity = 1000.0
        eq_hist = [1000.0]
        for idx, row in tdf.iterrows():
            r = row['net_return'] * weights[row['symbol']]
            equity += equity * r
            eq_hist.append(equity)

        eq_arr = np.array(eq_hist)
        pk = np.maximum.accumulate(eq_arr)
        mdd = ((eq_arr - pk) / pk).min() * 100
        wins = len(tdf[tdf['capital_return'] > 0])
        wr = wins / len(tdf) * 100

        results.append({
            '因子名称': fname,
            '交易笔数': len(tdf),
            '资金胜率 WR%': f"{wr:.1f}%",
            '单利总收益': f"{tdf['capital_return'].sum()*100:+.2f}%",
            '两步法复利终值': f"${equity:,.2f}",
            '复利净收益率': f"+{(equity/1000.0-1)*100:,.2f}%",
            '最大回撤 MDD': f"{mdd:.2f}%"
        })

    res_df = pd.DataFrame(results)
    print("=========================================================================")
    print("  【WorldQuant 101 因子测试对照表】")
    print("=========================================================================")
    print(res_df.to_string(index=False))
    print("=========================================================================\n")


if __name__ == '__main__':
    main()
