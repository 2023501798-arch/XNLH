"""
Combine SOL Funding + Small Cap OHLCV
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3
import duckdb
import pandas as pd
import numpy as np
from scipy import stats
from backtest.engine import SLTPEngine

ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.03, take_profit=0.10,
    pos_size=0.30, fee=0.0002, slippage=0.0005,
    max_hold=48, bars_per_year=2190, leverage=1.0,
)

con = duckdb.connect('D:/XNLH/data/market_data_server.duckdb', read_only=True)

def load_1h(sym):
    df = con.execute(f"SELECT ts, open, high, low, close, vol FROM klines WHERE bar='1H' AND inst_id='{sym}' ORDER BY ts").fetchdf()
    df['ts'] = pd.to_datetime(df['ts'])
    return df

sol = load_1h('SOL-USDT-SWAP')
sndk = load_1h('SNDK-USDT-SWAP')
mu = load_1h('MU-USDT-SWAP')
con.close()

# SOL funding
conn = sqlite3.connect('D:/XNLH/data/funding_binance.db')
fund = pd.read_sql("SELECT ts, rate FROM funding_rate WHERE inst_id='SOL-USDT-SWAP' ORDER BY ts", conn)
conn.close()
fund['ts'] = pd.to_datetime(fund['ts'], format='ISO8601')

# SOL funding_z_48h signal
sol_df = sol.set_index('ts').copy()
fund_1h = fund.set_index('ts')['rate'].resample('1h').ffill()
sol_df['funding'] = fund_1h.reindex(sol_df.index, method='ffill')
f = sol_df['funding'].values
fmean = pd.Series(f).rolling(48).mean().values
fstd = pd.Series(f).rolling(48).std().values
fng_z = (f - fmean) / (fstd + 1e-10)
sol_sig = np.zeros(len(sol_df))
valid_mask = np.isfinite(fng_z) & np.isfinite(sol_df['close'].pct_change(24).values)
ic, _ = stats.spearmanr(fng_z[valid_mask], sol_df['close'].pct_change(24).values[valid_mask])
print(f'SOL funding_z_48h IC: {ic:+.4f}')
if ic > 0:
    sol_sig[fng_z > 1] = 1
    sol_sig[fng_z < -1] = -1
else:
    sol_sig[fng_z > 1] = -1
    sol_sig[fng_z < -1] = 1

# OHLCV factor signal
def compute_signal(df, factor_name):
    c = df['close'].values.astype(np.float64)
    h = df['high'].values.astype(np.float64)
    lo = df['low'].values.astype(np.float64)
    o = df['open'].values.astype(np.float64)
    body = c - o
    range_ = h - lo
    body_ratio = np.abs(body) / (range_ + 1e-10)
    ret = np.zeros(len(c))
    ret[1:] = c[1:] / c[:-1] - 1

    if factor_name == 'rstd_body_ratio_48':
        factor = pd.Series(body_ratio).rolling(48).std().values
    elif factor_name == 'rank_rstd_rsi_48':
        d = np.diff(c, prepend=c[0])
        gain = np.maximum(d, 0)
        loss = np.maximum(-d, 0)
        rsi = 100 - 100 / (1 + pd.Series(gain).rolling(14).mean().values / (pd.Series(loss).rolling(14).mean().values + 1e-10))
        factor = pd.Series(pd.Series(rsi).rolling(48).std().values).rank(pct=True).values
    else:
        return None

    fwd = np.full(len(c), np.nan)
    fwd[:-24] = c[24:] / c[:-24] - 1
    mask = np.isfinite(factor) & np.isfinite(fwd)
    if mask.sum() < 200:
        return None

    valid = factor[np.isfinite(factor)]
    low = np.percentile(valid, 20)
    high = np.percentile(valid, 80)
    sig = np.zeros(len(factor))

    ic, _ = stats.spearmanr(factor[mask], fwd[mask])
    if ic > 0:
        sig[factor >= high] = 1
        sig[factor <= low] = -1
    else:
        sig[factor >= high] = -1
        sig[factor <= low] = 1
    return sig

# Individual backtests
print('\n=== Individual Backtests ===')
all_equities = {}

for sym_name, sym_df, sym_sig in [('SOL_funding', sol, sol_sig)]:
    bt_df = sym_df[['open', 'high', 'low', 'close']].copy()
    bt_df.index = pd.to_datetime(sym_df['ts'])
    sig_series = pd.Series(sym_sig, index=bt_df.index)
    engine = SLTPEngine(**ENGINE_PARAMS)
    stats_dict, trades, equity = engine.run(bt_df, sig_series)
    print(f'  {sym_name:<30} PF={stats_dict["PF"]:.2f} Sharpe={stats_dict["Sharpe"]:.2f} MDD={stats_dict["MDD%"]:.1f}% AnnRet={stats_dict["AnnRet%"]:.1f}% Trades={stats_dict["Trades"]}')
    all_equities[sym_name] = equity.values

for sym_name, sym_df in [('SNDK', sndk), ('MU', mu)]:
    for factor_name in ['rstd_body_ratio_48', 'rank_rstd_rsi_48']:
        sig = compute_signal(sym_df, factor_name)
        if sig is None:
            continue
        bt_df = sym_df[['open', 'high', 'low', 'close']].copy()
        bt_df.index = pd.to_datetime(sym_df['ts'])
        sig_series = pd.Series(sig, index=bt_df.index)
        engine = SLTPEngine(**ENGINE_PARAMS)
        stats_dict, trades, equity = engine.run(bt_df, sig_series)
        key = f'{sym_name}_{factor_name}'
        print(f'  {key:<30} PF={stats_dict["PF"]:.2f} Sharpe={stats_dict["Sharpe"]:.2f} MDD={stats_dict["MDD%"]:.1f}% AnnRet={stats_dict["AnnRet%"]:.1f}% Trades={stats_dict["Trades"]}')
        all_equities[key] = equity.values

# Signal correlation
print('\n=== Signal Correlation ===')
min_len = min(len(e) for e in all_equities.values())
for k1 in all_equities:
    for k2 in all_equities:
        if k1 < k2:
            r1 = pd.Series(all_equities[k1][:min_len]).pct_change().fillna(0).values
            r2 = pd.Series(all_equities[k2][:min_len]).pct_change().fillna(0).values
            corr = np.corrcoef(r1, r2)[0, 1]
            print(f'  {k1} <-> {k2}: {corr:.3f}')

# Combined portfolio (equal weight)
print('\n=== Combined Portfolio ===')
for combo_name, keys in [
    ('SOL_fund + SNDK', ['SOL_funding', 'SNDK_rstd_body_ratio_48']),
    ('SOL_fund + MU', ['SOL_funding', 'MU_rstd_body_ratio_48']),
    ('SOL_fund + SNDK + MU', ['SOL_funding', 'SNDK_rstd_body_ratio_48', 'MU_rstd_body_ratio_48']),
]:
    available = [k for k in keys if k in all_equities]
    if len(available) < 2:
        # Try alternative keys
        alt_keys = []
        for k in keys:
            for ak in all_equities:
                if k.split('_')[0] in ak:
                    alt_keys.append(ak)
                    break
        available = alt_keys

    if len(available) < 2:
        print(f'  {combo_name}: insufficient data')
        continue

    min_len = min(len(all_equities[k]) for k in available)
    combined = np.ones(min_len)
    for k in available:
        eq = all_equities[k][:min_len]
        eq_norm = eq / eq[0]  # normalize to 1
        combined += (eq_norm - 1) / len(available)

    total_ret = combined[-1] - 1
    eq = pd.Series(combined)
    mdd = (eq / eq.cummax() - 1).min()
    log_rets = np.log(eq / eq.shift(1)).dropna()
    vol = log_rets.std() * np.sqrt(2190)
    ann_ret = (1 + total_ret) ** (2190 / min_len) - 1
    sharpe = (ann_ret - 0.02) / vol if vol > 0 else 0

    print(f'  {combo_name}:')
    print(f'    Total={total_ret*100:+.1f}% AnnRet={ann_ret*100:.1f}% MDD={mdd*100:.1f}% Sharpe={sharpe:.2f}')
    for k in available:
        eq_k = all_equities[k][:min_len]
        print(f'    {k}: {(eq_k[-1]/eq_k[0]-1)*100:+.1f}%')
