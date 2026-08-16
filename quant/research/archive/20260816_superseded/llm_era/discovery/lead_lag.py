"""
Lead-Lag Discovery
===================
发现跨市场领先滞后关系。

核心思路：
- 测试 A 的收益是否预测 B 的未来收益
- 例如：BTC 大跌 → ETH 12h 后跟跌？
- 例如：NVDA 大涨 → BTC 4h 后跟涨？

用法:
    python research/discovery/lead_lag.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb
import pandas as pd
import numpy as np
from scipy import stats
from datetime import datetime
from pathlib import Path


DB_PATH = 'D:/XNLH/data/market_data.duckdb'
REPORT_DIR = Path('D:/XNLH/quant/reports/discovery')
REPORT_DIR.mkdir(parents=True, exist_ok=True)


def load_symbols(symbols, bar='4H'):
    """加载指定标的的 OHLCV 数据。"""
    conn = duckdb.connect(DB_PATH, read_only=True)
    placeholders = ','.join([f"'{s}'" for s in symbols])
    df = conn.execute(f"""
        SELECT inst_id as symbol, ts as timestamp, close
        FROM klines WHERE bar = '{bar}' AND inst_id IN ({placeholders})
        ORDER BY inst_id, ts
    """).fetchdf()
    conn.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    return df


def test_lead_lag(df, leader, lagger, lookback=6, forward=6, threshold=None):
    """
    测试 leader → lagger 的领先滞后关系。

    Args:
        df: DataFrame with symbol, timestamp, close
        leader: 领先标的
        lagger: 滞后标的
        lookback: 领先标的的回看期
        forward: 滞后标的的前瞻期
        threshold: 阈值（可选，用于极端事件）

    Returns:
        dict with IC, significance, etc.
    """
    leader_df = df[df['symbol'] == leader].sort_values('timestamp').reset_index(drop=True)
    lagger_df = df[df['symbol'] == lagger].sort_values('timestamp').reset_index(drop=True)

    # 对齐时间戳
    merged = pd.merge(
        leader_df[['timestamp', 'close']].rename(columns={'close': 'leader_close'}),
        lagger_df[['timestamp', 'close']].rename(columns={'close': 'lagger_close'}),
        on='timestamp',
        how='inner',
    )

    if len(merged) < 100:
        return None

    # 计算 leader 的 lookback 收益
    merged['leader_ret'] = merged['leader_close'].pct_change(lookback)

    # 计算 lagger 的 forward 收益
    merged['lagger_fwd'] = merged['lagger_close'].pct_change(forward).shift(-forward)

    # 如果有阈值，只看极端事件
    if threshold is not None:
        mask = merged['leader_ret'].abs() >= threshold
        merged = merged[mask]

    # 计算 IC
    valid = merged[['leader_ret', 'lagger_fwd']].dropna()
    if len(valid) < 30:
        return None

    ic, p_value = stats.spearmanr(valid['leader_ret'], valid['lagger_fwd'])

    return {
        'leader': leader,
        'lagger': lagger,
        'lookback': lookback,
        'forward': forward,
        'threshold': threshold,
        'ic': round(ic, 6),
        'p_value': round(p_value, 6),
        'n': len(valid),
        'significant': p_value < 0.05,
    }


def run_lead_lag_discovery():
    """运行 Lead-Lag Discovery。"""
    print("=" * 70)
    print("  Lead-Lag Discovery")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 70)

    # 加载数据
    symbols = ['BTC-USDT-SWAP', 'ETH-USDT-SWAP', 'SOL-USDT-SWAP']
    print(f"\nLoading data for {symbols}...")
    df = load_symbols(symbols, '4H')
    print(f"Loaded {len(df)} rows, {df['symbol'].nunique()} symbols")

    # 测试所有 leader-lagger 组合
    pairs = [
        ('BTC-USDT-SWAP', 'ETH-USDT-SWAP'),
        ('BTC-USDT-SWAP', 'SOL-USDT-SWAP'),
        ('ETH-USDT-SWAP', 'SOL-USDT-SWAP'),
        ('ETH-USDT-SWAP', 'BTC-USDT-SWAP'),
        ('SOL-USDT-SWAP', 'BTC-USDT-SWAP'),
        ('SOL-USDT-SWAP', 'ETH-USDT-SWAP'),
    ]

    configs = [
        (6, 6, '6h→6h'),
        (6, 24, '6h→24h'),
        (24, 6, '24h→6h'),
        (24, 24, '24h→24h'),
    ]

    all_findings = []

    for lookback, forward, desc in configs:
        print(f"\n{'='*70}")
        print(f"  {desc}")
        print(f"{'='*70}")
        print(f"{'Pair':<30} {'IC':>8} {'p-value':>10} {'N':>8} {'Sig':>5}")
        print("-" * 65)

        for leader, lagger in pairs:
            result = test_lead_lag(df, leader, lagger, lookback, forward)
            if result:
                sig = '*' if result['significant'] else ''
                pair_name = f"{leader.split('-')[0]} → {lagger.split('-')[0]}"
                print(f"{pair_name:<30} {result['ic']:>+8.4f} {result['p_value']:>10.6f} {result['n']:>8} {sig:>5}")

                if result['significant'] and abs(result['ic']) > 0.02:
                    all_findings.append({
                        'type': 'lead_lag',
                        'leader': leader,
                        'lagger': lagger,
                        'lookback': lookback,
                        'forward': forward,
                        'ic': result['ic'],
                        'p_value': result['p_value'],
                        'n': result['n'],
                        'desc': desc,
                    })

    # 极端事件测试
    print(f"\n{'='*70}")
    print("  Extreme Events (leader move > 3%)")
    print(f"{'='*70}")
    print(f"{'Pair':<30} {'IC':>8} {'p-value':>10} {'N':>8} {'Sig':>5}")
    print("-" * 65)

    for leader, lagger in pairs:
        result = test_lead_lag(df, leader, lagger, 6, 24, threshold=0.03)
        if result:
            sig = '*' if result['significant'] else ''
            pair_name = f"{leader.split('-')[0]} → {lagger.split('-')[0]}"
            print(f"{pair_name:<30} {result['ic']:>+8.4f} {result['p_value']:>10.6f} {result['n']:>8} {sig:>5}")

            if result['significant'] and abs(result['ic']) > 0.02:
                all_findings.append({
                    'type': 'lead_lag_extreme',
                    'leader': leader,
                    'lagger': lagger,
                    'lookback': 6,
                    'forward': 24,
                    'threshold': 0.03,
                    'ic': result['ic'],
                    'p_value': result['p_value'],
                    'n': result['n'],
                    'desc': f'extreme 6h→24h (>{3}%)',
                })

    # 总结
    print("\n" + "=" * 70)
    print("  Summary")
    print("=" * 70)

    if all_findings:
        print(f"\nFound {len(all_findings)} significant lead-lag patterns:")
        for f in all_findings:
            leader = f['leader'].split('-')[0]
            lagger = f['lagger'].split('-')[0]
            direction = 'leads' if f['ic'] > 0 else 'contrarian'
            print(f"  {leader} → {lagger}: IC={f['ic']:+.4f} ({f['desc']}, {direction})")
    else:
        print("\nNo significant lead-lag patterns found.")

    # 保存报告
    report_path = REPORT_DIR / f"lead_lag_{datetime.now().strftime('%Y%m%d_%H%M')}.md"
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(f"# Lead-Lag Discovery Report\n\n")
        f.write(f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n")

        for finding in all_findings:
            leader = finding['leader'].split('-')[0]
            lagger = finding['lagger'].split('-')[0]
            f.write(f"## {leader} → {lagger} ({finding['desc']})\n\n")
            f.write(f"- IC: {finding['ic']:+.4f}\n")
            f.write(f"- p-value: {finding['p_value']:.6f}\n")
            f.write(f"- N: {finding['n']}\n\n")

    print(f"\nReport saved: {report_path}")
    return all_findings


if __name__ == '__main__':
    run_lead_lag_discovery()
