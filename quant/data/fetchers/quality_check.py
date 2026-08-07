"""
数据质量检查器

在分析任何数据之前运行，确保数据质量。
检查:
1. 拆股/合股 (价格突变)
2. 缺失数据 (gap)
3. 异常值 (outlier)
4. 时间连续性
5. 价格合理性

用法:
    python data/quality_check.py --symbol SPCX
    python data/quality_check.py --symbol BTC --timeframe 1H
    python data/quality_check.py --all
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import duckdb
import pandas as pd
import numpy as np
from pathlib import Path

DB_PATH = 'D:/XNLH/data/market_data.duckdb'


def check_split(df, name, threshold=0.3):
    """检查拆股/合股 (价格突变 >30%)"""
    close = df['close']
    pct_change = close.pct_change().abs()
    splits = pct_change[pct_change > threshold]

    if len(splits) > 0:
        print(f'  [SPLIT] {name}: {len(splits)} price jumps >{threshold*100:.0f}%')
        for idx, val in splits.head(5).items():
            pct = pct_change.loc[idx] * 100
            print(f'    {idx}: {pct:+.1f}%')
        return True
    return False


def check_gaps(df, name, max_gap_hours=6):
    """检查数据缺失"""
    if len(df) < 2:
        return False

    time_diffs = pd.Series(df.index).diff().dropna()
    max_gap = time_diffs.max()
    median_gap = time_diffs.median()

    # 检查是否有超过预期的 gap
    if hasattr(max_gap, 'total_seconds'):
        max_hours = max_gap.total_seconds() / 3600
        if max_hours > max_gap_hours:
            print(f'  [GAP] {name}: max gap = {max_hours:.0f}h (threshold: {max_gap_hours}h)')
            return True
    return False


def check_outliers(df, name, z_threshold=10):
    """检查异常值 (价格 z-score > 10)"""
    close = df['close']
    z = (close - close.mean()) / (close.std() + 1e-10)
    outliers = z.abs() > z_threshold

    if outliers.sum() > 0:
        print(f'  [OUTLIER] {name}: {outliers.sum()} price outliers (z>{z_threshold})')
        return True
    return False


def check_monotonic(df, name):
    """检查时间戳是否单调递增"""
    if not df.index.is_monotonic_increasing:
        print(f'  [ORDER] {name}: timestamps not monotonically increasing')
        return True
    return False


def check_duplicates(df, name):
    """检查重复时间戳"""
    dups = df.index.duplicated().sum()
    if dups > 0:
        print(f'  [DUP] {name}: {dups} duplicate timestamps')
        return True
    return False


def check_price_range(df, name):
    """检查价格合理性 (不能为 0 或负数)"""
    close = df['close']
    if (close <= 0).any():
        print(f'  [PRICE] {name}: {(close <= 0).sum()} zero/negative prices')
        return True
    return False


def check_volume(df, name):
    """检查成交量 (不能全为 0)"""
    if 'vol' in df.columns:
        vol = df['vol']
        if (vol == 0).all():
            print(f'  [VOL] {name}: all volumes are zero')
            return True
    return False


def check_all(df, name):
    """运行所有检查"""
    issues = []
    issues.append(check_split(df, name))
    issues.append(check_gaps(df, name))
    issues.append(check_outliers(df, name))
    issues.append(check_monotonic(df, name))
    issues.append(check_duplicates(df, name))
    issues.append(check_price_range(df, name))
    issues.append(check_volume(df, name))
    return any(issues)


def check_spcx_split_date(df, name, split_date='2026-06-02'):
    """检查 SPCX 是否有拆股前数据"""
    if 'SPCX' in name.upper():
        before = df.index < pd.Timestamp(split_date)
        if before.any():
            count = before.sum()
            print(f'  [SPLIT_DATE] {name}: {count} rows before split date {split_date}')
            return True
    return False


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Data Quality Checker')
    parser.add_argument('--symbol', type=str, help='Symbol to check (BTC, SPCX, ETH, etc.)')
    parser.add_argument('--timeframe', type=str, default='1H', help='Timeframe')
    parser.add_argument('--all', action='store_true', help='Check all tables')
    args = parser.parse_args()

    con = duckdb.connect(DB_PATH, read_only=True)

    if args.all:
        tables = con.execute("SELECT table_name FROM information_schema.tables WHERE table_name NOT LIKE 'sqlite%'").fetchall()
        tables = [t[0] for t in tables]
    elif args.symbol:
        symbol = args.symbol.upper()
        if symbol.startswith('SPCX'):
            tables = [f'spcx_{args.timeframe}']
        else:
            inst_id = f'{symbol}-USDT-SWAP'
            tables = [f'klines']  # need to filter by inst_id
    else:
        print('Usage: python data/quality_check.py --symbol SPCX --timeframe 15m')
        print('       python data/quality_check.py --all')
        return

    print('=' * 60)
    print('  Data Quality Check')
    print('=' * 60)

    total_issues = 0

    for table_name in tables:
        try:
            if table_name == 'klines' and args.symbol:
                symbol = args.symbol.upper()
                inst_id = f'{symbol}-USDT-SWAP'
                df = con.execute(f"SELECT ts as timestamp, open, high, low, close, vol FROM klines WHERE inst_id='{inst_id}' AND bar='{args.timeframe}' ORDER BY ts").fetchdf()
                label = f'{symbol}_{args.timeframe}'
            else:
                df = con.execute(f'SELECT * FROM {table_name} ORDER BY timestamp').fetchdf()
                label = table_name

            if df.empty:
                print(f'\n  {label}: empty')
                continue

            df['timestamp'] = pd.to_datetime(df['timestamp'])
            df = df.set_index('timestamp')

            print(f'\n  [{label}] {len(df)} rows, {df.index[0]} ~ {df.index[-1]}')

            has_issue = check_all(df, label)
            has_issue = check_spcx_split_date(df, label) or has_issue

            if not has_issue:
                print(f'    OK - no issues found')
            else:
                total_issues += 1

        except Exception as e:
            print(f'\n  {table_name}: error - {e}')

    con.close()

    print()
    print('=' * 60)
    if total_issues == 0:
        print('  All checks passed')
    else:
        print(f'  {total_issues} table(s) have issues')
    print('=' * 60)


if __name__ == '__main__':
    main()
