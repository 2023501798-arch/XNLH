"""
Alternative Data Resonance — 多因子共振检测
============================================
检测多个另类数据信号同时出现时的行情。

共振定义:
    1. Funding Rate 极端 (z > 1.5)
    2. Imbalance 极端 (> 0.7 或 < 0.3)
    3. OI 变化剧烈 (> 2σ)
    4. Buy Ratio 极端 (> 0.7 或 < 0.3)

当 2+ 个信号同时触发时，认为出现"共振"。

用法:
    python research/alpha_factory/altdata_resonance.py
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


# ============================================================
# 配置
# ============================================================

ORDERBOOK_DB = 'D:/XNLH/data/orderbook_local.db'
FUNDING_DB = 'D:/XNLH/data/funding_binance.db'
MARKET_DB = 'D:/XNLH/data/market_data_server.duckdb'
REPORT_DIR = Path('D:/XNLH/quant/reports/altdata')
REPORT_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# 数据加载
# ============================================================

def load_orderbook_data():
    """加载盘口数据。"""
    conn = sqlite3.connect(ORDERBOOK_DB)
    df = pd.read_sql('''
        SELECT symbol, timestamp, last_price, imbalance, buy_ratio,
               funding_rate, open_interest
        FROM snapshots
        ORDER BY symbol, timestamp
    ''', conn)
    conn.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'], format='mixed')
    return df


def load_funding_data():
    """加载 funding rate 数据。"""
    conn = sqlite3.connect(FUNDING_DB)
    df = pd.read_sql('SELECT inst_id, ts, rate FROM funding_rate ORDER BY inst_id, ts', conn)
    conn.close()
    df['ts'] = pd.to_datetime(df['ts'], format='ISO8601')
    return df


def load_market_data(symbol):
    """加载 OHLCV 数据。"""
    con = duckdb.connect(MARKET_DB, read_only=True)
    df = con.execute(f"""
        SELECT ts, open, high, low, close, vol FROM klines
        WHERE bar='1H' AND inst_id='{symbol}' ORDER BY ts
    """).fetchdf()
    con.close()
    df['ts'] = pd.to_datetime(df['ts'])
    return df


# ============================================================
# 信号检测
# ============================================================

def detect_resonance(ob_df, funding_df, symbol):
    """
    检测多因子共振。

    返回: DataFrame with resonance signals
    """
    # 获取该 symbol 的盘口数据
    sym_ob = ob_df[ob_df['symbol'] == symbol].copy()
    if len(sym_ob) < 100:
        return None

    sym_ob = sym_ob.set_index('timestamp').sort_index()

    # 计算各信号
    signals = pd.DataFrame(index=sym_ob.index)

    # 1. Imbalance 极端
    imb = sym_ob['imbalance'].values
    signals['imb_extreme'] = ((imb > 0.7) | (imb < 0.3)).astype(int)

    # 2. Buy Ratio 极端
    br = sym_ob['buy_ratio'].values
    signals['br_extreme'] = ((br > 0.7) | (br < 0.3)).astype(int)

    # 3. OI 变化 (如果有)
    if 'open_interest' in sym_ob.columns:
        oi = sym_ob['open_interest'].values
        oi_change = np.diff(oi, prepend=oi[0])
        oi_z = (oi_change - np.nanmean(oi_change)) / (np.nanstd(oi_change) + 1e-10)
        signals['oi_extreme'] = (np.abs(oi_z) > 2).astype(int)
    else:
        signals['oi_extreme'] = 0

    # 4. Funding Rate (从 funding_df 获取)
    # 由于 funding 是 8H 一次，需要对齐到盘口时间
    sym_fund = funding_df[funding_df['inst_id'] == symbol.replace('/USDT:USDT', '-USDT-SWAP')]
    if len(sym_fund) > 0:
        sym_fund = sym_fund.set_index('ts').sort_index()
        # 重采样到 1H
        fund_1h = sym_fund['rate'].resample('1h').ffill()
        # 计算 z-score
        fund_z = (fund_1h - fund_1h.rolling(48).mean()) / (fund_1h.rolling(48).std() + 1e-10)
        # 对齐到盘口时间
        signals['funding_z'] = fund_z.reindex(signals.index, method='ffill')
        signals['funding_extreme'] = (np.abs(signals['funding_z']) > 1.5).astype(int)
    else:
        signals['funding_extreme'] = 0

    # 5. 综合共振信号
    signals['resonance_count'] = (signals['imb_extreme'] + signals['br_extreme'] +
                                   signals['oi_extreme'] + signals['funding_extreme'])
    signals['resonance'] = (signals['resonance_count'] >= 2).astype(int)

    # 计算前向收益
    price = sym_ob['last_price'].values
    fwd_ret = np.full(len(price), np.nan)
    for fw in [1, 2, 4, 8, 24]:
        if fw < len(price):
            fwd_ret[:-fw] = price[fw:] / price[:-fw] - 1
        signals[f'fwd_{fw}h'] = fwd_ret

    return signals


# ============================================================
# 分析
# ============================================================

def analyze_resonance(signals, symbol):
    """分析共振信号的预测能力。"""
    results = {}

    for signal_name in ['imb_extreme', 'br_extreme', 'oi_extreme', 'funding_extreme', 'resonance']:
        sig = signals[signal_name].values
        n_triggered = np.sum(sig == 1)
        if n_triggered < 10:
            continue

        for fwd_col in ['fwd_1h', 'fwd_2h', 'fwd_4h', 'fwd_8h', 'fwd_24h']:
            fwd = signals[fwd_col].values
            mask = (sig == 1) & np.isfinite(fwd)
            if mask.sum() < 10:
                continue

            triggered_ret = fwd[mask]
            all_ret = fwd[np.isfinite(fwd)]

            # 统计检验
            t_stat, p_val = stats.ttest_1samp(triggered_ret, 0)

            # 效果量
            mean_ret = np.mean(triggered_ret)
            std_ret = np.std(triggered_ret)
            win_rate = np.mean(triggered_ret > 0)

            # 对比: 非触发时的收益
            non_triggered_mask = (sig == 0) & np.isfinite(fwd)
            non_triggered_ret = fwd[non_triggered_mask]
            mean_non_triggered = np.mean(non_triggered_ret) if len(non_triggered_ret) > 0 else 0

            # 多空收益差
            ls_ret = mean_ret - mean_non_triggered

            results[f'{signal_name}_{fwd_col}'] = {
                'signal': signal_name,
                'fwd': fwd_col,
                'n_triggered': int(n_triggered),
                'mean_ret': float(mean_ret),
                'std_ret': float(std_ret),
                'win_rate': float(win_rate),
                't_stat': float(t_stat),
                'p_val': float(p_val),
                'ls_ret': float(ls_ret),
                'mean_non_triggered': float(mean_non_triggered),
            }

    return results


# ============================================================
# 主流程
# ============================================================

def run_resonance_analysis():
    """运行共振分析。"""
    print("=" * 80)
    print("ALTERNATIVE DATA RESONANCE ANALYSIS")
    print("=" * 80)

    # 1. 加载数据
    print("\n[1] Loading data...")
    ob_df = load_orderbook_data()
    funding_df = load_funding_data()
    print(f"    Orderbook: {len(ob_df)} rows")
    print(f"    Funding: {len(funding_df)} rows")

    # 2. 分析每个 symbol
    print("\n[2] Analyzing resonance...")
    all_results = {}

    symbols = ob_df['symbol'].unique()
    for symbol in symbols:
        print(f"\n  === {symbol} ===")
        signals = detect_resonance(ob_df, funding_df, symbol)
        if signals is None:
            print(f"    SKIP: insufficient data")
            continue

        results = analyze_resonance(signals, symbol)
        all_results[symbol] = results

        # 打印显著结果
        for key, r in results.items():
            if r['p_val'] < 0.05 and abs(r['mean_ret']) > 0.001:
                print(f"    ✓ {r['signal']}_{r['fwd']}: "
                      f"ret={r['mean_ret']:+.4f} wr={r['win_rate']:.0%} "
                      f"t={r['t_stat']:.2f} p={r['p_val']:.4f} "
                      f"n={r['n_triggered']} ls={r['ls_ret']:+.4f}")

    # 3. 汇总
    print("\n" + "=" * 80)
    print("RESONANCE SUMMARY")
    print("=" * 80)

    # 收集所有显著结果
    significant = []
    for symbol, results in all_results.items():
        for key, r in results.items():
            if r['p_val'] < 0.05 and abs(r['mean_ret']) > 0.001:
                significant.append({
                    'symbol': symbol,
                    **r,
                })

    # 按 |t_stat| 排序
    significant.sort(key=lambda x: abs(x['t_stat']), reverse=True)

    print(f"\nSignificant signals (p < 0.05, |ret| > 0.1%):")
    print(f"{'Symbol':<20} {'Signal':<15} {'Fwd':<8} {'Ret':>8} {'WR':>6} {'t-stat':>8} {'p-val':>8} {'N':>6} {'LS':>8}")
    print("-" * 90)
    for r in significant[:30]:
        print(f"{r['symbol']:<20} {r['signal']:<15} {r['fwd']:<8} "
              f"{r['mean_ret']:+.4f} {r['win_rate']:>5.0%} {r['t_stat']:>8.2f} "
              f"{r['p_val']:>8.4f} {r['n_triggered']:>6} {r['ls_ret']:+.4f}")

    # 4. 保存报告
    ts_str = datetime.now().strftime('%Y%m%d_%H%M')
    report = {
        'timestamp': datetime.now().isoformat(),
        'symbols_analyzed': len(all_results),
        'significant_signals': len(significant),
        'results': all_results,
        'top_signals': significant[:50],
    }
    report_path = REPORT_DIR / f'resonance_{ts_str}.json'
    with open(report_path, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    print(f"\nReport: {report_path}")

    return all_results


if __name__ == '__main__':
    run_resonance_analysis()
