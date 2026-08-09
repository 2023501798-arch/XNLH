import sys
import os
import sqlite3
import pandas as pd
import numpy as np

sys.path.insert(0, r'd:\XNLH\quant')
from backtest.engine import SLTPEngine

def run_regime_analysis():
    os_db_path = 'd:/XNLH/data/alpha_os.db'
    conn = sqlite3.connect(os_db_path)

    symbols = ['HYPE', 'ZEC', 'ETH']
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
        merged_6h['tr'] = np.maximum(merged_6h['high'] - merged_6h['low'], np.maximum(abs(merged_6h['high'] - merged_6h['close'].shift(1)), abs(merged_6h['low'] - merged_6h['close'].shift(1))))
        merged_6h['atr'] = merged_6h['tr'].rolling(20).mean()
        merged_6h['sma20'] = merged_6h['close'].rolling(20).mean()
        merged_6h['trend_strength'] = abs(merged_6h['close'] - merged_6h['sma20']) / merged_6h['atr']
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
                t_dict['trend_strength'] = data['trend_strength'].iloc[entry_idx]
            t_dict['symbol'] = sym
            all_trades.append(t_dict)

    df = pd.DataFrame(all_trades)

    def calc_stats(sub):
        n = len(sub)
        if n == 0: return {'n': 0, 'wr': 0, 'aw': 0, 'al': 0, 'exp': 0, 'pf': 0}
        wins = sub[sub['return'] > 0]
        losses = sub[sub['return'] <= 0]
        pw = len(wins) / n
        pl = len(losses) / n
        aw = wins['return'].mean() if len(wins) > 0 else 0
        al = abs(losses['return'].mean()) if len(losses) > 0 else 0
        pf = (wins['return'].sum() / abs(losses['return'].sum())) if abs(losses['return'].sum()) > 0 else np.nan
        exp = (pw * aw) - (pl * al)
        return {'n': n, 'wr': pw*100, 'aw': aw*100, 'al': al*100, 'exp': exp*100, 'pf': pf}

    print("==========================================================================================")
    print("                 【XNLH 不同行情状态 (Market Regime) 下交易期望分析】")
    print("==========================================================================================")

    trend_high = df[df['trend_strength'] >= 1.5]
    trend_mid = df[(df['trend_strength'] >= 0.8) & (df['trend_strength'] < 1.5)]
    trend_low = df[df['trend_strength'] < 0.8]

    for label, sub in [("强趋势行情 (Strength >= 1.5 ATR)", trend_high), ("温和趋势行情 (0.8 <= Strength < 1.5)", trend_mid), ("窄幅震荡/锯齿行情 (Strength < 0.8 ATR)", trend_low)]:
        r = calc_stats(sub)
        print(f"  {label:<35}: 笔数={r['n']:<4} | 胜率={r['wr']:<5.1f}% | 单笔期望 E(X)=+{r['exp']:<5.2f}% | PF={r['pf']:<5.2f} | 均盈=+{r['aw']:<5.2f}% | 均亏=-{r['al']:.2f}%")

if __name__ == '__main__':
    run_regime_analysis()
