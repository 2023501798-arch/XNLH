"""
Event Alpha Discovery
======================
发现事件驱动的 Alpha。

核心思路：
- 检测极端事件（大涨/大跌/波动率飙升）
- 测试事件后的价格行为
- 例如：BTC 4H 跌>5% → 未来 24h 平均收益？

用法:
    python research/discovery/event_alpha.py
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


def load_all_symbols(bar='4H'):
    """加载所有标的的 OHLCV 数据。"""
    conn = duckdb.connect(DB_PATH, read_only=True)
    df = conn.execute(f"""
        SELECT inst_id as symbol, ts as timestamp, open, high, low, close, vol
        FROM klines WHERE bar = '{bar}'
        ORDER BY inst_id, ts
    """).fetchdf()
    conn.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    return df


def test_event(df, symbol, event_col, event_threshold, forward_bars, direction='below'):
    """
    测试事件后的价格行为。

    Args:
        df: DataFrame
        symbol: 标的
        event_col: 事件列名（如 'ret_6h', 'vol_24h'）
        event_threshold: 事件阈值
        forward_bars: 前瞻期
        direction: 'below' (低于阈值) 或 'above' (高于阈值)

    Returns:
        dict with results
    """
    sym_df = df[df['symbol'] == symbol].sort_values('timestamp').reset_index(drop=True)

    if event_col not in sym_df.columns:
        return None

    # 计算 forward 收益
    sym_df['fwd_ret'] = sym_df['close'].pct_change(forward_bars).shift(-forward_bars)

    # 检测事件
    if direction == 'below':
        events = sym_df[sym_df[event_col] <= event_threshold]
    else:
        events = sym_df[sym_df[event_col] >= event_threshold]

    if len(events) < 10:
        return None

    # 事件后的收益
    event_returns = events['fwd_ret'].dropna()
    if len(event_returns) < 10:
        return None

    # 统计检验
    mean_ret = event_returns.mean()
    t_stat = mean_ret / (event_returns.std() / np.sqrt(len(event_returns)) + 1e-10)
    win_rate = (event_returns > 0).mean()

    return {
        'symbol': symbol,
        'event_col': event_col,
        'threshold': event_threshold,
        'direction': direction,
        'forward_bars': forward_bars,
        'mean_return': mean_ret * 100,
        't_stat': t_stat,
        'win_rate': win_rate * 100,
        'n_events': len(event_returns),
        'significant': abs(t_stat) > 2.0,
    }


def run_event_discovery():
    """运行 Event Alpha Discovery。"""
    print("=" * 70)
    print("  Event Alpha Discovery")
    print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 70)

    print("\nLoading data...")
    df = load_all_symbols('4H')
    symbols = df['symbol'].unique()
    print(f"Loaded {len(df)} rows, {len(symbols)} symbols")

    # 计算特征
    for sym in symbols:
        mask = df['symbol'] == sym
        sym_df = df[mask].sort_values('timestamp')
        df.loc[mask, 'ret_6h'] = sym_df['close'].pct_change(6)
        df.loc[mask, 'ret_24h'] = sym_df['close'].pct_change(24)
        df.loc[mask, 'vol_24h'] = sym_df['close'].pct_change().rolling(24).std()
        df.loc[mask, 'atr_pct'] = (sym_df['high'] - sym_df['low']).rolling(14).mean() / sym_df['close']

    # 定义事件
    events = [
        ('ret_6h', -0.03, 'below', '6h drop >3%'),
        ('ret_6h', -0.05, 'below', '6h drop >5%'),
        ('ret_24h', -0.05, 'below', '24h drop >5%'),
        ('ret_24h', -0.10, 'below', '24h drop >10%'),
        ('vol_24h', 0.03, 'above', 'volatility >3%'),
        ('vol_24h', 0.05, 'above', 'volatility >5%'),
    ]

    forward_periods = [6, 24]

    all_findings = []

    for event_col, threshold, direction, desc in events:
        for forward in forward_periods:
            print(f"\n{'='*70}")
            print(f"  {desc} → forward {forward}h")
            print(f"{'='*70}")
            print(f"{'Symbol':<15} {'MeanRet%':>10} {'WinRate':>10} {'t-stat':>8} {'N':>6}")
            print("-" * 55)

            for sym in sorted(symbols):
                result = test_event(df, sym, event_col, threshold, forward, direction)
                if result:
                    sig = '*' if result['significant'] else ''
                    sym_name = sym.split('-')[0]
                    print(f"{sym_name:<15} {result['mean_return']:>+10.3f} {result['win_rate']:>10.1f} {result['t_stat']:>8.2f} {sig} {result['n_events']:>6}")

                    if result['significant'] and abs(result['mean_return']) > 0.2:
                        all_findings.append({
                            'type': 'event',
                            'symbol': sym,
                            'event': desc,
                            'forward': forward,
                            'mean_return': result['mean_return'],
                            't_stat': result['t_stat'],
                            'win_rate': result['win_rate'],
                            'n_events': result['n_events'],
                        })

    # 总结
    print("\n" + "=" * 70)
    print("  Summary")
    print("=" * 70)

    if all_findings:
        print(f"\nFound {len(all_findings)} significant event patterns:")
        for f in all_findings:
            sym = f['symbol'].split('-')[0]
            print(f"  {sym} {f['event']} → {f['forward']}h: {f['mean_return']:+.3f}% (t={f['t_stat']:.2f}, n={f['n_events']})")
    else:
        print("\nNo significant event patterns found.")

    # 保存报告
    report_path = REPORT_DIR / f"event_alpha_{datetime.now().strftime('%Y%m%d_%H%M')}.md"
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write(f"# Event Alpha Discovery Report\n\n")
        f.write(f"**Date:** {datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n")

        for finding in all_findings:
            sym = finding['symbol'].split('-')[0]
            f.write(f"## {sym}: {finding['event']} → {finding['forward']}h\n\n")
            f.write(f"- Mean Return: {finding['mean_return']:+.3f}%\n")
            f.write(f"- t-stat: {finding['t_stat']:.2f}\n")
            f.write(f"- Win Rate: {finding['win_rate']:.1f}%\n")
            f.write(f"- N Events: {finding['n_events']}\n\n")

    print(f"\nReport saved: {report_path}")
    return all_findings


if __name__ == '__main__':
    run_event_discovery()
