"""
Factor Diagnostics Engine — OI因子失效边界诊断
================================================
四维诊断：
1. Regime分段（高波/低波/趋势/震荡）
2. Funding Rate分段（高/正常/负）
3. 参数敏感度（Lookback窗口热力图）
4. 容量边界

用法:
    python research/alpha_factory/factor_diagnostics.py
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


def load_data(sym_binance, sym_okx, cutoff='2025-06-01'):
    """加载并合并 metrics + OHLCV。"""
    conn = sqlite3.connect('D:/XNLH/data/binance_metrics.db')
    metrics = pd.read_sql(f'SELECT * FROM metrics_5m WHERE symbol="{sym_binance}" ORDER BY ts', conn)
    conn.close()
    metrics['ts'] = pd.to_datetime(metrics['ts'])
    metrics.set_index('ts', inplace=True)

    conn = sqlite3.connect('D:/XNLH/data/clean_data.db')
    ohlcv = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlc_1h WHERE symbol='{sym_okx}' ORDER BY ts", conn)
    conn.close()
    ohlcv['ts'] = pd.to_datetime(ohlcv['ts'])
    ohlcv.set_index('ts', inplace=True)

    m_1h = metrics.resample('1h').last().dropna(subset=['open_interest'])
    merged = ohlcv.join(m_1h, how='inner').dropna(subset=['open_interest'])
    merged = merged[merged.index >= cutoff]

    return merged


def build_signal(factor, entry_pct=80):
    n = len(factor)
    signal = np.zeros(n)
    pos = 0
    for i in range(48, n):
        val = factor[i]
        if not np.isfinite(val):
            continue
        window = factor[max(0, i-48):i]
        valid = window[np.isfinite(window)]
        if len(valid) < 20:
            continue
        p_high = np.percentile(valid, entry_pct)
        p_low = np.percentile(valid, 100 - entry_pct)
        p_mid = np.percentile(valid, 50)
        if pos == 0:
            if val > p_high:
                pos = 1
            elif val < p_low:
                pos = -1
        elif pos == 1:
            if val < p_mid:
                pos = 0
        elif pos == -1:
            if val > p_mid:
                pos = 0
        signal[i] = pos
    return signal


# ============================================================
# 诊断1: Regime分段
# ============================================================

def diagnose_regime(merged, factor_name='oi_val_chg_24h'):
    """按波动率和趋势分段测试因子。"""
    close = merged['close'].values
    ret = np.zeros(len(close))
    ret[1:] = close[1:] / close[:-1] - 1

    # 波动率regime
    vol_24h = pd.Series(ret).rolling(24).std().values
    vol_median = np.nanmedian(vol_24h)
    vol_high = vol_24h > vol_median * 1.5
    vol_low = vol_24h < vol_median * 0.5
    vol_mid = ~vol_high & ~vol_low

    # 趋势regime
    ret_7d = np.zeros(len(close))
    ret_7d[168:] = close[168:] / close[:-168] - 1
    trend_up = ret_7d > 0.05
    trend_down = ret_7d < -0.05
    trend_chop = ~trend_up & ~trend_down

    # 计算因子
    if factor_name == 'oi_val_chg_24h':
        factor = merged['oi_value'].pct_change(24).values
    elif factor_name == 'oi_chg_24h':
        factor = merged['open_interest'].pct_change(24).values
    else:
        return None

    fwd = merged['close'].pct_change(24).shift(-24).values

    results = {}
    for regime_name, mask in [
        ('High Vol', vol_high), ('Mid Vol', vol_mid), ('Low Vol', vol_low),
        ('Trend Up', trend_up), ('Trend Down', trend_down), ('Chop', trend_chop),
    ]:
        valid = mask & np.isfinite(factor) & np.isfinite(fwd)
        if valid.sum() < 50:
            continue
        ic, p = stats.spearmanr(factor[valid], fwd[valid])
        results[regime_name] = {
            'ic': ic, 'p': p, 'n': int(valid.sum()),
            'sig': p < 0.05 and abs(ic) > 0.01,
        }

    return results


# ============================================================
# 诊断2: Funding Rate分段
# ============================================================

def diagnose_funding(merged, factor_name='oi_val_chg_24h'):
    """按funding rate分位数测试因子。"""
    if 'funding_rate' not in merged.columns:
        return None

    fund = merged['funding_rate'].values
    fund_pctl = pd.Series(fund).rolling(168).apply(
        lambda x: stats.percentileofscore(x, x.iloc[-1]) / 100 if len(x) > 10 else 0.5
    ).values

    if factor_name == 'oi_val_chg_24h':
        factor = merged['oi_value'].pct_change(24).values
    else:
        return None

    fwd = merged['close'].pct_change(24).shift(-24).values

    results = {}
    for regime_name, mask in [
        ('High Funding (>80%)', fund_pctl > 0.8),
        ('Normal Funding', (fund_pctl >= 0.2) & (fund_pctl <= 0.8)),
        ('Low Funding (<20%)', fund_pctl < 0.2),
        ('Negative Funding', fund < 0),
    ]:
        valid = mask & np.isfinite(factor) & np.isfinite(fwd)
        if valid.sum() < 50:
            continue
        ic, p = stats.spearmanr(factor[valid], fwd[valid])
        results[regime_name] = {
            'ic': ic, 'p': p, 'n': int(valid.sum()),
            'sig': p < 0.05 and abs(ic) > 0.01,
        }

    return results


# ============================================================
# 诊断3: 参数敏感度
# ============================================================

def diagnose_parameters(merged):
    """测试不同lookback窗口的因子表现。"""
    oi_val = merged['oi_value']
    fwd = merged['close'].pct_change(24).shift(-24).values

    results = {}
    for window in [6, 12, 18, 24, 30, 36, 48, 72]:
        factor = oi_val.pct_change(window).values
        valid = np.isfinite(factor) & np.isfinite(fwd)
        if valid.sum() < 200:
            continue
        ic, p = stats.spearmanr(factor[valid], fwd[valid])
        results[f'{window}h'] = {
            'ic': ic, 'p': p, 'n': int(valid.sum()),
        }

    return results


# ============================================================
# 主流程
# ============================================================

def run_diagnostics():
    print("=" * 80)
    print("FACTOR DIAGNOSTICS ENGINE — OI因子失效边界诊断")
    print("=" * 80)

    symbols = [
        ('BTCUSDT', 'BTC-USDT-SWAP', 'BTC'),
        ('ETHUSDT', 'ETH-USDT-SWAP', 'ETH'),
        ('HYPEUSDT', 'HYPE-USDT-SWAP', 'HYPE'),
        ('ZECUSDT', 'ZEC-USDT-SWAP', 'ZEC'),
    ]

    for sym_binance, sym_okx, label in symbols:
        print(f"\n{'='*60}")
        print(f"  {label}")
        print(f"{'='*60}")

        try:
            merged = load_data(sym_binance, sym_okx, cutoff='2025-06-01')
        except Exception as e:
            print(f"  ERROR loading data: {e}")
            continue

        if len(merged) < 500:
            print(f"  SKIP: insufficient data ({len(merged)} rows)")
            continue

        print(f"  Data: {len(merged)} rows, {merged.index[0].date()} -> {merged.index[-1].date()}")

        # 诊断1: Regime
        print(f"\n  --- Regime Diagnosis ---")
        regime_results = diagnose_regime(merged)
        if regime_results:
            print(f"  {'Regime':<15} {'IC':>8} {'p':>8} {'N':>6} {'Sig':>5}")
            print(f"  {'-'*45}")
            for name, r in regime_results.items():
                sig = 'YES' if r['sig'] else 'no'
                print(f"  {name:<15} {r['ic']:>+8.4f} {r['p']:>8.4f} {r['n']:>6} {sig:>5}")

        # 诊断2: Funding
        print(f"\n  --- Funding Regime Diagnosis ---")
        funding_results = diagnose_funding(merged)
        if funding_results:
            print(f"  {'Regime':<25} {'IC':>8} {'p':>8} {'N':>6} {'Sig':>5}")
            print(f"  {'-'*55}")
            for name, r in funding_results.items():
                sig = 'YES' if r['sig'] else 'no'
                print(f"  {name:<25} {r['ic']:>+8.4f} {r['p']:>8.4f} {r['n']:>6} {sig:>5}")
        else:
            print("  No funding data available")

        # 诊断3: 参数敏感度
        print(f"\n  --- Parameter Sensitivity ---")
        param_results = diagnose_parameters(merged)
        if param_results:
            print(f"  {'Window':<10} {'IC':>8} {'p':>8} {'N':>6}")
            print(f"  {'-'*35}")
            for name, r in param_results.items():
                print(f"  {name:<10} {r['ic']:>+8.4f} {r['p']:>8.4f} {r['n']:>6}")

    print("\n" + "=" * 80)
    print("DIAGNOSIS COMPLETE")
    print("=" * 80)


if __name__ == '__main__':
    run_diagnostics()
