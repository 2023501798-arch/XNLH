"""
盘口做多因子批量 IC 测试
========================
从 IC Report + ob_signals.py 里筛出所有可能做多的信号，
一次性跑 IC + 方向验证 + 信号频率。
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant/backtest')
import ob_signals
ob_signals.DB_PATH = '/opt/xnlh/data/orderbook.db'

from ob_signals import load_orderbook, split_by_symbol
import pandas as pd
import numpy as np
from scipy import stats

df = load_orderbook()
coins = split_by_symbol(df)
print(f'Data: {len(df)} rows, {df["symbol"].nunique()} symbols\n')

# Define all candidate long signals
def compute_long_signals(df_sym):
    """Compute all candidate long signals from orderbook data."""
    sigs = pd.DataFrame(index=df_sym.index)

    imb = df_sym['imbalance'].astype(float)
    bid = df_sym['bid_wall_20'].astype(float)
    ask = df_sym['ask_wall_20'].astype(float)
    spread = df_sym['spread'].astype(float)

    # === From IC Report (positive IC = predict UP) ===
    sigs['imb_positive'] = (imb > 0.3).astype(int)          # 买压>卖压
    sigs['imb_strong'] = (imb > 0.5).astype(int)            # 强买压
    sigs['imb_extreme'] = (imb > 0.7).astype(int)           # 极端买压
    sigs['depth_surge_bid'] = (bid / (bid.rolling(30, min_periods=5).mean() + 1e-10) > 2.0).astype(int)  # 买盘暴增
    sigs['depth_vanish_ask'] = (ask / (ask.rolling(30, min_periods=5).mean() + 1e-10) < 0.5).astype(int) # 卖盘撤退
    sigs['imb_persist5'] = (np.sign(imb).rolling(5).mean() > 0.5).astype(int)  # 连续买压
    sigs['depth_build_bid'] = ((bid.diff(1) > 0).rolling(5).sum() >= 4).astype(int)  # 买盘持续增加

    # === From ob_signals.py (untested for long) ===
    sigs['wall_long'] = (bid > ask * 1.5).astype(int)       # 买墙>卖墙1.5x
    sigs['wall_long_strong'] = (bid > ask * 2.0).astype(int) # 买墙>卖墙2x
    sigs['spread_narrow'] = (spread < spread.quantile(0.2)).astype(int)  # spread低位

    # === Combined signals ===
    sigs['surge_vanish'] = ((sigs['depth_surge_bid'] == 1) | (sigs['depth_vanish_ask'] == 1)).astype(int)  # 买暴增OR卖撤退
    sigs['imb_wall'] = ((imb > 0.3) & (bid > ask * 1.2)).astype(int)  # 买压+买墙
    sigs['persist_surge'] = ((sigs['imb_persist5'] == 1) & (sigs['depth_surge_bid'] == 1)).astype(int)  # 持续+暴增

    return sigs


horizons = {'10s': 1, '30s': 3, '1min': 6}

print('=' * 80)
print('  盘口做多因子批量 IC 测试')
print('=' * 80)

# === Per-signal IC across all symbols ===
print(f'\n{"Signal":22s} {"10s IC":>8s} {"30s IC":>8s} {"1min IC":>8s} {"Freq%":>7s} {"Dir30s":>8s}')
print('-' * 65)

# Get signal names from first symbol
first_sym = list(coins.keys())[0]
first_sigs = compute_long_signals(coins[first_sym])
signal_names = list(first_sigs.columns)

for sig_name in signal_names:
    ic_results = {}
    freq_total = 0
    count_total = 0
    surge_rets_30s = []
    no_surge_rets_30s = []

    for sym, df_sym in coins.items():
        if len(df_sym) < 100:
            continue
        sigs = compute_long_signals(df_sym)
        sig = sigs[sig_name]

        freq_total += sig.sum()
        count_total += len(sig)

        for label, fwd_rows in horizons.items():
            fwd_ret = df_sym['last_price'].astype(float).pct_change(fwd_rows).shift(-fwd_rows)
            valid = pd.DataFrame({'fwd': fwd_ret, 'sig': sig}).dropna()
            if len(valid) < 20:
                continue
            ic, pval = stats.spearmanr(valid['sig'], valid['fwd'])
            if not np.isnan(ic):
                if label not in ic_results:
                    ic_results[label] = []
                ic_results[label].append(ic)

        # Direction check (30s)
        fwd_ret_30s = df_sym['last_price'].astype(float).pct_change(3).shift(-3)
        valid = pd.DataFrame({'fwd': fwd_ret_30s, 'sig': sig}).dropna()
        surge_rets_30s.extend(valid[valid['sig'] == 1]['fwd'].tolist())
        no_surge_rets_30s.extend(valid[valid['sig'] == 0]['fwd'].tolist())

    # Aggregate IC
    row = f'  {sig_name:20s}'
    for label in horizons:
        if label in ic_results and ic_results[label]:
            mean_ic = np.mean(ic_results[label])
            sig = '***' if abs(mean_ic) > 0.03 else '**' if abs(mean_ic) > 0.015 else ''
            row += f' {mean_ic:>+6.3f}{sig}'
        else:
            row += f' {"N/A":>9s}'

    freq_pct = freq_total / count_total * 100 if count_total > 0 else 0
    row += f' {freq_pct:>6.1f}%'

    # Direction
    if surge_rets_30s and no_surge_rets_30s:
        surge_avg = np.mean(surge_rets_30s) * 100
        row += f' {surge_avg:>+.3f}%'
    else:
        row += f' {"N/A":>8s}'

    print(row)

# === Top signals detail ===
print(f'\n--- Top 做多信号详情 ---')
print(f'{"Signal":22s} {"30s WR":>7s} {"30s avg":>8s} {"vs no_sig":>10s} {"symbols":>8s}')
print('-' * 60)

for sig_name in signal_names:
    surge_rets = []
    no_surge_rets = []
    sym_count = 0

    for sym, df_sym in coins.items():
        if len(df_sym) < 100:
            continue
        sigs = compute_long_signals(df_sym)
        sig = sigs[sig_name]
        fwd_ret = df_sym['last_price'].astype(float).pct_change(3).shift(-3)
        valid = pd.DataFrame({'fwd': fwd_ret, 'sig': sig}).dropna()
        s = valid[valid['sig'] == 1]['fwd'].tolist()
        if s:
            surge_rets.extend(s)
            no_surge_rets.extend(valid[valid['sig'] == 0]['fwd'].tolist())
            sym_count += 1

    if surge_rets and len(surge_rets) >= 20:
        wr = np.mean([r > 0 for r in surge_rets]) * 100
        avg = np.mean(surge_rets) * 100
        no_avg = np.mean(no_surge_rets) * 100
        diff = avg - no_avg
        if diff > 0:
            print(f'  {sig_name:20s} {wr:>6.0f}% {avg:>+7.4f}% {diff:>+9.4f}% {sym_count:>7d}')
