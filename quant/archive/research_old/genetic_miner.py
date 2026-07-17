"""
遗传特征挖掘器

自动组合 base features，用数学运算生成新 feature，
测试 IC，保留最优，迭代进化。

用法:
    cd D:/XNLH/quant
    python research/genetic_miner.py --market spcx --timeframe 15m
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import duckdb, pandas as pd, numpy as np
from scipy import stats
import talib
from itertools import combinations
import warnings
warnings.filterwarnings('ignore')

# ============================================================
# Base Features
# ============================================================

def compute_base_features(df):
    """计算 base features (OHLCV 派生)"""
    close = df['close']
    high = df['high']
    low = df['low']
    volume = df['vol'] if 'vol' in df.columns else df.get('volume', pd.Series(0, index=df.index))
    log_ret = np.log(close / close.shift(1))

    f = pd.DataFrame(index=df.index)

    # Returns
    for p in [1, 3, 6, 12, 24, 48, 96]:
        f[f'ret_{p}'] = close.pct_change(p)

    # Volatility
    for p in [6, 12, 24, 48]:
        f[f'vol_{p}'] = log_ret.rolling(p).std() * np.sqrt(p)

    # RSI
    for p in [6, 14, 24]:
        f[f'rsi_{p}'] = pd.Series(talib.RSI(close.values, timeperiod=p), index=close.index)

    # MACD
    _, _, hist = talib.MACD(close.values)
    f['macd_hist'] = pd.Series(hist, index=close.index)

    # MFI
    if volume.sum() > 0:
        f['mfi_14'] = pd.Series(talib.MFI(high.values, low.values, close.values, volume.values, timeperiod=14), index=close.index)

    # ADX
    f['adx_14'] = pd.Series(talib.ADX(high.values, low.values, close.values, timeperiod=14), index=close.index)

    # CCI
    f['cci_14'] = pd.Series(talib.CCI(high.values, low.values, close.values, timeperiod=14), index=close.index)

    # Bollinger position
    bb_upper, bb_mid, bb_lower = talib.BBANDS(close.values, timeperiod=20)
    f['bb_pos'] = (close.values - bb_mid) / (bb_upper - bb_lower + 1e-10)

    # ATR
    tr = pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    f['atr_pct'] = tr.rolling(14).mean().rolling(100).rank(pct=True)

    # Volume z-score
    if volume.sum() > 0:
        f['vol_z'] = (volume - volume.rolling(50).mean()) / (volume.rolling(50).std() + 1e-10)

    # OBV change
    if volume.sum() > 0:
        obv = pd.Series(talib.OBV(close.values, volume.values), index=close.index)
        f['obv_chg_12'] = obv.pct_change(12)
        f['obv_chg_24'] = obv.pct_change(24)

    return f


# ============================================================
# Genetic Operators
# ============================================================

def combine_add(a, b):
    return a + b

def combine_sub(a, b):
    return a - b

def combine_mul(a, b):
    return a * b

def combine_div(a, b):
    return a / (b.abs() + 1e-10)

def op_abs(a):
    return a.abs()

def op_rank(a, window=50):
    return a.rolling(window).rank(pct=True)

def op_zscore(a, window=50):
    m = a.rolling(window).mean()
    s = a.rolling(window).std()
    return (a - m) / (s + 1e-10)

def op_delta(a, period=1):
    return a.diff(period)

def op_log(a):
    return np.log(a.abs() + 1e-10)

OPERATORS_BINARY = [combine_add, combine_sub, combine_mul, combine_div]
OPERATORS_UNARY = [op_abs, op_rank, op_zscore, op_delta, op_log]


# ============================================================
# Genetic Miner
# ============================================================

def evaluate_feature(feature, fwd_ret, min_samples=100):
    """评估 feature 的 IC"""
    valid = pd.concat([feature, fwd_ret], axis=1).dropna()
    if len(valid) < min_samples:
        return None
    x, y = valid.iloc[:, 0], valid.iloc[:, 1]
    if x.std() < 1e-10:
        return None
    ic, p = stats.spearmanr(x, y)
    if np.isnan(ic):
        return None
    return {'ic': ic, 'p': p, 'n': len(valid)}


def genetic_mine(df, fwd_period=24, n_generations=3, n_top=20, n_children=50):
    """
    遗传特征挖掘

    每代:
    1. 从 base features + 上一代 top features 出发
    2. 随机组合 (binary ops) 和变换 (unary ops)
    3. 评估 IC
    4. 保留 top N
    """
    close = df['close']
    fwd_ret = close.pct_change(fwd_period).shift(-fwd_period)

    # Base features
    base = compute_base_features(df)
    print(f'  Base features: {len(base.columns)}')

    # 结果收集
    all_results = []
    current_features = base.copy()

    for gen in range(n_generations):
        print(f'\n  Generation {gen+1}: {len(current_features.columns)} features')

        # 评估当前所有 features
        gen_results = []
        for fname in current_features.columns:
            feat = current_features[fname]
            result = evaluate_feature(feat, fwd_ret)
            if result:
                result['name'] = fname
                result['gen'] = gen
                gen_results.append(result)
                all_results.append(result)

        # 排序，取 top N
        gen_results.sort(key=lambda x: abs(x['ic']), reverse=True)
        top_names = [r['name'] for r in gen_results[:n_top]]

        print(f'  Top 5:')
        for r in gen_results[:5]:
            print(f'    {r["name"]}: IC={r["ic"]:+.4f} p={r["p"]:.4f}')

        if gen == n_generations - 1:
            break

        # 生成下一代
        top_features = current_features[top_names]
        new_features = pd.DataFrame(index=df.index)

        # Binary combinations
        for _ in range(n_children // 2):
            if len(top_names) < 2:
                break
            a_name, b_name = np.random.choice(top_names, 2, replace=False)
            op = np.random.choice(OPERATORS_BINARY)
            child_name = f'{op.__name__}({a_name},{b_name})'
            try:
                child = op(top_features[a_name], top_features[b_name])
                if child.std() > 1e-10 and not child.isna().all():
                    new_features[child_name] = child
            except:
                pass

        # Unary transforms
        for _ in range(n_children // 2):
            if len(top_names) < 1:
                break
            a_name = np.random.choice(top_names)
            op = np.random.choice(OPERATORS_UNARY)
            child_name = f'{op.__name__}({a_name})'
            try:
                child = op(top_features[a_name])
                if child.std() > 1e-10 and not child.isna().all():
                    new_features[child_name] = child
            except:
                pass

        current_features = new_features

    return all_results


# ============================================================
# Main
# ============================================================

def main():
    import argparse
    parser = argparse.ArgumentParser(description='Genetic Feature Miner')
    parser.add_argument('--market', type=str, default='spcx')
    parser.add_argument('--timeframe', type=str, default='15m')
    parser.add_argument('--fwd', type=int, default=24, help='Forward period in bars')
    parser.add_argument('--generations', type=int, default=3)
    parser.add_argument('--top', type=int, default=15)
    parser.add_argument('--children', type=int, default=40)
    args = parser.parse_args()

    # Load data
    con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)
    if args.market == 'spcx' and args.timeframe == '15m':
        df = con.execute('SELECT timestamp, open, high, low, close, vol FROM spcx_15m ORDER BY timestamp').fetchdf()
    elif args.market == 'btc' and args.timeframe == '4h':
        df = con.execute("SELECT ts as timestamp, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H' ORDER BY ts").fetchdf()
    else:
        print(f'Unknown market/timeframe: {args.market}/{args.timeframe}')
        return
    con.close()

    df['timestamp'] = pd.to_datetime(df['timestamp'])
    df = df.set_index('timestamp')
    print(f'Data: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}')

    # Run genetic mining
    print()
    print('=' * 70)
    print(f'  Genetic Feature Mining: {args.market} {args.timeframe}')
    print(f'  Forward: {args.fwd} bars, Generations: {args.generations}')
    print('=' * 70)

    results = genetic_mine(df, fwd_period=args.fwd,
                           n_generations=args.generations,
                           n_top=args.top,
                           n_children=args.children)

    # 最终排名
    results.sort(key=lambda x: abs(x['ic']), reverse=True)

    print()
    print('=' * 70)
    print(f'  Top 30 Discovered Features')
    print('=' * 70)
    print(f'  {"#":<4} {"Feature":<40} {"IC":>8} {"p":>8} {"Gen":>4}')
    print(f'  {"-"*65}')

    seen = set()
    rank = 0
    for r in results:
        if r['name'] in seen:
            continue
        seen.add(r['name'])
        rank += 1
        if rank > 30:
            break
        sig = '*' if r['p'] < 0.05 else ''
        print(f'  {rank:<4} {r["name"]:<40} {r["ic"]:>+8.4f} {r["p"]:>8.4f}{sig} {r["gen"]:>4}')

    # 保存
    tf_clean = args.timeframe.replace('.', '')
    out_path = f'D:/XNLH/quant/research/genetic_{args.market}_{tf_clean}.csv'
    pd.DataFrame(results).to_csv(out_path, index=False)
    print(f'\n  Saved to {out_path}')
    print('=' * 70)


if __name__ == '__main__':
    main()
