"""
Multi-Data Resonance — 多数据源共振检测
========================================
检测多个另类数据信号同时出现时的行情。

数据源:
    - Fear & Greed Index (情绪)
    - Funding Rate (BTC/ETH/SOL)
    - 价格动量
    - 波动率
    - 跨资产相关性

用法:
    python research/alpha_factory/multi_resonance.py
"""

import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import urllib.request
import json
import sqlite3
import duckdb
import pandas as pd
import numpy as np
from scipy import stats
from itertools import combinations
from datetime import datetime
from pathlib import Path


# ============================================================
# 数据加载
# ============================================================

def load_fng():
    url = 'https://api.alternative.me/fng/?limit=2000&format=json'
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read())
    fng = pd.DataFrame(data['data'])
    fng['date'] = pd.to_datetime(fng['timestamp'].astype(int), unit='s').dt.date
    fng['value'] = fng['value'].astype(int)
    fng = fng.set_index('date').sort_index()
    return fng


def load_funding():
    conn = sqlite3.connect('D:/XNLH/data/funding_binance.db')
    fund = pd.read_sql('SELECT inst_id, ts, rate FROM funding_rate', conn)
    conn.close()
    fund['ts'] = pd.to_datetime(fund['ts'], format='ISO8601')
    fund['date'] = fund['ts'].dt.date
    return fund


def load_market(symbols):
    con = duckdb.connect('D:/XNLH/data/market_data_server.duckdb', read_only=True)
    market = {}
    for sym in symbols:
        df = con.execute(f"""
            SELECT ts, close, vol FROM klines
            WHERE bar='1D' AND inst_id='{sym}' ORDER BY ts
        """).fetchdf()
        df['ts'] = pd.to_datetime(df['ts'])
        df['date'] = df['ts'].dt.date
        df = df.set_index('date').sort_index()
        market[sym] = df
    con.close()
    return market


# ============================================================
# 主流程
# ============================================================

def run_resonance():
    print("=" * 80)
    print("MULTI-DATA RESONANCE ANALYSIS")
    print("=" * 80)

    symbols = ['BTC-USDT-SWAP', 'ETH-USDT-SWAP']

    # 1. Load data
    print("\n[1] Loading data...")
    fng = load_fng()
    fund = load_funding()
    market = load_market(symbols)
    print(f"    FNG: {len(fng)} days")
    print(f"    Funding: {len(fund)} rows")
    print(f"    Market: {len(market)} symbols")

    # 2. Build features
    print("\n[2] Building features...")
    date_sets = [set(fng.index)]
    for sym in symbols:
        date_sets.append(set(market[sym].index))
    dates = sorted(set.intersection(*date_sets))
    print(f"    Common dates: {len(dates)}")
    features = pd.DataFrame(index=dates)

    # FNG
    features['fng'] = fng.loc[dates, 'value']
    features['fng_chg_3d'] = features['fng'].diff(3)
    features['fng_chg_7d'] = features['fng'].diff(7)

    # Funding
    for sym in symbols:
        tag = sym[:3]
        sym_fund = fund[fund['inst_id'] == sym].set_index('date')['rate']
        sym_fund = sym_fund[~sym_fund.index.duplicated(keep='last')]
        sym_fund = sym_fund.reindex(dates, method='ffill')
        features[f'fund_{tag}'] = sym_fund
        features[f'fund_z_{tag}'] = (sym_fund - sym_fund.rolling(30).mean()) / (sym_fund.rolling(30).std() + 1e-10)

    # Price & Volume
    for sym in symbols:
        tag = sym[:3]
        c = market[sym].loc[dates, 'close']
        v = market[sym].loc[dates, 'vol']
        features[f'ret_1d_{tag}'] = c.pct_change(1)
        features[f'ret_7d_{tag}'] = c.pct_change(7)
        features[f'ret_14d_{tag}'] = c.pct_change(14)
        features[f'vol_7d_{tag}'] = c.pct_change(1).rolling(7).std()
        features[f'vol_z_{tag}'] = (v - v.rolling(30).mean()) / (v.rolling(30).std() + 1e-10)
        # Forward returns
        for fw in [3, 7, 14]:
            features[f'fwd_{fw}d_{tag}'] = c.pct_change(fw).shift(-fw)

    # Cross-asset
    features['btc_eth_corr'] = features['ret_1d_BTC'].rolling(14).corr(features['ret_1d_ETH'])

    print(f"    Features: {features.shape}")

    # 3. Define conditions
    conditions = {
        'fng_high': (features['fng'] > 65),
        'fng_extreme': (features['fng'] > 75),
        'fng_rising': (features['fng_chg_3d'] > 10),
        'btc_fund_neg': (features['fund_z_BTC'] < -1),
        'eth_fund_neg': (features['fund_z_ETH'] < -1),
        'btc_fund_pos': (features['fund_z_BTC'] > 1),
        'eth_fund_pos': (features['fund_z_ETH'] > 1),
        'btc_mom_7d': (features['ret_7d_BTC'] > 0.05),
        'eth_mom_7d': (features['ret_7d_ETH'] > 0.05),
        'btc_vol_high': (features['vol_z_BTC'] > 1),
        'eth_vol_high': (features['vol_z_ETH'] > 1),
        'cross_corr_high': (features['btc_eth_corr'] > 0.8),
    }

    # 4. Test single conditions
    print("\n[3] Single conditions → BTC 14d:")
    fwd_col = 'fwd_14d_BTC'
    single_results = []
    for name, cond in conditions.items():
        mask = cond & features[fwd_col].notna()
        if mask.sum() < 20:
            continue
        valid = features.loc[mask, fwd_col]
        m = valid.mean()
        wr = (valid > 0).mean()
        t, p = stats.ttest_1samp(valid, 0)
        sig = '***' if p < 0.001 else '**' if p < 0.01 else '*' if p < 0.05 else ''
        single_results.append({'name': name, 'ret': m, 'wr': wr, 't': t, 'p': p, 'n': int(mask.sum())})
        if p < 0.1:
            print(f"  {name:<20} ret={m:+.4f} wr={wr:.0%} t={t:+.2f} p={p:.4f} n={int(mask.sum())} {sig}")

    # 5. Test resonance (2+ conditions)
    print("\n[4] Multi-condition resonance → BTC 14d:")
    cond_names = list(conditions.keys())
    resonance_results = []

    for r in range(2, 4):
        for combo in combinations(cond_names, r):
            combined = pd.Series(True, index=features.index)
            for c in combo:
                combined = combined & conditions[c]

            mask = combined & features[fwd_col].notna()
            if mask.sum() < 10:
                continue

            valid = features.loc[mask, fwd_col]
            m = valid.mean()
            wr = (valid > 0).mean()
            t, p = stats.ttest_1samp(valid, 0)

            if p < 0.05 and abs(m) > 0.005:
                resonance_results.append({
                    'conditions': '+'.join(combo),
                    'ret': m, 'wr': wr, 't': t, 'p': p, 'n': int(mask.sum())
                })

    resonance_results.sort(key=lambda x: abs(x['t']), reverse=True)

    print(f"\n  {'Conditions':<50} {'Ret':>8} {'WR':>6} {'t':>8} {'p':>8} {'N':>6}")
    print("  " + "-" * 85)
    for r in resonance_results[:20]:
        print(f"  {r['conditions']:<50} {r['ret']:+.4f} {r['wr']:>5.0%} {r['t']:>+8.2f} {r['p']:>8.4f} {r['n']:>6}")

    # 6. Test top resonances for all symbols
    print("\n[5] Top resonances → All symbols:")
    top_resonances = resonance_results[:5]

    for sym in symbols:
        tag = sym[:3]
        print(f"\n  === {sym} ===")
        for r in top_resonances:
            conds = r['conditions'].split('+')
            combined = pd.Series(True, index=features.index)
            for c in conds:
                combined = combined & conditions[c]

            for fw in [7, 14]:
                fwd_col = f'fwd_{fw}d_{tag}'
                mask = combined & features[fwd_col].notna()
                if mask.sum() < 5:
                    continue

                valid = features.loc[mask, fwd_col]
                m = valid.mean()
                wr = (valid > 0).mean()
                t, p = stats.ttest_1samp(valid, 0)
                sig = '***' if p < 0.001 else '**' if p < 0.01 else '*' if p < 0.05 else ''
                if p < 0.1:
                    print(f"    {r['conditions']:<45} {fw}d: ret={m:+.4f} wr={wr:.0%} t={t:+.2f} p={p:.4f} n={int(mask.sum())} {sig}")

    return resonance_results


if __name__ == '__main__':
    run_resonance()
