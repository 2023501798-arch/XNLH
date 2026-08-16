"""
自动特征扫描器

把 ta-lib 指标 × 多个参数 × 多个 forward period 全部跑 IC 测试。
自动筛出 p < 0.05 的候选特征。

用法:
    cd D:/XNLH/quant
    python research/tests/feature_scanner.py --market btc --timeframe 4h
    python research/tests/feature_scanner.py --market spcx --timeframe 15m
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import argparse
import pandas as pd
import numpy as np
from scipy import stats
from datetime import datetime

# ============================================================
# 数据加载
# ============================================================

def load_btc_4h():
    from query import load
    df = load('BTC', '4H')
    return df[df.index >= '2020-01-01'].copy()

def load_spcx_15m():
    import duckdb
    con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)
    df = con.execute('SELECT * FROM spcx_15m ORDER BY timestamp').fetchdf()
    con.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    return df.set_index('timestamp')

def load_spcx_5m():
    import duckdb
    con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)
    df = con.execute('SELECT * FROM spcx_5m ORDER BY timestamp').fetchdf()
    con.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    return df.set_index('timestamp')


LOADERS = {
    ('btc', '4h'): load_btc_4h,
    ('spcx', '15m'): load_spcx_15m,
    ('spcx', '5m'): load_spcx_5m,
}

# ============================================================
# 特征生成器
# ============================================================

def compute_features(df):
    """计算所有候选特征，返回 DataFrame"""
    close = df['close']
    high = df['high']
    low = df['low']
    vol = df['vol'] if 'vol' in df.columns else df.get('volume', pd.Series(0, index=df.index))
    log_ret = np.log(close / close.shift(1))

    features = pd.DataFrame(index=df.index)

    # --- 价格动量 (ret) ---
    for p in [6, 12, 24, 48, 96]:
        features[f'ret_{p}'] = close.pct_change(p)

    # --- RSI ---
    import talib
    for p in [6, 14, 24]:
        features[f'rsi_{p}'] = pd.Series(talib.RSI(close.values, timeperiod=p), index=close.index)

    # --- RSI 偏离 (RSI - 50) ---
    for p in [14, 24]:
        rsi = pd.Series(talib.RSI(close.values, timeperiod=p), index=close.index)
        features[f'rsi_dev_{p}'] = rsi - 50

    # --- MACD ---
    macd, signal, hist = talib.MACD(close.values)
    features['macd_hist'] = pd.Series(hist, index=close.index)

    # --- Stochastic ---
    for p in [14, 24]:
        slowk, slowd = talib.STOCH(high.values, low.values, close.values, fastk_period=p)
        features[f'stoch_k_{p}'] = pd.Series(slowk, index=close.index)
        features[f'stoch_d_{p}'] = pd.Series(slowd, index=close.index)

    # --- CCI ---
    for p in [14, 24]:
        features[f'cci_{p}'] = pd.Series(talib.CCI(high.values, low.values, close.values, timeperiod=p), index=close.index)

    # --- Williams %R ---
    for p in [14, 24]:
        features[f'willr_{p}'] = pd.Series(talib.WILLR(high.values, low.values, close.values, timeperiod=p), index=close.index)

    # --- MFI (Money Flow Index) ---
    if vol.sum() > 0:
        for p in [14, 24]:
            features[f'mfi_{p}'] = pd.Series(talib.MFI(high.values, low.values, close.values, vol.values, timeperiod=p), index=close.index)

    # --- ADX ---
    for p in [14, 24]:
        features[f'adx_{p}'] = pd.Series(talib.ADX(high.values, low.values, close.values, timeperiod=p), index=close.index)

    # --- ATR 百分位 ---
    tr = pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    for p in [14, 24]:
        atr = tr.rolling(p).mean()
        features[f'atr_pct_{p}'] = atr.rolling(100).rank(pct=True)

    # --- 波动率 ---
    for p in [12, 24, 48]:
        features[f'vol_{p}'] = log_ret.rolling(p).std() * np.sqrt(p)

    # --- 波动率 z-score ---
    for p in [24, 48]:
        vol_p = log_ret.rolling(p).std() * np.sqrt(p)
        features[f'vol_z_{p}'] = (vol_p - vol_p.rolling(100).mean()) / (vol_p.rolling(100).std() + 1e-10)

    # --- 波动率扩张 ---
    features['vol_exp_6_24'] = (log_ret.rolling(6).std() * np.sqrt(6)) / (log_ret.rolling(24).std() * np.sqrt(24) + 1e-10)

    # --- 布林带位置 ---
    for p in [20, 50]:
        mid = close.rolling(p).mean()
        std = close.rolling(p).std()
        features[f'bb_pos_{p}'] = (close - mid) / (2 * std + 1e-10)

    # --- 趋势强度 ---
    features['trend_10_50'] = (close.rolling(10).mean() - close.rolling(50).mean()) / (close.rolling(50).mean() + 1e-10)
    features['trend_20_100'] = (close.rolling(20).mean() - close.rolling(100).mean()) / (close.rolling(100).mean() + 1e-10)

    # --- 连续方向 ---
    changes = close.diff()
    signs = np.sign(changes)
    consec = pd.Series(0, index=close.index, dtype=int)
    count = 0
    for i in range(1, len(signs)):
        if signs.iloc[i] == signs.iloc[i-1] and signs.iloc[i] != 0:
            count += signs.iloc[i]
        else:
            count = signs.iloc[i]
        consec.iloc[i] = count
    features['consec'] = consec

    # --- OBV 变化率 ---
    if vol.sum() > 0:
        obv = pd.Series(talib.OBV(close.values, vol.values), index=close.index)
        for p in [12, 24]:
            features[f'obv_chg_{p}'] = obv.pct_change(p)

    # --- 价格偏离 ---
    for p in [20, 50]:
        ma = close.rolling(p).mean()
        features[f'dev_{p}'] = (close - ma) / (ma + 1e-10)

    return features


# ============================================================
# IC 扫描
# ============================================================

def scan_ic(features, close, fwd_periods):
    """对所有特征 × forward period 做 IC 测试"""
    results = []
    n = len(close)

    for fname in features.columns:
        feat = features[fname]
        if feat.std() < 1e-10:
            continue

        for fwd in fwd_periods:
            fwd_ret = close.pct_change(fwd).shift(-fwd)
            valid = pd.concat([feat, fwd_ret], axis=1).dropna()
            if len(valid) < 50:
                continue

            x, y = valid.iloc[:, 0], valid.iloc[:, 1]
            if x.std() < 1e-10:
                continue

            ic, pv = stats.spearmanr(x, y)
            if np.isnan(ic):
                continue

            results.append({
                'feature': fname,
                'fwd': fwd,
                'ic': ic,
                'p_value': pv,
                'n': len(valid),
            })

    return pd.DataFrame(results)


# ============================================================
# 主流程
# ============================================================

def main():
    parser = argparse.ArgumentParser(description='Feature Scanner')
    parser.add_argument('--market', type=str, default='btc', choices=['btc', 'spcx'])
    parser.add_argument('--timeframe', type=str, default='4h', choices=['4h', '15m', '5m'])
    args = parser.parse_args()

    # 加载数据
    loader = LOADERS.get((args.market, args.timeframe))
    if not loader:
        print(f'No loader for {args.market} {args.timeframe}')
        return

    print(f'Loading {args.market} {args.timeframe} data...')
    df = loader()
    close = df['close']
    n = len(df)
    print(f'Data: {n} bars, {df.index[0]} ~ {df.index[-1]}')

    # 计算特征
    print('Computing features...')
    features = compute_features(df)
    print(f'Features: {len(features.columns)}')

    # Forward periods (基于时间框架)
    if args.timeframe == '4h':
        fwd_periods = [6, 12, 24, 48, 96]
    elif args.timeframe == '15m':
        fwd_periods = [4, 12, 24, 48, 96]
    else:  # 5m
        fwd_periods = [6, 12, 24, 36, 72]

    # IC 扫描
    print(f'Scanning IC (fwd periods: {fwd_periods})...')
    results = scan_ic(features, close, fwd_periods)

    if results.empty:
        print('No results')
        return

    # 筛选显著的
    sig = results[results['p_value'] < 0.05].copy()
    sig['abs_ic'] = sig['ic'].abs()
    sig = sig.sort_values('abs_ic', ascending=False)

    # 输出
    print()
    print('=' * 80)
    print(f'  Feature Scanner: {args.market} {args.timeframe}')
    print(f'  Total tests: {len(results)}, Significant (p<0.05): {len(sig)}')
    print('=' * 80)

    if sig.empty:
        print('  No significant features found.')
        return

    print()
    print(f'  Top 30 features by |IC|:')
    print(f'  {"Rank":<5} {"Feature":<20} {"Fwd":>6} {"IC":>8} {"p-val":>8} {"N":>6} {"Dir":>4}')
    print(f'  {"-"*60}')

    for i, (_, row) in enumerate(sig.head(30).iterrows()):
        direction = '+' if row['ic'] > 0 else '-'
        print(f'  {i+1:<5} {row["feature"]:<20} {row["fwd"]:>6} {row["ic"]:>+8.4f} {row["p_value"]:>8.4f} {row["n"]:>6} {direction:>4}')

    # 按类别汇总
    print()
    print('  Summary by category:')
    categories = {}
    for _, row in sig.iterrows():
        cat = row['feature'].split('_')[0]
        if cat not in categories:
            categories[cat] = []
        categories[cat].append(row)

    for cat, rows in sorted(categories.items(), key=lambda x: -len(x[1])):
        best = max(rows, key=lambda r: abs(r['ic']))
        print(f'    {cat}: {len(rows)} significant, best IC={best["ic"]:+.4f} ({best["feature"]}, fwd={best["fwd"]})')

    # 保存候选
    sig_out = sig[['feature', 'fwd', 'ic', 'p_value', 'n']].copy()
    sig_out['ic'] = sig_out['ic'].round(4)
    sig_out['p_value'] = sig_out['p_value'].round(6)
    out_path = f'D:/XNLH/quant/research/candidates_{args.market}_{args.timeframe.replace(".", "")}.csv'
    sig_out.to_csv(out_path, index=False)
    print(f'\n  Saved {len(sig_out)} candidates to {out_path}')
    print('=' * 80)


if __name__ == '__main__':
    main()
