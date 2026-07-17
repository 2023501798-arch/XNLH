"""
Protocol v2 — Walk-Forward Validation
=======================================
Split 2-second data into train/test halves.
Test imbalance and spread signals with proper out-of-sample validation.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np
from scipy import stats
from datetime import datetime

DB_PATH = 'D:/XNLH/data/market_data_server.duckdb'


def load_orderbook(symbol='BTC/USDT:USDT'):
    import duckdb
    con = duckdb.connect(DB_PATH, read_only=True)
    df = con.execute(
        "SELECT timestamp, last_price, imbalance, spread, bid_wall_20, ask_wall_20, buy_ratio "
        "FROM ob_snapshots WHERE symbol='" + symbol + "' ORDER BY timestamp"
    ).fetchdf()
    con.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    return df


def compute_features(df):
    df = df.copy()
    df['spread_bps'] = df['spread'] / (df['last_price'] + 1e-10) * 10000
    df['imb_z'] = (df['imbalance'] - df['imbalance'].rolling(100).mean()) / (df['imbalance'].rolling(100).std() + 1e-10)
    df['depth_ratio'] = df['bid_wall_20'] / (df['ask_wall_20'] + 1e-10)
    df['imb_ema3'] = df['imbalance'].ewm(span=3).mean()
    return df


def backtest(df, signal_mask, hold_seconds=60, trailing_stop=0.005, hard_stop=0.01,
             pos_pct=0.1, leverage=2.0):
    cap = 1.0
    pos = None
    trades = []
    fee = 0.001
    prices = df['last_price'].values
    timestamps = df['timestamp'].values

    for i in range(len(df)):
        price = prices[i]
        t = timestamps[i]

        if pos:
            ret = price / pos['entry'] - 1
            elapsed = (t - pos['time']).astype('timedelta64[s]').astype(int)
            peak = max(pos.get('peak', pos['entry']), price)
            pos['peak'] = peak
            dd = price / peak - 1

            ex = None
            if ret <= -hard_stop:
                ex = 'hard_stop'
            elif ret > 0 and dd <= -trailing_stop:
                ex = 'trailing_stop'
            elif elapsed >= hold_seconds:
                ex = 'time_exit'

            if ex:
                pnl = pos['size'] * ret * (1 - fee)
                cap += pos['size'] + pnl
                trades.append({'ret': ret, 'reason': ex, 'elapsed': elapsed})
                pos = None

        if signal_mask.iloc[i] and pos is None:
            size = cap * pos_pct * leverage
            if size > 0.01:
                pos = {'entry': price, 'time': t, 'size': size, 'peak': price}
                cap -= size

    if pos:
        price = prices[-1]
        ret = price / pos['entry'] - 1
        cap += pos['size'] + pos['size'] * ret * (1 - fee)
        trades.append({'ret': ret, 'reason': 'end', 'elapsed': 0})

    return trades, cap


def evaluate(trades, final_cap):
    if not trades:
        return None
    wins = sum(1 for t in trades if t['ret'] > 0)
    wr = wins / len(trades) * 100
    avg = np.mean([t['ret'] for t in trades]) * 100
    pf_num = sum(t['ret'] for t in trades if t['ret'] > 0)
    pf_den = abs(sum(t['ret'] for t in trades if t['ret'] < 0))
    pf = pf_num / pf_den if pf_den > 0 else float('inf')
    ret = (final_cap - 1) * 100

    eq = [1.0]
    for t in trades:
        eq.append(eq[-1] * (1 + t['ret'] - 0.001))
    peak = max(eq)
    mdd = (min(eq) / peak - 1) * 100

    return {
        'trades': len(trades), 'wr': wr, 'avg': avg, 'pf': pf,
        'ret': ret, 'mdd': mdd,
        'wins': wins, 'losses': len(trades) - wins,
    }


def run():
    print('=' * 70)
    print('  Protocol v2 — Walk-Forward Validation (2s data)')
    print('=' * 70)

    df = load_orderbook()
    df = compute_features(df)

    # Identify dense (2-second) vs sparse regions
    df['gap'] = df['timestamp'].diff().dt.total_seconds()
    dense_mask = df['gap'] < 10  # 2-second data has gaps < 10s
    dense = df[dense_mask].copy()
    print(f'  Total rows: {len(df)}')
    print(f'  Dense rows (<10s gap): {len(dense)}')
    print(f'  Dense range: {dense["timestamp"].min()} -> {dense["timestamp"].max()}')

    # Split dense data into train (first 60%) and test (last 40%)
    split_idx = int(len(dense) * 0.6)
    train = dense.iloc[:split_idx].copy()
    test = dense.iloc[split_idx:].copy()
    print(f'  Train: {len(train)} rows ({train["timestamp"].min()} -> {train["timestamp"].max()})')
    print(f'  Test:  {len(test)} rows ({test["timestamp"].min()} -> {test["timestamp"].max()})')

    median_spread = train['spread_bps'].median()

    # Define signals
    signals = {
        'IMB>0.3': lambda df: df['imbalance'] > 0.3,
        'IMB>0.5': lambda df: df['imbalance'] > 0.5,
        'IMB_Z>2': lambda df: df['imb_z'] > 2.0,
        'SPREAD>med': lambda df: df['spread_bps'] > median_spread,
        'IMB>0.3+SPREAD': lambda df: (df['imbalance'] > 0.3) & (df['spread_bps'] > median_spread),
    }

    # Configs
    configs = [
        {'hold': 60, 'ts': 0.005, 'hs': 0.01, 'label': '1min'},
        {'hold': 300, 'ts': 0.008, 'hs': 0.015, 'label': '5min'},
    ]

    print(f'\n  {"="*65}')
    print(f'  TRAIN SET')
    print(f'  {"="*65}')
    print(f'  {"Signal":<20} {"Hold":>5} {"Trades":>7} {"WR%":>6} {"AvgRet":>8} {"PF":>6} {"Return":>8}')
    print(f'  {"-"*65}')

    for cfg in configs:
        for name, sig_func in signals.items():
            mask = sig_func(train)
            trades, final = backtest(train, mask, hold_seconds=cfg['hold'],
                                     trailing_stop=cfg['ts'], hard_stop=cfg['hs'])
            r = evaluate(trades, final)
            if r:
                print(f'  {name:<20} {cfg["label"]:>5} {r["trades"]:>7} {r["wr"]:>5.1f}% {r["avg"]:>+7.3f}% {r["pf"]:>5.2f} {r["ret"]:>+7.1f}%')

    print(f'\n  {"="*65}')
    print(f'  TEST SET (out-of-sample)')
    print(f'  {"="*65}')
    print(f'  {"Signal":<20} {"Hold":>5} {"Trades":>7} {"WR%":>6} {"AvgRet":>8} {"PF":>6} {"Return":>8}')
    print(f'  {"-"*65}')

    for cfg in configs:
        for name, sig_func in signals.items():
            mask = sig_func(test)
            trades, final = backtest(test, mask, hold_seconds=cfg['hold'],
                                     trailing_stop=cfg['ts'], hard_stop=cfg['hs'])
            r = evaluate(trades, final)
            if r:
                print(f'  {name:<20} {cfg["label"]:>5} {r["trades"]:>7} {r["wr"]:>5.1f}% {r["avg"]:>+7.3f}% {r["pf"]:>5.2f} {r["ret"]:>+7.1f}%')

    # Statistical test: is the signal predictive?
    print(f'\n  {"="*65}')
    print(f'  STATISTICAL TEST (full dense data)')
    print(f'  {"="*65}')

    for name, sig_func in signals.items():
        mask = sig_func(dense)
        fwd = dense['last_price'].pct_change(1).shift(-1)
        valid = pd.DataFrame({'sig': mask.astype(int), 'fwd': fwd}).dropna()
        if len(valid) < 20:
            continue
        ic, p = stats.spearmanr(valid['sig'], valid['fwd'])
        sig_ret = valid.loc[valid['sig'] == 1, 'fwd']
        nonsig_ret = valid.loc[valid['sig'] == 0, 'fwd']
        t_stat, t_p = stats.ttest_ind(sig_ret, nonsig_ret)
        sig_mark = '***' if p < 0.01 else '**' if p < 0.05 else '*' if p < 0.1 else ''
        print(f'  {name:<20} IC={ic:+.4f}{sig_mark} p={p:.4f} | sig_avg={sig_ret.mean()*100:+.3f}% non_avg={nonsig_ret.mean()*100:+.3f}% | t_p={t_p:.4f}')

    print('\n' + '=' * 70)


if __name__ == '__main__':
    run()
