import sys
import os
import sqlite3
import pandas as pd
import numpy as np

sys.path.insert(0, r'd:\XNLH\quant')
from backtest.engine import SLTPEngine

def run_bootstrap_markov_audit():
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

    # 1. Bootstrap 10,000 Monte Carlo
    returns = df['return'].values
    sample_size = 100
    n_iterations = 10000

    np.random.seed(42)
    boot_exp = []
    boot_pf = []

    for _ in range(n_iterations):
        sample = np.random.choice(returns, size=sample_size, replace=True)
        wins = sample[sample > 0]
        losses = sample[sample <= 0]
        pw = len(wins) / sample_size
        pl = len(losses) / sample_size
        aw = np.mean(wins) if len(wins) > 0 else 0
        al = abs(np.mean(losses)) if len(losses) > 0 else 0
        exp = (pw * aw) - (pl * al)
        pf = (np.sum(wins) / abs(np.sum(losses))) if abs(np.sum(losses)) > 0 else 10.0
        boot_exp.append(exp * 100)
        boot_pf.append(pf)

    boot_exp = np.array(boot_exp)
    boot_pf = np.array(boot_pf)

    prob_positive = (boot_exp > 0).mean() * 100
    p5_exp = np.percentile(boot_exp, 5)
    p50_exp = np.median(boot_exp)
    p95_exp = np.percentile(boot_exp, 95)
    p5_pf = np.percentile(boot_pf, 5)
    p50_pf = np.median(boot_pf)
    p95_pf = np.percentile(boot_pf, 95)

    print("==========================================================================================")
    print("                【Bootstrap 蒙特卡洛 10,000 次抽样 & 马尔可夫转移矩阵报告】")
    print("==========================================================================================")

    print("\n>>> 1. Bootstrap 10,000 次 100 笔随机抽样 Expectancy 分布:")
    print(f"  正期望概率 (E > 0 Probability) : {prob_positive:.2f}%")
    print(f"  P5 悲观 5% 极值                 : E(X) = +{p5_exp:.2f}% | Profit Factor = {p5_pf:.2f}")
    print(f"  P50 中位数状态                 : E(X) = +{p50_exp:.2f}% | Profit Factor = {p50_pf:.2f}")
    print(f"  P95 乐观 5% 极值                 : E(X) = +{p95_exp:.2f}% | Profit Factor = {p95_pf:.2f}")

    # 2. Markov Transition Matrix
    df['is_win'] = df['return'] > 0
    df['prev_is_win'] = df['is_win'].shift(1)
    valid = df.dropna(subset=['prev_is_win'])
    w_after_w = valid[valid['prev_is_win'] == True]['is_win'].mean() * 100
    l_after_w = 100 - w_after_w
    w_after_l = valid[valid['prev_is_win'] == False]['is_win'].mean() * 100
    l_after_l = 100 - w_after_l

    print("\n>>> 2. 交易独立性与马尔可夫 (Markov) 状态转移矩阵:")
    print(f"  P(Win | Win)   [盈利后下一笔继续赢] : {w_after_w:.1f}%")
    print(f"  P(Loss | Win)  [盈利后下一笔变为亏] : {l_after_w:.1f}%")
    print(f"  P(Win | Loss)  [亏损后下一笔反弹赢] : {w_after_l:.1f}%")
    print(f"  P(Loss | Loss) [亏损后下一笔继续亏] : {l_after_l:.1f}%")

if __name__ == '__main__':
    run_bootstrap_markov_audit()
