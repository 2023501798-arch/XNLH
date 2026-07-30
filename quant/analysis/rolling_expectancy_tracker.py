import sys
import os
import sqlite3
import pandas as pd
import numpy as np

sys.path.insert(0, r'd:\XNLH\quant')
from backtest.engine import SLTPEngine

def run_rolling_expectancy_audit():
    os_db_path = 'd:/XNLH/data/alpha_os.db'
    conn = sqlite3.connect(os_db_path)

    symbols = ['BTC', 'HYPE', 'ZEC']
    data_dict = {}

    for sym in symbols:
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(sym,))
        price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(sym,))
        if len(oi) == 0 or len(price) == 0:
            continue
        oi['ts'] = pd.to_datetime(oi['ts'])
        price['ts'] = pd.to_datetime(price['ts'])
        merged = oi.set_index('ts').join(price.set_index('ts'), how='inner').dropna()
        merged_6h = merged.resample('6h').agg({
            'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'
        }).dropna()
        merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
        data_dict[sym] = merged_6h

    conn.close()

    LOOKBACK = 24
    THRESHOLD = 20
    engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, pos_size=0.33, fee=0.0005, slippage=0.0001, max_hold=4)

    all_trades = []
    for sym, data in data_dict.items():
        factor = data['factor'].dropna()
        signals = pd.Series(0, index=factor.index)
        for i in range(LOOKBACK, len(factor)):
            current = factor.iloc[i]
            window = factor.iloc[i-LOOKBACK:i]
            p_high = np.percentile(window, 100 - THRESHOLD)
            p_low = np.percentile(window, THRESHOLD)
            if current >= p_high:
                signals.iloc[i] = 1
            elif current <= p_low:
                signals.iloc[i] = -1

        metrics, t_list, eq = engine.run(data, signals)
        for t in t_list:
            t_dict = dict(t) if isinstance(t, dict) else t.__dict__ if hasattr(t, '__dict__') else {}
            entry_idx = t_dict.get('entry_idx')
            if entry_idx is not None and entry_idx < len(data):
                t_dict['entry_time'] = data.index[entry_idx]
            t_dict['symbol'] = sym
            all_trades.append(t_dict)

    df = pd.DataFrame(all_trades).sort_values('entry_time').reset_index(drop=True)
    df['year'] = pd.to_datetime(df['entry_time']).dt.year

    def calc_stats(sub):
        n = len(sub)
        if n == 0: return {}
        wins = sub[sub['return'] > 0]
        losses = sub[sub['return'] <= 0]
        pw = len(wins) / n
        pl = len(losses) / n
        aw = wins['return'].mean() if len(wins) > 0 else 0
        al = abs(losses['return'].mean()) if len(losses) > 0 else 0
        pf = (wins['return'].sum() / abs(losses['return'].sum())) if abs(losses['return'].sum()) > 0 else np.nan
        exp = (pw * aw) - (pl * al)
        return {'n': n, 'wr': pw*100, 'aw': aw*100, 'al': al*100, 'exp': exp*100, 'pf': pf}

    print("====================================================================================================")
    print("                     【XNLH Alpha 期望衰减与多年份稳定性分析报告】")
    print("====================================================================================================")

    print("\n>>> 1. 跨年份 Expectancy 稳定性 (2022 ~ 2026):")
    print(f"{'年份':<6} | {'总交易笔数':<10} | {'胜率 WR%':<10} | {'单笔期望 E(X)':<14} | {'Profit Factor':<14} | {'平均盈利':<10} | {'平均亏损'}")
    print("-" * 85)
    for yr in sorted(df['year'].dropna().unique()):
        r = calc_stats(df[df['year'] == yr])
        print(f"{int(yr):<6} | {r['n']:<10} | {r['wr']:<9.1f}% | +{r['exp']:<13.2f}% | {r['pf']:<14.2f} | +{r['aw']:<9.2f}% | -{r['al']:.2f}%")

    print("\n>>> 2. 近期与 7 月份 Expectancy 衰减深度检测:")
    r_july = calc_stats(df[df['entry_time'] >= '2026-07-01'])
    r_live = calc_stats(df[df['entry_time'] >= '2026-07-20'])
    print(f"7月全月 (81笔)  : 胜率={r_july['wr']:.1f}% | 单笔期望 E(X)=+{r_july['exp']:.2f}% | Profit Factor={r_july['pf']:.2f} | 均盈=+{r_july['aw']:.2f}% | 均亏=-{r_july['al']:.2f}%")
    print(f"实盘期间(07-20~): 胜率={r_live['wr']:.1f}% | 单笔期望 E(X)=+{r_live['exp']:.2f}% | Profit Factor={r_live['pf']:.2f} | 均盈=+{r_live['aw']:.2f}% | 均亏=-{r_live['al']:.2f}%")

if __name__ == '__main__':
    run_rolling_expectancy_audit()
