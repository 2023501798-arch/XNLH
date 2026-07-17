"""
Fear & Greed Index Backtest
============================
用 FNG 作为情绪指标做回测。

发现:
    - FNG 65-75 → ETH 14d +5.62%, t=7.21
    - FNG 75+ → BTC 14d +4.06%, t=4.07
    - Funding Z < -1 → BTC 14d +1.12%, t=5.33

用法:
    python research/alpha_factory/fng_backtest.py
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
from datetime import datetime
from pathlib import Path

from backtest.engine import SLTPEngine


# ============================================================
# 配置
# ============================================================

REPORT_DIR = Path('D:/XNLH/quant/reports/altdata')
REPORT_DIR.mkdir(parents=True, exist_ok=True)

ENGINE_PARAMS = dict(
    fixed_sl=0.08,      # 8% 止损
    trailing_sl=0.05,   # 5% 移动止损
    take_profit=0.15,   # 15% 止盈
    pos_size=0.30,      # 30% 仓位
    fee=0.0002,
    slippage=0.0005,
    max_hold=336,       # 14天 = 336小时
    bars_per_year=2190,
    leverage=1.0,
)


# ============================================================
# 数据加载
# ============================================================

def load_fng():
    """加载 Fear & Greed Index。"""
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
    """加载 Funding Rate。"""
    conn = sqlite3.connect('D:/XNLH/data/funding_binance.db')
    fund = pd.read_sql('SELECT inst_id, ts, rate FROM funding_rate', conn)
    conn.close()
    fund['ts'] = pd.to_datetime(fund['ts'], format='ISO8601')
    fund['date'] = fund['ts'].dt.date
    return fund


def load_market(symbol):
    """加载 1H OHLCV。"""
    con = duckdb.connect('D:/XNLH/data/market_data_server.duckdb', read_only=True)
    df = con.execute(f"""
        SELECT ts, open, high, low, close, vol FROM klines
        WHERE bar='1H' AND inst_id='{symbol}' ORDER BY ts
    """).fetchdf()
    con.close()
    df['ts'] = pd.to_datetime(df['ts'])
    return df


# ============================================================
# 信号生成
# ============================================================

def build_fng_signal(market_df, fng, symbol, fng_lo=60, fng_hi=100):
    """
    用 FNG 生成交易信号。

    逻辑:
    - FNG 在 [fng_lo, fng_hi) 区间时 → 做多
    - 其他时候 → 不持仓
    """
    # 对齐 FNG 到 1H
    market_df = market_df.copy()
    market_df['date'] = market_df['ts'].dt.date
    market_df['fng'] = market_df['date'].map(fng['value'])
    market_df['fng'] = market_df['fng'].ffill()

    # 信号: FNG 在区间内 → 1, 否则 → 0
    signal = np.zeros(len(market_df))
    mask = (market_df['fng'] >= fng_lo) & (market_df['fng'] < fng_hi)
    signal[mask] = 1

    return signal, market_df


def build_funding_signal(market_df, funding_df, symbol, z_threshold=-1):
    """
    用 Funding Rate z-score 生成交易信号。

    逻辑:
    - Funding z < z_threshold → 做多 (空头拥挤，反弹)
    - 其他时候 → 不持仓
    """
    market_df = market_df.copy()
    sym_fund = funding_df[funding_df['inst_id'] == symbol].set_index('ts')['rate']
    fund_1h = sym_fund.resample('1h').ffill()

    market_df = market_df.set_index('ts')
    market_df['funding'] = fund_1h
    market_df['funding'] = market_df['funding'].ffill()
    market_df = market_df.reset_index()

    # Z-score
    f = market_df['funding'].values
    fmean = pd.Series(f).rolling(30*24).mean().values  # 30天
    fstd = pd.Series(f).rolling(30*24).std().values
    fng_z = (f - fmean) / (fstd + 1e-10)

    signal = np.zeros(len(market_df))
    signal[fng_z < z_threshold] = 1

    return signal, market_df


def build_combined_signal(market_df, fng, funding_df, symbol,
                          fng_lo=60, fng_hi=100, z_threshold=-1):
    """
    组合 FNG + Funding 信号。

    逻辑:
    - FNG 在区间 AND Funding z < threshold → 做多
    """
    fng_sig, _ = build_fng_signal(market_df, fng, symbol, fng_lo, fng_hi)
    fund_sig, df = build_funding_signal(market_df, funding_df, symbol, z_threshold)

    combined = np.zeros(len(market_df))
    combined[(fng_sig == 1) & (fund_sig == 1)] = 1

    return combined, df


# ============================================================
# 主流程
# ============================================================

def run_fng_backtest():
    """运行 FNG 回测。"""
    print("=" * 80)
    print("FEAR & GREED INDEX BACKTEST")
    print("=" * 80)

    # 加载数据
    print("\n[1] Loading data...")
    fng = load_fng()
    funding_df = load_funding()
    print(f"    FNG: {len(fng)} days")
    print(f"    Funding: {len(funding_df)} rows")

    # 测试配置
    test_configs = [
        # (symbol, signal_type, params, description)
        ('ETH-USDT-SWAP', 'fng', {'fng_lo': 65, 'fng_hi': 75}, 'ETH FNG 65-75'),
        ('ETH-USDT-SWAP', 'fng', {'fng_lo': 60, 'fng_hi': 80}, 'ETH FNG 60-80'),
        ('BTC-USDT-SWAP', 'fng', {'fng_lo': 70, 'fng_hi': 100}, 'BTC FNG 70+'),
        ('BTC-USDT-SWAP', 'fng', {'fng_lo': 65, 'fng_hi': 100}, 'BTC FNG 65+'),
        ('BTC-USDT-SWAP', 'funding', {'z_threshold': -1}, 'BTC FundZ<-1'),
        ('ETH-USDT-SWAP', 'funding', {'z_threshold': -1}, 'ETH FundZ<-1'),
        ('BTC-USDT-SWAP', 'combined', {'fng_lo': 70, 'fng_hi': 100, 'z_threshold': -1}, 'BTC FNG70+FundZ<-1'),
        ('ETH-USDT-SWAP', 'combined', {'fng_lo': 65, 'fng_hi': 75, 'z_threshold': -1}, 'ETH FNG65-75+FundZ<-1'),
    ]

    results = []

    for symbol, sig_type, params, desc in test_configs:
        print(f"\n  {desc}...")

        market_df = load_market(symbol)
        if len(market_df) < 1000:
            print(f"    SKIP: insufficient data")
            continue

        # 生成信号
        if sig_type == 'fng':
            signal, bt_df = build_fng_signal(market_df, fng, symbol, **params)
        elif sig_type == 'funding':
            signal, bt_df = build_funding_signal(market_df, funding_df, symbol, **params)
        elif sig_type == 'combined':
            signal, bt_df = build_combined_signal(market_df, fng, funding_df, symbol, **params)

        # 回测
        bt_df = bt_df[['open', 'high', 'low', 'close']].copy()
        bt_df.index = pd.to_datetime(market_df['ts'])
        sig_series = pd.Series(signal, index=bt_df.index)

        engine = SLTPEngine(**ENGINE_PARAMS)
        try:
            stats_dict, trades, equity = engine.run(bt_df, sig_series)
        except Exception as e:
            print(f"    ERROR: {e}")
            continue

        print(f"    PF={stats_dict['PF']:.2f} Sharpe={stats_dict['Sharpe']:.2f} "
              f"MDD={stats_dict['MDD%']:.1f}% Trades={stats_dict['Trades']} "
              f"WR={stats_dict['WR%']:.0f}% AnnRet={stats_dict['AnnRet%']:.1f}%")

        results.append({
            'desc': desc,
            'symbol': symbol,
            'signal': sig_type,
            'params': params,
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

    results.sort(key=lambda x: x['sharpe'], reverse=True)
    print(f"\n{'Description':<30} {'PF':>6} {'Sharpe':>8} {'MDD':>8} {'AnnRet':>8} {'Trades':>8} {'WR':>6}")
    print("-" * 80)
    for r in results:
        print(f"{r['desc']:<30} {r['pf']:>6.2f} {r['sharpe']:>8.2f} {r['mdd']:>7.1f}% "
              f"{r['ann_ret']:>7.1f}% {r['trades']:>8} {r['wr']:>5.0f}%")

    return results


if __name__ == '__main__':
    run_fng_backtest()
