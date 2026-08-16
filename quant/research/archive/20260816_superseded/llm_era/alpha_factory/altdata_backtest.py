"""
Alternative Data Backtest — Funding Rate 因子回测
==================================================
对通过验证的 funding rate 因子跑完整回测。

用法:
    python research/alpha_factory/altdata_backtest.py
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
from datetime import datetime
from pathlib import Path
import json
import time

from backtest.engine import SLTPEngine


# ============================================================
# 配置
# ============================================================

FUNDING_DB = 'D:/XNLH/data/funding_binance.db'
MARKET_DB = 'D:/XNLH/data/market_data_server.duckdb'
REPORT_DIR = Path('D:/XNLH/quant/reports/altdata')
REPORT_DIR.mkdir(parents=True, exist_ok=True)

ENGINE_PARAMS = dict(
    fixed_sl=0.05,
    trailing_sl=0.03,
    take_profit=0.10,
    pos_size=0.30,
    fee=0.0002,
    slippage=0.0005,
    max_hold=48,
    bars_per_year=2190,
    leverage=1.0,
)


# ============================================================
# 数据加载
# ============================================================

def load_and_merge(symbol):
    """加载并合并 funding 和 market 数据。"""
    # Funding
    conn = sqlite3.connect(FUNDING_DB)
    fund = pd.read_sql(f"SELECT ts, rate FROM funding_rate WHERE inst_id='{symbol}' ORDER BY ts", conn)
    conn.close()
    fund['ts'] = pd.to_datetime(fund['ts'], format='ISO8601')
    fund = fund.set_index('ts').sort_index()

    # Market
    con = duckdb.connect(MARKET_DB, read_only=True)
    mkt = con.execute(f"""
        SELECT ts, open, high, low, close, vol FROM klines
        WHERE bar='1H' AND inst_id='{symbol}' ORDER BY ts
    """).fetchdf()
    con.close()
    mkt['ts'] = pd.to_datetime(mkt['ts'])
    mkt = mkt.set_index('ts').sort_index()

    # 重采样 funding 到 1H
    fund_1h = fund['rate'].resample('1h').ffill()
    mkt['funding'] = fund_1h
    mkt['funding'] = mkt['funding'].ffill()
    mkt = mkt.dropna(subset=['funding', 'close'])

    return mkt


# ============================================================
# 信号生成
# ============================================================

def build_signal(df, factor_name, direction='auto', threshold_pct=20):
    """
    从因子生成交易信号。

    Args:
        df: DataFrame with 'funding' column
        factor_name: 因子名称
        direction: 'auto' (自动检测), 'long', 'short'
        threshold_pct: 分位数阈值 (top/bottom X%)
    """
    f = df['funding'].values

    if factor_name == 'funding_z_168h':
        # 7日 z-score
        fmean = pd.Series(f).rolling(168).mean().values
        fstd = pd.Series(f).rolling(168).std().values
        factor = (f - fmean) / (fstd + 1e-10)

    elif factor_name == 'funding_mr_168h':
        # 7日偏离均值
        fmean = pd.Series(f).rolling(168).mean().values
        factor = f - fmean

    elif factor_name == 'funding_mr_48h':
        # 2日偏离均值
        fmean = pd.Series(f).rolling(48).mean().values
        factor = f - fmean

    elif factor_name == 'funding_z_48h':
        # 2日 z-score
        fmean = pd.Series(f).rolling(48).mean().values
        fstd = pd.Series(f).rolling(48).std().values
        factor = (f - fmean) / (fstd + 1e-10)

    elif factor_name == 'funding_z_72h':
        # 3日 z-score
        fmean = pd.Series(f).rolling(72).mean().values
        fstd = pd.Series(f).rolling(72).std().values
        factor = (f - fmean) / (fstd + 1e-10)

    elif factor_name == 'funding_mom_24h':
        # 24h动量
        factor = pd.Series(f).diff(24).values

    elif factor_name == 'funding_mom_12h':
        # 12h动量
        factor = pd.Series(f).diff(12).values

    elif factor_name == 'funding_vol_168h':
        # 7日波动率
        factor = pd.Series(f).rolling(168).std().values

    elif factor_name == 'funding_vol_24h':
        # 24h波动率
        factor = pd.Series(f).rolling(24).std().values

    elif factor_name == 'funding_cumsum_48h':
        # 2日累积
        factor = pd.Series(f).rolling(48).sum().values

    elif factor_name == 'funding_cumsum_168h':
        # 7日累积
        factor = pd.Series(f).rolling(168).sum().values

    elif factor_name == 'funding_rank_168h':
        # 7日分位数
        factor = pd.Series(f).rolling(168).apply(
            lambda x: stats.percentileofscore(x, x.iloc[-1]) / 100, raw=False
        ).values

    elif factor_name == 'funding_extreme_0.0005':
        # 极端值
        factor = (np.abs(f) > 0.0005).astype(float)

    elif factor_name == 'funding_extreme_0.001':
        factor = (np.abs(f) > 0.001).astype(float)

    elif factor_name == 'funding_extreme_0.002':
        factor = (np.abs(f) > 0.002).astype(float)

    elif factor_name == 'funding_ret_corr_24h':
        # Funding-Return 相关性
        ret = np.zeros(len(f))
        ret[1:] = df['close'].values[1:] / df['close'].values[:-1] - 1
        factor = pd.Series(f).rolling(24).corr(pd.Series(ret)).values

    else:
        return None

    # 生成信号
    valid = factor[np.isfinite(factor)]
    if len(valid) < 100:
        return None

    low = np.percentile(valid, threshold_pct)
    high = np.percentile(valid, 100 - threshold_pct)

    signal = np.zeros(len(factor))
    if direction == 'auto':
        # 自动检测方向: 用 IC 的符号
        mask = np.isfinite(factor)
        if mask.sum() > 200:
            ic, _ = stats.spearmanr(factor[mask], df['close'].pct_change(24).values[mask])
            if ic > 0:
                signal[factor >= high] = 1
                signal[factor <= low] = -1
            else:
                signal[factor >= high] = -1
                signal[factor <= low] = 1
    elif direction == 'long':
        signal[factor >= high] = 1
        signal[factor <= low] = -1
    elif direction == 'short':
        signal[factor >= high] = -1
        signal[factor <= low] = 1

    return signal


# ============================================================
# 主流程
# ============================================================

def run_altdata_backtest():
    """对 top funding factors 跑回测。"""
    print("=" * 80)
    print("ALTERNATIVE DATA BACKTEST — Funding Rate Factors")
    print("=" * 80)

    # Top factors from pipeline
    top_factors = [
        ('SOL-USDT-SWAP', 'funding_mr_168h'),
        ('SOL-USDT-SWAP', 'funding_mr_48h'),
        ('SOL-USDT-SWAP', 'funding_rank_168h'),
        ('SOL-USDT-SWAP', 'funding_z_48h'),
        ('BTC-USDT-SWAP', 'funding_z_168h'),
        ('BTC-USDT-SWAP', 'funding_mr_168h'),
        ('BTC-USDT-SWAP', 'funding_mr_48h'),
        ('BTC-USDT-SWAP', 'funding_z_72h'),
        ('ETH-USDT-SWAP', 'funding_vol_168h'),
        ('ETH-USDT-SWAP', 'funding_mr_168h'),
        ('ETH-USDT-SWAP', 'funding_vol_24h'),
        ('ETH-USDT-SWAP', 'funding_cumsum_48h'),
    ]

    results = []

    for symbol, factor_name in top_factors:
        print(f"\n  {symbol} / {factor_name}...")

        # 加载数据
        df = load_and_merge(symbol)
        if len(df) < 500:
            print(f"    SKIP: insufficient data")
            continue

        # 生成信号
        signal = build_signal(df, factor_name, direction='auto', threshold_pct=20)
        if signal is None:
            print(f"    SKIP: signal generation failed")
            continue

        # 回测
        bt_df = df[['open', 'high', 'low', 'close']].copy()
        sig_series = pd.Series(signal, index=bt_df.index)

        engine = SLTPEngine(**ENGINE_PARAMS)
        try:
            stats_dict, trades, equity = engine.run(bt_df, sig_series)
        except Exception as e:
            print(f"    ERROR: {e}")
            continue

        # 计算 IC
        mask = np.isfinite(signal) & np.isfinite(df['close'].pct_change(24).values)
        if mask.sum() > 200:
            ic, _ = stats.spearmanr(signal[mask], df['close'].pct_change(24).values[mask])
        else:
            ic = 0

        print(f"    IC={ic:+.4f} PF={stats_dict['PF']:.2f} Sharpe={stats_dict['Sharpe']:.2f} "
              f"MDD={stats_dict['MDD%']:.1f}% Trades={stats_dict['Trades']} "
              f"WR={stats_dict['WR%']:.0f}% AnnRet={stats_dict['AnnRet%']:.1f}%")

        results.append({
            'symbol': symbol,
            'factor': factor_name,
            'ic': ic,
            'pf': stats_dict['PF'],
            'sharpe': stats_dict['Sharpe'],
            'mdd': stats_dict['MDD%'],
            'ann_ret': stats_dict['AnnRet%'],
            'trades': stats_dict['Trades'],
            'wr': stats_dict['WR%'],
        })

    # 汇总
    print("\n" + "=" * 80)
    print("BACKTEST RESULTS")
    print("=" * 80)

    # 按 Sharpe 排序
    results.sort(key=lambda x: x['sharpe'], reverse=True)

    print(f"\n{'Symbol':<20} {'Factor':<25} {'IC':>8} {'PF':>6} {'Sharpe':>8} {'MDD':>8} {'AnnRet':>8} {'Trades':>8} {'WR':>6}")
    print("-" * 110)
    for r in results:
        print(f"{r['symbol']:<20} {r['factor']:<25} {r['ic']:+.4f} {r['pf']:>6.2f} {r['sharpe']:>8.2f} "
              f"{r['mdd']:>7.1f}% {r['ann_ret']:>7.1f}% {r['trades']:>8} {r['wr']:>5.0f}%")

    # 保存报告
    ts_str = datetime.now().strftime('%Y%m%d_%H%M')
    report = {
        'timestamp': datetime.now().isoformat(),
        'engine_params': ENGINE_PARAMS,
        'results': results,
    }
    report_path = REPORT_DIR / f'altdata_bt_{ts_str}.json'
    with open(report_path, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    print(f"\nReport: {report_path}")

    return results


if __name__ == '__main__':
    run_altdata_backtest()
