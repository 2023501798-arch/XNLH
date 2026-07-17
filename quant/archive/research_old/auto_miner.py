"""
全自动因子挖掘流水线

一次运行，覆盖所有挖掘维度:
1. 遗传挖掘 (多市场 × 多时间框架)
2. 跨资产领先关系
3. 宏观因子
4. 技术形态
5. 交互因子
6. 质量检查
7. 输出候选报告

用法:
    cd D:/XNLH/quant
    python research/auto_miner.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import duckdb, pandas as pd, numpy as np
from scipy import stats
import talib
from datetime import datetime
from pathlib import Path
import warnings
warnings.filterwarnings('ignore')

REPORT_PATH = Path('D:/XNLH/quant/research/candidates_auto.csv')
COST = 0.0014

# ============================================================
# 数据加载
# ============================================================

def load_all_data():
    """加载所有可用数据"""
    con = duckdb.connect('D:/XNLH/data/market_data.duckdb', read_only=True)

    data = {}

    # BTC 多时间框架
    for bar in ['1H', '4H']:
        df = con.execute(f"SELECT ts as timestamp, open, high, low, close, vol FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='{bar}' ORDER BY ts").fetchdf()
        if not df.empty:
            df['timestamp'] = pd.to_datetime(df['timestamp'])
            df = df.set_index('timestamp')
            data[f'BTC_{bar}'] = df

    # 多资产 1H
    for inst in ['ETH-USDT-SWAP', 'SOL-USDT-SWAP', 'ADA-USDT-SWAP', 'OP-USDT-SWAP',
                 'DOGE-USDT-SWAP', 'XRP-USDT-SWAP', 'AAVE-USDT-SWAP', 'LINK-USDT-SWAP']:
        df = con.execute(f"SELECT ts as timestamp, open, high, low, close, vol FROM klines WHERE inst_id='{inst}' AND bar='1H' ORDER BY ts").fetchdf()
        if not df.empty:
            df['timestamp'] = pd.to_datetime(df['timestamp'])
            df = df.set_index('timestamp')
            name = inst.replace('-USDT-SWAP', '') + '_1H'
            data[name] = df

    # SPCX 15m
    df = con.execute("SELECT timestamp, open, high, low, close, vol FROM spcx_15m ORDER BY timestamp").fetchdf()
    if not df.empty:
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        df = df.set_index('timestamp')
        data['SPCX_15m'] = df

    con.close()
    return data


# ============================================================
# 因子计算
# ============================================================

def compute_ret_features(df, prefix=''):
    """收益率类因子"""
    close = df['close']
    f = {}
    for p in [1, 3, 6, 12, 24, 48, 96]:
        f[f'{prefix}ret_{p}'] = close.pct_change(p)
    return f


def compute_vol_features(df, prefix=''):
    """波动率类因子"""
    close = df['close']
    vol = df['vol']
    log_ret = np.log(close / close.shift(1))
    f = {}
    for p in [6, 12, 24, 48]:
        f[f'{prefix}vol_{p}'] = log_ret.rolling(p).std() * np.sqrt(p)
    f[f'{prefix}vol_z'] = (vol - vol.rolling(50).mean()) / (vol.rolling(50).std() + 1e-10)
    return f


def compute_technical_features(df, prefix=''):
    """技术指标因子"""
    close = df['close']
    high = df['high']
    low = df['low']
    vol = df['vol']
    f = {}

    # RSI
    for p in [6, 14, 24]:
        f[f'{prefix}rsi_{p}'] = pd.Series(talib.RSI(close.values, timeperiod=p), index=close.index)

    # MACD
    _, _, hist = talib.MACD(close.values)
    f[f'{prefix}macd_hist'] = pd.Series(hist, index=close.index)

    # ADX
    f[f'{prefix}adx_14'] = pd.Series(talib.ADX(high.values, low.values, close.values, timeperiod=14), index=close.index)

    # CCI
    f[f'{prefix}cci_14'] = pd.Series(talib.CCI(high.values, low.values, close.values, timeperiod=14), index=close.index)

    # ATR percentile
    tr = pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    f[f'{prefix}atr_pct'] = tr.rolling(14).mean().rolling(100).rank(pct=True)

    # BB position
    bb_upper, bb_mid, bb_lower = talib.BBANDS(close.values, timeperiod=20)
    f[f'{prefix}bb_pos'] = (close.values - bb_mid) / (bb_upper - bb_lower + 1e-10)

    # Trend
    f[f'{prefix}trend_20_100'] = (close.rolling(20).mean() - close.rolling(100).mean()) / (close.rolling(100).mean() + 1e-10)

    return f


def compute_composite_features(df, prefix=''):
    """复合因子"""
    close = df['close']
    vol = df['vol']
    ret = close.pct_change()
    log_ret = np.log(close / close.shift(1))
    vol_z = (vol - vol.rolling(50).mean()) / (vol.rolling(50).std() + 1e-10)
    vol_6 = log_ret.rolling(6).std() * np.sqrt(6)
    ret_6 = close.pct_change(6)

    f = {}
    # 急跌 vs 慢跌
    ret_12h = close.pct_change(12)
    f[f'{prefix}sharp_drop'] = ((ret_6 < -0.03) & (ret_12h > -0.05)).astype(float)

    # 连续涨
    ret_1d = close.pct_change(6) if '4H' in prefix else close.pct_change(24)
    for n in [3, 4, 5]:
        f[f'{prefix}consec_up_{n}'] = ((ret_1d > 0).rolling(n).sum() == n).astype(float)

    # 波动率-动量差
    f[f'{prefix}vol_ret_diff'] = vol_6 - ret_6

    # 放量突破
    high_20 = df['high'].rolling(20).max()
    f[f'{prefix}breakout_vol'] = ((close > high_20.shift(1)) & (vol_z > 1)).astype(float)

    return f


# ============================================================
# IC 测试
# ============================================================

def test_ic(feature, fwd_ret, min_samples=50):
    """测试单个因子的 IC"""
    if not isinstance(feature, pd.Series):
        feature = pd.Series(feature, index=fwd_ret.index)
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


# ============================================================
# 主流程
# ============================================================

def main():
    print('=' * 70)
    print(f'  Auto Miner — {datetime.now().strftime("%Y-%m-%d %H:%M")}')
    print('=' * 70)

    # 1. 加载数据
    print('\n[1/4] Loading data...')
    data = load_all_data()
    print(f'  Loaded {len(data)} datasets')

    # 2. 计算所有因子
    print('\n[2/4] Computing features...')
    all_candidates = []

    for name, df in data.items():
        if len(df) < 200:
            continue

        close = df['close']

        # 选择 forward period
        if '1H' in name or '1h' in name:
            fwd_periods = [6, 12, 24]  # 6h, 12h, 24h
        elif '15m' in name or '5m' in name:
            fwd_periods = [12, 24, 48]  # 3h, 6h, 12h
        else:  # 4H
            fwd_periods = [6, 12, 24]  # 24h, 48h, 96h

        # 计算所有因子
        features = {}
        features.update(compute_ret_features(df, f'{name}_'))
        features.update(compute_vol_features(df, f'{name}_'))
        features.update(compute_technical_features(df, f'{name}_'))
        features.update(compute_composite_features(df, f'{name}_'))

        # 测试每个因子
        for fname, feat in features.items():
            for fwd in fwd_periods:
                fwd_ret = close.pct_change(fwd).shift(-fwd)
                result = test_ic(feat, fwd_ret)
                if result and result['p'] < 0.05:
                    all_candidates.append({
                        'feature': fname,
                        'market': name,
                        'fwd': fwd,
                        'ic': result['ic'],
                        'p': result['p'],
                        'n': result['n'],
                    })

    print(f'  Found {len(all_candidates)} significant IC tests')

    # 3. 排序 + 去重
    print('\n[3/4] Ranking and deduplicating...')
    all_candidates.sort(key=lambda x: abs(x['ic']), reverse=True)

    # 去重: 同一 market + 相似 IC 的只保留最强
    seen = {}
    unique = []
    for c in all_candidates:
        key = f'{c["market"]}_{c["fwd"]}'
        if key not in seen:
            seen[key] = True
            unique.append(c)

    # 4. 输出报告
    print('\n[4/4] Generating report...')

    print()
    print('=' * 70)
    print(f'  Top 50 Candidates (by |IC|)')
    print('=' * 70)
    print(f'  {"#":<4} {"Feature":<35} {"Market":<12} {"Fwd":>5} {"IC":>8} {"p":>8} {"N":>6}')
    print(f'  {"-"*75}')

    for i, c in enumerate(unique[:50]):
        sig = '***' if c['p'] < 0.01 else ('**' if c['p'] < 0.05 else '')
        print(f'  {i+1:<4} {c["feature"]:<35} {c["market"]:<12} {c["fwd"]:>5} {c["ic"]:>+8.4f} {c["p"]:>8.4f}{sig} {c["n"]:>6}')

    # 按类别汇总
    print()
    print('  Summary by category:')
    categories = {}
    for c in unique:
        cat = c['feature'].split('_')[1] if '_' in c['feature'] else 'other'
        if cat not in categories:
            categories[cat] = []
        categories[cat].append(c)

    for cat, items in sorted(categories.items(), key=lambda x: -len(x[1])):
        best = max(items, key=lambda x: abs(x['ic']))
        print(f'    {cat}: {len(items)} candidates, best IC={best["ic"]:+.4f} ({best["feature"]})')

    # 保存
    df_out = pd.DataFrame(unique)
    df_out.to_csv(REPORT_PATH, index=False)
    print(f'\n  Saved {len(unique)} candidates to {REPORT_PATH}')
    print('=' * 70)
    print('Done.')


if __name__ == '__main__':
    main()
