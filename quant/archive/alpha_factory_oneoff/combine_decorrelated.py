"""
Decorrelated Factor Combination
================================
先去相关，再IC加权组合。
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import duckdb, pandas as pd, numpy as np
from scipy import stats

DB = 'D:/XNLH/data/market_data_server.duckdb'
UNIVERSE = ['BTC-USDT-SWAP','ETH-USDT-SWAP','SOL-USDT-SWAP','HYPE-USDT-SWAP','ZEC-USDT-SWAP',
            'MU-USDT-SWAP','SKHYNIX-USDT-SWAP','SNDK-USDT-SWAP','SOXL-USDT-SWAP','SPCX-USDT-SWAP','XAU-USDT-SWAP']

# 代表性因子 (每个类别选1个，避免重复)
FACTORS = {
    'vol_48': (lambda g: g['vol_48'], +0.0432),
    'ret_6': (lambda g: g['ret_6'], -0.0274),
    'ret_24': (lambda g: g['ret_24'], -0.0302),
    'vratio_12': (lambda g: g['vratio_12'], +0.0274),
    'ema50_dist': (lambda g: g['ema50_dist'], +0.0337),
    'green_48': (lambda g: g['green_48'], +0.0321),
    'range_pos_50': (lambda g: g['range_pos_50'], -0.0204),
    'dd_24': (lambda g: g['dd_24'], -0.0120),
    'mom_6_24': (lambda g: g['mom_6_24'], +0.0123),
    'vol_z': (lambda g: g['vol_z'], +0.0204),
}

# 加载
print('Loading...', flush=True)
con = duckdb.connect(DB, read_only=True)
placeholders = ','.join([f"'{s}'" for s in UNIVERSE])
df = con.execute(f"SELECT inst_id, ts, open, high, low, close, vol FROM klines WHERE bar='1H' AND inst_id IN ({placeholders}) ORDER BY inst_id, ts").fetchdf()
con.close()
df['ts'] = pd.to_datetime(df['ts'])
counts = df.groupby('inst_id').size()
valid_syms = counts[counts >= 500].index
df = df[df['inst_id'].isin(valid_syms)].copy()
symbols = [s for s in UNIVERSE if s in valid_syms]
print(f'{len(df)} rows, {len(symbols)} symbols', flush=True)

# 计算特征
parts = []
for sym in symbols:
    g = df[df['inst_id'] == sym].sort_values('ts').reset_index(drop=True)
    c = g['close']; h = g['high']; lo = g['low']; v = g['vol']; o = g['open']
    ret = c.pct_change(fill_method=None)
    tr = pd.concat([h-lo, (h-c.shift(1)).abs(), (lo-c.shift(1)).abs()], axis=1).max(axis=1)
    for w in [3,6,12,24,48]:
        g[f'ret_{w}'] = c.pct_change(w, fill_method=None)
        g[f'vol_{w}'] = ret.rolling(w).std()
        g[f'vratio_{w}'] = v/(v.rolling(w).mean()+1e-10)
        g[f'dd_{w}'] = c/c.rolling(w).max()-1
        g[f'gain_{w}'] = c/c.rolling(w).min()-1
        g[f'green_{w}'] = (ret>0).rolling(w).mean()
        g[f'range_ratio_{w}'] = tr/(tr.rolling(w).mean()+1e-10)
    g['ema50_dist'] = c/c.ewm(span=50).mean()-1
    g['vol_z'] = (v-v.rolling(48).mean())/(v.rolling(48).std()+1e-10)
    g['mom_6_24'] = c.pct_change(6, fill_method=None)-c.pct_change(24, fill_method=None)
    g['range_pos_50'] = (c-lo.rolling(50).min())/(h.rolling(50).max()-lo.rolling(50).min()+1e-10)
    for fw in [6,12,24]:
        g[f'fwd_{fw}'] = c.shift(-fw)/c-1
    parts.append(g)
data = pd.concat(parts, ignore_index=True)

# 相关性矩阵
print('\nCorrelation Matrix:', flush=True)
factor_vals = {}
for fname, (fn, ic) in FACTORS.items():
    vals = []
    for sym in symbols[:3]:  # 只用3个币算相关性，节省时间
        g = data[data['inst_id'] == sym]
        v = fn(g).dropna()
        vals.extend(v.values[:20000])
    factor_vals[fname] = pd.Series(vals[:20000])

corr_df = pd.DataFrame(factor_vals).corr()
print(f"{'':>15}", end='')
for f in FACTORS:
    print(f'{f[:8]:>9}', end='')
print()
for f1 in FACTORS:
    print(f'{f1:>15}', end='')
    for f2 in FACTORS:
        c = corr_df.loc[f1, f2]
        print(f'{c:>9.2f}', end='')
    print()

# 贪心选择低相关因子
selected = []
remaining = list(FACTORS.keys())
remaining.sort(key=lambda f: abs(FACTORS[f][1]), reverse=True)

for f in remaining:
    if not selected:
        selected.append(f)
        continue
    max_corr = max(abs(corr_df.loc[f, s]) for s in selected)
    if max_corr < 0.5:
        selected.append(f)

print(f'\nSelected {len(selected)} uncorrelated factors:', flush=True)
for f in selected:
    print(f'  {f}: IC={FACTORS[f][1]:+.4f}', flush=True)

# IC加权组合
print('\nCombining...', flush=True)
all_combined = []
for sym in symbols:
    g = data[data['inst_id'] == sym].copy()
    combined = pd.Series(0.0, index=g.index)
    total_weight = 0
    for fname in selected:
        fn, ic = FACTORS[fname]
        vals = fn(g)
        mean = vals.rolling(48).mean()
        std = vals.rolling(48).std()
        z = (vals - mean) / (std + 1e-10)
        weight = abs(ic)
        sign = 1 if ic > 0 else -1
        combined += z.fillna(0) * weight * sign
        total_weight += weight
    combined /= total_weight
    g['combined'] = combined
    all_combined.append(g)
data = pd.concat(all_combined, ignore_index=True)

# 评估
print('\n' + '='*60, flush=True)
print('COMBINED SIGNAL (Decorrelated)', flush=True)
print('='*60, flush=True)

valid = data[['combined', 'fwd_24', 'ts']].dropna()
valid = valid[np.isfinite(valid['combined']) & np.isfinite(valid['fwd_24'])]

ic, p = stats.spearmanr(valid['combined'], valid['fwd_24'])
print(f'\nIC: {ic:+.4f} (p={p:.4f})', flush=True)

valid['q'] = pd.cut(valid['combined'], bins=5, labels=False)
print(f'\nQuintile Returns:', flush=True)
for q in range(5):
    q_ret = valid[valid['q'] == q]['fwd_24'].mean()
    q_n = len(valid[valid['q'] == q])
    print(f'  Q{q}: {q_ret:+.4%} (N={q_n})', flush=True)

ls = valid[valid['q'] == 4]['fwd_24'].mean() - valid[valid['q'] == 0]['fwd_24'].mean()
print(f'\nLong-Short: {ls:+.4%}', flush=True)

for cost_bps in [5, 10, 15, 20]:
    cost = cost_bps / 10000 * 2
    net = ls - cost
    print(f'  {cost_bps}bps: Net={net:+.4%} {"OK" if net>0 else "FAIL"}', flush=True)

# 年度
print(f'\nYearly IC:', flush=True)
valid['year'] = valid['ts'].dt.year
for yr in sorted(valid['year'].unique()):
    yr_data = valid[valid['year'] == yr]
    if len(yr_data) < 100: continue
    yr_ic, yr_p = stats.spearmanr(yr_data['combined'], yr_data['fwd_24'])
    sig = '***' if yr_p<0.001 else '**' if yr_p<0.01 else '*' if yr_p<0.05 else ''
    print(f'  {yr}: IC={yr_ic:+.4f} p={yr_p:.4f} {sig}', flush=True)

# 截面
print(f'\nCross-Sectional IC:', flush=True)
cs_ics = []
for ts, grp in data.groupby('ts'):
    v = grp[['combined', 'fwd_24']].dropna()
    v = v[np.isfinite(v['combined']) & np.isfinite(v['fwd_24'])]
    if len(v) >= 3:
        ri, rp = stats.spearmanr(v['combined'], v['fwd_24'])
        if not np.isnan(ri): cs_ics.append(ri)
if cs_ics:
    cs_mean = np.mean(cs_ics)
    cs_t, cs_p = stats.ttest_1samp(cs_ics, 0)
    sig = '***' if cs_p<0.001 else '**' if cs_p<0.01 else '*' if cs_p<0.05 else ''
    print(f'  Mean: {cs_mean:+.4f} t={cs_t:.2f} p={cs_p:.4f} {sig}', flush=True)

# 置换
print(f'\nPermutation Test:', flush=True)
np.random.seed(42)
real_ic, _ = stats.spearmanr(valid['combined'], valid['fwd_24'])
perm_ics = [stats.spearmanr(valid['combined'], valid['fwd_24'].sample(frac=1).values)[0] for _ in range(300)]
p_perm = (np.abs(np.array(perm_ics)) >= abs(real_ic)).mean()
print(f'  p_perm={p_perm:.4f} {"PASS" if p_perm<0.05 else "FAIL"}', flush=True)

print('\nDONE', flush=True)
