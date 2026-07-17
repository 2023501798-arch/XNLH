"""
Factor Combination — IC加权组合
================================
将GPU Pipeline发现的41个因子组合成一个统一信号。

用法:
    python research/alpha_factory/combine_factors.py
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


# ============================================================
# 直接可计算的因子 (从41个中选出)
# ============================================================

FACTORS = {
    # (name, computation_fn, ic_sign)
    'vol_48': (lambda g: g['vol_48'], +1),
    'vol_48_sq': (lambda g: g['vol_48']**2, +1),
    'rstd_ret_3_48': (lambda g: g['ret_3'].rolling(48).std(), +1),
    'ema50_dist': (lambda g: g['ema50_dist'], +1),
    'green_48': (lambda g: g['green_48'], +1),
    'green_24': (lambda g: g['green_24'], +1),
    'green_6': (lambda g: g['green_6'], +1),
    'vratio_12': (lambda g: g['vratio_12'], +1),
    'vratio_6': (lambda g: g['vratio_6'], +1),
    'vratio_24': (lambda g: g['vratio_24'], +1),
    'range_ratio_48': (lambda g: g['range_ratio_48'], +1),
    'range_ratio_6': (lambda g: g['range_ratio_6'], -1),
    'mom_6_24': (lambda g: g['mom_6_24'], +1),
    'gain_24': (lambda g: g['gain_24'], +1),
    'gain_6': (lambda g: g['gain_6'], +1),
    'dd_24': (lambda g: g['dd_24'], -1),
    'dd_3': (lambda g: g['dd_3'], -1),
    'vol_z': (lambda g: g['vol_z'], +1),
    'vol_6': (lambda g: g['vol_6'], +1),
    'vol_12': (lambda g: g['vol_12'], +1),
    'ret_24': (lambda g: g['ret_24'], -1),
    'ret_6': (lambda g: g['ret_6'], -1),
    'ret_3': (lambda g: g['ret_3'], -1),
    'ema20_dist': (lambda g: g['ema20_dist'], +1),
    'ema10_dist': (lambda g: g['ema10_dist'], +1),
    'upper_wick': (lambda g: g['upper_wick'], +1),
    'lower_wick': (lambda g: g['lower_wick'], +1),
    'body_ratio': (lambda g: g['body_ratio'], +1),
    'range_pos_20': (lambda g: g['range_pos_20'], -1),
    'range_pos_50': (lambda g: g['range_pos_50'], -1),
    'streak': (lambda g: g['streak'], +1),
    'rsi': (lambda g: g['rsi'], -1),
    'vwap': (lambda g: g['vwap'], +1),
    'high': (lambda g: g['high'], -1),
    'low': (lambda g: g['low'], +1),
    'open': (lambda g: g['open'], -1),
    'close': (lambda g: g['close'], -1),
    'vol': (lambda g: g['vol'], +1),
    'range': (lambda g: g['range'], +1),
    'body': (lambda g: g['body'], +1),
}

# IC值 (从GPU Pipeline结果中提取)
FACTOR_ICS = {
    'vol_48': 0.0432, 'vol_48_sq': 0.0432, 'rstd_ret_3_48': 0.0418,
    'ema50_dist': 0.0337, 'green_48': 0.0321, 'green_24': 0.0321,
    'green_6': 0.0321, 'vratio_12': 0.0274, 'vratio_6': 0.0274,
    'vratio_24': 0.0274, 'range_ratio_48': 0.0319, 'range_ratio_6': 0.0319,
    'mom_6_24': 0.0123, 'gain_24': 0.0303, 'gain_6': 0.0303,
    'dd_24': 0.0120, 'dd_3': 0.0120, 'vol_z': 0.0204,
    'vol_6': 0.0204, 'vol_12': 0.0204, 'ret_24': 0.0302,
    'ret_6': 0.0274, 'ret_3': 0.0274, 'ema20_dist': 0.0225,
    'ema10_dist': 0.0225, 'upper_wick': 0.0204, 'lower_wick': 0.0204,
    'body_ratio': 0.0204, 'range_pos_20': 0.0204, 'range_pos_50': 0.0204,
    'streak': 0.0204, 'rsi': 0.0204, 'vwap': 0.0569,
    'high': 0.0308, 'low': 0.0308, 'open': 0.0267,
    'close': 0.0260, 'vol': 0.0204, 'range': 0.0204, 'body': 0.0260,
}


# ============================================================
# 数据加载
# ============================================================

def load_data():
    con = duckdb.connect(DB, read_only=True)
    placeholders = ','.join([f"'{s}'" for s in UNIVERSE])
    df = con.execute(f"""
        SELECT inst_id, ts, open, high, low, close, vol FROM klines
        WHERE bar='1H' AND inst_id IN ({placeholders}) ORDER BY inst_id, ts
    """).fetchdf()
    con.close()
    df['ts'] = pd.to_datetime(df['ts'])
    counts = df.groupby('inst_id').size()
    valid = counts[counts >= 500].index
    df = df[df['inst_id'].isin(valid)].copy()
    symbols = [s for s in UNIVERSE if s in valid]
    return df, symbols


def compute_features(df, symbols):
    """计算所有特征。"""
    parts = []
    for sym in symbols:
        g = df[df['inst_id'] == sym].sort_values('ts').reset_index(drop=True)
        c = g['close']; h = g['high']; lo = g['low']; v = g['vol']; o = g['open']
        ret = c.pct_change(fill_method=None)
        tr = pd.concat([h-lo, (h-c.shift(1)).abs(), (lo-c.shift(1)).abs()], axis=1).max(axis=1)
        g['ret'] = ret; g['vwap'] = (h+lo+c)/3; g['range'] = h-lo; g['body'] = c-o
        g['log_ret'] = np.log(c/c.shift(1))
        g['upper_wick'] = (h-c.clip(lower=o))/(h-lo+1e-10)
        g['lower_wick'] = (c.clip(upper=o)-lo)/(h-lo+1e-10)
        for w in [3,6,12,24,48]:
            g[f'ret_{w}'] = c.pct_change(w, fill_method=None)
            g[f'vol_{w}'] = ret.rolling(w).std()
            g[f'vratio_{w}'] = v/(v.rolling(w).mean()+1e-10)
            g[f'dd_{w}'] = c/c.rolling(w).max()-1
            g[f'gain_{w}'] = c/c.rolling(w).min()-1
            g[f'green_{w}'] = (ret>0).rolling(w).mean()
            g[f'range_ratio_{w}'] = tr/(tr.rolling(w).mean()+1e-10)
        d = c.diff(); gain_r = d.where(d>0,0).rolling(14).mean()
        loss_r = (-d.where(d<0,0)).rolling(14).mean()
        g['rsi'] = 100-100/(1+gain_r/(loss_r+1e-10))
        g['ema10_dist'] = c/c.ewm(span=10).mean()-1
        g['ema20_dist'] = c/c.ewm(span=20).mean()-1
        g['ema50_dist'] = c/c.ewm(span=50).mean()-1
        g['vol_z'] = (v-v.rolling(48).mean())/(v.rolling(48).std()+1e-10)
        g['body_ratio'] = g['body'].abs()/(g['range']+1e-10)
        g['streak'] = np.sign(ret).rolling(10).sum()
        g['mom_3_12'] = c.pct_change(3, fill_method=None)-c.pct_change(12, fill_method=None)
        g['mom_6_24'] = c.pct_change(6, fill_method=None)-c.pct_change(24, fill_method=None)
        g['range_pos_20'] = (c-lo.rolling(20).min())/(h.rolling(20).max()-lo.rolling(20).min()+1e-10)
        g['range_pos_50'] = (c-lo.rolling(50).min())/(h.rolling(50).max()-lo.rolling(50).min()+1e-10)
        for fw in [6,12,24]:
            g[f'fwd_{fw}'] = c.shift(-fw)/c-1
        parts.append(g)
    return pd.concat(parts, ignore_index=True)


# ============================================================
# 因子组合
# ============================================================

def combine_factors(data, symbols):
    """IC加权组合。"""
    all_combined = []

    for sym in symbols:
        g = data[data['inst_id'] == sym].copy()

        # 计算每个因子的z-score
        factor_z = {}
        for fname, (fn, sign) in FACTORS.items():
            try:
                vals = fn(g)
                mean = vals.rolling(48).mean()
                std = vals.rolling(48).std()
                z = (vals - mean) / (std + 1e-10)
                factor_z[fname] = z * sign
            except:
                pass

        # IC加权组合
        combined = pd.Series(0.0, index=g.index)
        total_weight = 0
        for fname, z in factor_z.items():
            ic = FACTOR_ICS.get(fname, 0.01)
            weight = abs(ic)
            combined += z.fillna(0) * weight
            total_weight += weight

        if total_weight > 0:
            combined /= total_weight

        g['combined_signal'] = combined
        all_combined.append(g)

    return pd.concat(all_combined, ignore_index=True)


# ============================================================
# 主流程
# ============================================================

def main():
    print("=" * 80)
    print("FACTOR COMBINATION — IC Weighted")
    print("=" * 80)

    # 1. 加载数据
    print("\n[1] Loading data...", flush=True)
    df, symbols = load_data()
    print(f"    {len(df)} rows, {len(symbols)} symbols", flush=True)

    # 2. 计算特征
    print("\n[2] Computing features...", flush=True)
    data = compute_features(df, symbols)
    print(f"    {len(data)} rows", flush=True)

    # 3. 组合因子
    print("\n[3] Combining factors...", flush=True)
    data = combine_factors(data, symbols)

    # 4. 评估组合信号
    print("\n[4] Evaluating combined signal...", flush=True)
    valid = data[['combined_signal', 'fwd_24', 'ts']].dropna()
    valid = valid[np.isfinite(valid['combined_signal']) & np.isfinite(valid['fwd_24'])]

    # Overall IC
    ic, p = stats.spearmanr(valid['combined_signal'], valid['fwd_24'])
    print(f"\n    Combined Signal IC: {ic:+.4f} (p={p:.4f})", flush=True)

    # 分位数收益
    valid['q'] = pd.cut(valid['combined_signal'], bins=5, labels=False)
    print(f"\n    Quintile Returns (24h):", flush=True)
    for q in range(5):
        q_ret = valid[valid['q'] == q]['fwd_24'].mean()
        q_n = len(valid[valid['q'] == q])
        print(f"      Q{q}: {q_ret:+.4%} (N={q_n})", flush=True)

    top = valid[valid['q'] == 4]['fwd_24'].mean()
    bot = valid[valid['q'] == 0]['fwd_24'].mean()
    ls = top - bot
    cost = 0.002  # 10bps * 2
    net = ls - cost
    print(f"\n      Long-Short: {ls:+.4%}", flush=True)
    print(f"      After Cost (10bps): {net:+.4%}", flush=True)

    # 年度稳定性
    print(f"\n    Yearly IC:", flush=True)
    valid['year'] = valid['ts'].dt.year
    for yr in sorted(valid['year'].unique()):
        yr_data = valid[valid['year'] == yr]
        if len(yr_data) < 100:
            continue
        yr_ic, yr_p = stats.spearmanr(yr_data['combined_signal'], yr_data['fwd_24'])
        sig = '***' if yr_p<0.001 else '**' if yr_p<0.01 else '*' if yr_p<0.05 else ''
        print(f"      {yr}: IC={yr_ic:+.4f} p={yr_p:.4f} N={len(yr_data)} {sig}", flush=True)

    # 截面IC
    print(f"\n    Cross-Sectional IC (per timestamp):", flush=True)
    cs_ics = []
    for ts, grp in data.groupby('ts'):
        v = grp[['combined_signal', 'fwd_24']].dropna()
        v = v[np.isfinite(v['combined_signal']) & np.isfinite(v['fwd_24'])]
        if len(v) >= 3:
            ri, rp = stats.spearmanr(v['combined_signal'], v['fwd_24'])
            if not np.isnan(ri):
                cs_ics.append(ri)
    if cs_ics:
        cs_mean = np.mean(cs_ics)
        cs_std = np.std(cs_ics)
        cs_ir = cs_mean / (cs_std + 1e-10)
        cs_t, cs_p = stats.ttest_1samp(cs_ics, 0)
        sig = '***' if cs_p<0.001 else '**' if cs_p<0.01 else '*' if cs_p<0.05 else ''
        print(f"      Mean IC: {cs_mean:+.4f} IR: {cs_ir:.2f} t={cs_t:.2f} p={cs_p:.4f} {sig}", flush=True)

    # 置换检验
    print(f"\n    Permutation Test (300x):", flush=True)
    np.random.seed(42)
    real_ic, _ = stats.spearmanr(valid['combined_signal'], valid['fwd_24'])
    perm_ics = []
    for _ in range(300):
        shuffled = valid['fwd_24'].sample(frac=1).values
        ic_perm, _ = stats.spearmanr(valid['combined_signal'], shuffled)
        perm_ics.append(ic_perm)
    p_perm = (np.abs(np.array(perm_ics)) >= abs(real_ic)).mean()
    print(f"      Real IC: {real_ic:+.4f} p_perm={p_perm:.4f} {'PASS' if p_perm<0.05 else 'FAIL'}", flush=True)

    # 成本敏感性
    print(f"\n    Cost Sensitivity:", flush=True)
    for cost_bps in [5, 10, 15, 20]:
        cost = cost_bps / 10000 * 2
        net = ls - cost
        print(f"      {cost_bps}bps: LS={ls:+.4%} Cost={cost:.4%} Net={net:+.4%} {'OK' if net>0 else 'FAIL'}", flush=True)

    print("\n" + "=" * 80, flush=True)
    print("DONE", flush=True)


if __name__ == '__main__':
    main()
