"""
Resonance Backtest — FNG + 跨资产相关性共振回测
================================================
信号: FNG > 65 AND BTC/ETH 14日相关性 > 0.8
方向: 做多 BTC 和 ETH

用法:
    python research/alpha_factory/resonance_backtest.py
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
from alpha.registry import AlphaRegistry


# ============================================================
# 配置
# ============================================================

REPORT_DIR = Path('D:/XNLH/quant/reports/altdata')
REPORT_DIR.mkdir(parents=True, exist_ok=True)

ENGINE_PARAMS = dict(
    fixed_sl=0.08,
    trailing_sl=0.05,
    take_profit=0.15,
    pos_size=0.30,
    fee=0.0002,
    slippage=0.0005,
    max_hold=336,
    bars_per_year=2190,
    leverage=1.0,
)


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


def load_market(symbol):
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

def build_resonance_signal(symbol, fng):
    """
    共振信号: FNG > 65 AND BTC/ETH 相关性 > 0.8

    逻辑:
    1. 计算 BTC/ETH 日收益率
    2. 计算 14 日滚动相关性
    3. FNG > 65 AND corr > 0.8 → 做多
    """
    # 加载 BTC 和 ETH 日线
    con = duckdb.connect('D:/XNLH/data/market_data_server.duckdb', read_only=True)
    btc = con.execute("""SELECT ts, close FROM klines WHERE bar='1D' AND inst_id='BTC-USDT-SWAP' ORDER BY ts""").fetchdf()
    eth = con.execute("""SELECT ts, close FROM klines WHERE bar='1D' AND inst_id='ETH-USDT-SWAP' ORDER BY ts""").fetchdf()
    con.close()

    btc['ts'] = pd.to_datetime(btc['ts'])
    eth['ts'] = pd.to_datetime(eth['ts'])
    btc['date'] = btc['ts'].dt.date
    eth['date'] = eth['ts'].dt.date
    btc = btc.set_index('date').sort_index()
    eth = eth.set_index('date').sort_index()

    # 日收益率
    btc['ret'] = btc['close'].pct_change()
    eth['ret'] = eth['close'].pct_change()

    # 14日滚动相关性
    corr_14d = btc['ret'].rolling(14).corr(eth['ret'])
    corr_14d = corr_14d[~corr_14d.index.duplicated(keep='last')]

    # FNG
    fng_values = fng['value']
    fng_values = fng_values[~fng_values.index.duplicated(keep='last')]

    # 加载目标 symbol 的 1H 数据
    market_df = load_market(symbol)
    market_df['date'] = market_df['ts'].dt.date

    # 对齐日频信号到小时频
    market_df = market_df.set_index('ts')
    market_df['fng'] = market_df['date'].map(fng_values)
    market_df['fng'] = market_df['fng'].ffill()
    market_df['corr_14d'] = market_df['date'].map(corr_14d)
    market_df['corr_14d'] = market_df['corr_14d'].ffill()

    # 信号: FNG > 65 AND corr > 0.8
    signal = np.zeros(len(market_df))
    mask = (market_df['fng'] > 65) & (market_df['corr_14d'] > 0.8)
    signal[mask] = 1

    return signal, market_df.reset_index()


# ============================================================
# 主流程
# ============================================================

def run_resonance_backtest():
    print("=" * 80)
    print("RESONANCE BACKTEST — FNG > 65 + BTC/ETH Corr > 0.8")
    print("=" * 80)

    # 加载 FNG
    print("\n[1] Loading FNG...")
    fng = load_fng()
    print(f"    {len(fng)} days")

    # 测试每个 symbol
    results = []
    registry = AlphaRegistry()

    for symbol in ['BTC-USDT-SWAP', 'ETH-USDT-SWAP']:
        print(f"\n[2] {symbol}...")

        signal, market_df = build_resonance_signal(symbol, fng)

        # 回测
        bt_df = market_df[['open', 'high', 'low', 'close']].copy()
        bt_df.index = pd.to_datetime(market_df['ts'])
        sig_series = pd.Series(signal, index=bt_df.index)

        n_triggered = (signal == 1).sum()
        print(f"    Signal triggered: {n_triggered} bars ({n_triggered/len(signal)*100:.1f}%)")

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
            'symbol': symbol,
            'pf': stats_dict['PF'],
            'sharpe': stats_dict['Sharpe'],
            'mdd': stats_dict['MDD%'],
            'ann_ret': stats_dict['AnnRet%'],
            'trades': stats_dict['Trades'],
            'wr': stats_dict['WR%'],
            'n_triggered': int(n_triggered),
        })

        # 注册
        alpha_name = f"resonance_fng_corr_{symbol[:3].lower()}"
        try:
            alpha = registry.register(
                name=alpha_name,
                type='resonance',
                description=f"Resonance: FNG>65 + BTC/ETH corr>0.8 for {symbol}. PF={stats_dict['PF']:.2f}, Sharpe={stats_dict['Sharpe']:.2f}",
            )
            registry.record_metrics(
                alpha.id,
                ic=0,
                pf=stats_dict['PF'],
                sharpe=stats_dict['Sharpe'],
                mdd=stats_dict['MDD%'] / 100,
                win_rate=stats_dict['WR%'] / 100,
                trades=stats_dict['Trades'],
            )
            if stats_dict['PF'] > 1.2 and stats_dict['Sharpe'] > 0.3:
                registry.update_status(alpha.id, 'validated', f"Resonance backtest passed")
                print(f"    Registered as validated: {alpha_name}")
            else:
                print(f"    Registered as candidate: {alpha_name}")
        except Exception as e:
            print(f"    Registry error: {e}")

    # 汇总
    print("\n" + "=" * 80)
    print("RESONANCE BACKTEST RESULTS")
    print("=" * 80)

    for r in results:
        print(f"\n  {r['symbol']}:")
        print(f"    PF: {r['pf']:.2f}")
        print(f"    Sharpe: {r['sharpe']:.2f}")
        print(f"    MDD: {r['mdd']:.1f}%")
        print(f"    AnnRet: {r['ann_ret']:.1f}%")
        print(f"    Trades: {r['trades']}")
        print(f"    WR: {r['wr']:.0f}%")
        print(f"    Signal bars: {r['n_triggered']}")

    # 保存报告
    ts_str = datetime.now().strftime('%Y%m%d_%H%M')
    report = {
        'timestamp': datetime.now().isoformat(),
        'signal': 'FNG > 65 + BTC/ETH 14d corr > 0.8',
        'engine_params': ENGINE_PARAMS,
        'results': results,
    }
    report_path = REPORT_DIR / f'resonance_bt_{ts_str}.json'
    with open(report_path, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    print(f"\nReport: {report_path}")

    return results


if __name__ == '__main__':
    run_resonance_backtest()
