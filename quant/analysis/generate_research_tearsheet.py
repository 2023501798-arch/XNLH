import sys
import os
import sqlite3
import pandas as pd
import numpy as np

sys.path.insert(0, r'd:\XNLH\quant')
from backtest.engine import SLTPEngine

def run_research_tearsheet():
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
        if n == 0: return {'n': 0, 'wr': 0, 'aw': 0, 'al': 0, 'exp': 0, 'pf': 0, 'fee_ratio': 0}
        wins = sub[sub['return'] > 0]
        losses = sub[sub['return'] <= 0]
        pw = len(wins) / n
        pl = len(losses) / n
        aw = wins['return'].mean() if len(wins) > 0 else 0
        al = abs(losses['return'].mean()) if len(losses) > 0 else 0
        pf = (wins['return'].sum() / abs(losses['return'].sum())) if abs(losses['return'].sum()) > 0 else np.nan
        exp = (pw * aw) - (pl * al)
        total_gross_win = wins['return'].sum()
        fee_cost = n * (0.0005 * 2 + 0.0001 * 2)
        fee_ratio = (fee_cost / total_gross_win * 100) if total_gross_win > 0 else 0
        return {'n': n, 'wr': pw*100, 'aw': aw*100, 'al': al*100, 'exp': exp*100, 'pf': pf, 'fee_ratio': fee_ratio}

    print("==========================================================================================")
    print("                【XNLH 策略交易期望 E(Expectancy) & 归因审计分析】")
    print("==========================================================================================")

    print("\n>>> 1. 多空方向交易期望 (LONG vs SHORT Expectancy):")
    for d, name in [(1, 'LONG 多单'), (-1, 'SHORT 空单')]:
        r = calc_stats(df[df['direction'] == d])
        print(f"  {name}: 交易笔数={r['n']} | 胜率={r['wr']:.1f}% | 单笔期望 E(X)=+{r['exp']:.2f}% | Profit Factor={r['pf']:.2f} | 平均盈利=+{r['aw']:.2f}% | 平均亏损=-{r['al']:.2f}%")

    print("\n>>> 2. 出场机制交易期望 (Exit Mechanism Expectancy):")
    for etype in df['exit_type'].unique():
        r = calc_stats(df[df['exit_type'] == etype])
        pf_str = f"{r['pf']:.2f}" if not np.isnan(r['pf']) else "Inf"
        print(f"  [{etype:<20}]: 笔数={r['n']:<4} | 胜率={r['wr']:<5.1f}% | 单笔期望 E(X)=+{r['exp']:<5.2f}% | PF={pf_str:<5} | 均盈=+{r['aw']:<5.2f}% | 均亏=-{r['al']:<5.2f}%")

    print("\n>>> 3. HYPE 跨年份 Expectancy 稳定性:")
    hype_df = df[df['symbol'] == 'HYPE']
    for yr in sorted(hype_df['year'].dropna().unique()):
        r = calc_stats(hype_df[hype_df['year'] == yr])
        print(f"  HYPE {int(yr)}年: 笔数={r['n']} | 胜率={r['wr']:.1f}% | 单笔期望 E(X)=+{r['exp']:.2f}% | Profit Factor={r['pf']:.2f} | 均盈=+{r['aw']:.2f}% | 均亏=-{r['al']:.2f}%")

    print("\n>>> 4. 滚动 Rolling 100/200 笔衰减追踪:")
    for label, sub in [("全历史 (2604笔)", df), ("最近 200 笔", df.tail(200)), ("最近 100 笔", df.tail(100)), ("7月至今 (81笔)", df[df['entry_time'] >= '2026-07-01'])]:
        r = calc_stats(sub)
        print(f"  {label:<15}: 笔数={r['n']:<4} | 胜率={r['wr']:<5.1f}% | 单笔期望 E(X)=+{r['exp']:<5.2f}% | PF={r['pf']:<5.2f} | 均盈=+{r['aw']:<5.2f}% | 均亏=-{r['al']:<5.2f}% | 手续费占比={r['fee_ratio']:.1f}%")

if __name__ == '__main__':
    run_research_tearsheet()
