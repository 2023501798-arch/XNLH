"""
Alternative Data Feature Engineering — 另类数据特征构建
=====================================================
从 Binance Metrics (5分钟) 构建1H级别的另类数据特征。

数据源:
- sum_open_interest: 总持仓量
- sum_open_interest_value: 总持仓价值
- sum_toptrader_long_short_ratio: 大户多空比
- sum_taker_long_short_vol_ratio: 主动买卖比

特征:
- OI变化率 (1H/4H/24H)
- OI Z-score
- 大户多空比 Z-score
- Taker买卖比 Z-score
- Taker净流入 (buy - sell proxy)
- 多空分歧 (大户 vs 散户)
- 爆仓代理信号 (OI急降 + Taker极端)

去噪:
- 滑动中位数绝对偏差 (TsMAD) 替代 Z-score
- 自适应阈值
- Point-in-Time 严格对齐

用法:
    python research/alpha_factory/altdata_features.py
"""

import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3
import pandas as pd
import numpy as np
from scipy import stats
from pathlib import Path

METRICS_DB = 'D:/XNLH/data/binance_metrics.db'
CLEAN_DB = 'D:/XNLH/data/clean_data.db'


def load_metrics(symbol='BTCUSDT'):
    """加载 metrics 数据。"""
    conn = sqlite3.connect(METRICS_DB)
    df = pd.read_sql(
        f"SELECT * FROM metrics_5m WHERE symbol='{symbol}' ORDER BY ts",
        conn,
    )
    conn.close()
    df['ts'] = pd.to_datetime(df['ts'])
    df.set_index('ts', inplace=True)
    return df


def load_ohlcv(symbol):
    """加载 OHLCV 1H 数据。"""
    conn = sqlite3.connect(CLEAN_DB)
    df = pd.read_sql(
        f"SELECT ts, close, volume FROM ohlc_1h WHERE symbol='{symbol}' ORDER BY ts",
        conn,
    )
    conn.close()
    df['ts'] = pd.to_datetime(df['ts'])
    df.set_index('ts', inplace=True)
    return df


def tsmad_zscore(series, window=48):
    """
    滑动中位数绝对偏差 (TsMAD) Z-score。
    比普通 Z-score 更鲁棒，对极端值不敏感。
    """
    median = series.rolling(window).median()
    mad = (series - median).abs().rolling(window).median()
    # MAD to std conversion: std ≈ 1.4826 * MAD
    std_approx = mad * 1.4826
    return (series - median) / (std_approx + 1e-10)


def build_altdata_features(metrics_df, ohlcv_df):
    """
    从 5分钟 metrics 构建 1H 级别的另类数据特征。

    严格 Point-in-Time: 每个 1H bar 只使用该 bar 结束前的 5分钟数据。
    """
    # Resample metrics to 1H (使用每小时最后一条)
    metrics_1h = metrics_df.resample('1h').last().dropna(subset=['open_interest'])

    # 对齐到 OHLCV 时间戳
    merged = ohlcv_df.join(metrics_1h, how='inner')
    merged = merged.dropna(subset=['open_interest'])

    if len(merged) < 100:
        return None

    features = pd.DataFrame(index=merged.index)

    # === OI 特征 ===
    oi = merged['open_interest']
    oi_val = merged['oi_value']

    # OI 变化率
    features['oi_chg_1h'] = oi.pct_change(1)
    features['oi_chg_4h'] = oi.pct_change(4)
    features['oi_chg_24h'] = oi.pct_change(24)

    # OI Z-score (TsMAD)
    features['oi_z_24h'] = tsmad_zscore(oi, 24)
    features['oi_z_48h'] = tsmad_zscore(oi, 48)

    # OI 价值变化
    features['oi_val_chg_1h'] = oi_val.pct_change(1)
    features['oi_val_chg_24h'] = oi_val.pct_change(24)

    # === Taker 买卖比特征 ===
    taker_ls = merged['taker_ls_ratio']

    # Taker 比 Z-score
    features['taker_z_12h'] = tsmad_zscore(taker_ls, 12)
    features['taker_z_24h'] = tsmad_zscore(taker_ls, 24)
    features['taker_z_48h'] = tsmad_zscore(taker_ls, 48)

    # Taker 净流入 (buy - sell proxy)
    # ratio > 1 = 买盘主导, ratio < 1 = 卖盘主导
    features['taker_net'] = taker_ls - 1  # 净流入
    features['taker_net_ma_4h'] = features['taker_net'].rolling(4).mean()
    features['taker_net_ma_24h'] = features['taker_net'].rolling(24).mean()

    # Taker 极端信号
    features['taker_extreme_buy'] = (features['taker_z_24h'] > 2).astype(float)
    features['taker_extreme_sell'] = (features['taker_z_24h'] < -2).astype(float)

    # === 大户多空比特征 ===
    top_ls = merged['top_trader_ls_ratio']

    # 大户比 Z-score
    features['top_ls_z_12h'] = tsmad_zscore(top_ls, 12)
    features['top_ls_z_24h'] = tsmad_zscore(top_ls, 24)

    # 大户 vs 散户分歧
    # (如果 taker_ls 和 top_ls 方向相反，说明大户在逆散户)
    features['divergence'] = features['taker_net'] * (top_ls - 1)

    # === 爆仓代理信号 ===
    # 多头爆仓: OI急降 + Taker卖盘主导
    features['liq_long_proxy'] = (
        (features['oi_chg_4h'] < -0.05) &  # OI 4小时降>5%
        (features['taker_z_24h'] < -1.5)     # Taker卖盘极端
    ).astype(float)

    # 空头爆仓: OI急降 + Taker买盘主导
    features['liq_short_proxy'] = (
        (features['oi_chg_4h'] < -0.05) &  # OI 4小时降>5%
        (features['taker_z_24h'] > 1.5)      # Taker买盘极端
    ).astype(float)

    # === 组合信号 ===
    # OI增长 + Taker买盘 = 新多头建仓
    features['new_long_build'] = (
        (features['oi_chg_4h'] > 0.02) &
        (features['taker_z_24h'] > 1)
    ).astype(float)

    # OI增长 + Taker卖盘 = 新空头建仓
    features['new_short_build'] = (
        (features['oi_chg_4h'] > 0.02) &
        (features['taker_z_24h'] < -1)
    ).astype(float)

    return features


def test_ic(features, ohlcv_df, feature_names=None):
    """测试特征 IC。"""
    if feature_names is None:
        feature_names = [c for c in features.columns if features[c].notna().sum() > 500]

    # Forward returns
    close = ohlcv_df['close']
    fwd = close.pct_change(24).shift(-24)

    # 对齐
    merged = features.join(fwd.rename('fwd_24h'), how='inner')
    merged = merged.dropna(subset=['fwd_24h'])

    results = []
    for feat in feature_names:
        if feat not in merged.columns:
            continue
        valid = merged[[feat, 'fwd_24h']].dropna()
        if len(valid) < 100:
            continue
        ic, p = stats.spearmanr(valid[feat], valid['fwd_24h'])
        results.append({
            'feature': feat,
            'ic': ic,
            'p': p,
            'n': len(valid),
        })

    return results


def main():
    print("=" * 80)
    print("ALTERNATIVE DATA FEATURE ENGINEERING")
    print("=" * 80)

    # Load data
    print("\n[1] Loading data...")
    metrics = load_metrics('BTCUSDT')
    ohlcv = load_ohlcv('BTC-USDT-SWAP')
    print(f"    Metrics: {len(metrics)} rows (5min)")
    print(f"    OHLCV: {len(ohlcv)} rows (1H)")

    # Build features
    print("\n[2] Building features...")
    features = build_altdata_features(metrics, ohlcv)
    if features is None:
        print("    ERROR: insufficient data")
        return
    print(f"    Features: {features.shape}")

    # Test IC
    print("\n[3] Testing IC...")
    results = test_ic(features, ohlcv)

    # Print results
    print(f"\n{'Feature':<25} {'IC':>8} {'p':>8} {'N':>6}")
    print("-" * 50)
    results.sort(key=lambda x: abs(x['ic']), reverse=True)
    for r in results:
        sig = '***' if r['p'] < 0.001 else '**' if r['p'] < 0.01 else '*' if r['p'] < 0.05 else ''
        print(f"{r['feature']:<25} {r['ic']:>+8.4f} {r['p']:>8.4f} {r['n']:>6} {sig}")

    return features, results


if __name__ == '__main__':
    main()
