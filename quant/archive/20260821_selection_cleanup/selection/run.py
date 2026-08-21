"""
Selection Rotation — 入口脚本
==============================
用法:
    python run.py scan        # 扫描板块排名
    python run.py select      # 执行完整选股流程
    python run.py backtest    # 回测轮动策略
"""

import sys
import json
from datetime import datetime


def cmd_scan():
    """板块扫描"""
    from sector_screener import get_top_sectors
    result = get_top_sectors(3)
    print(f"\nDone. {len(result)} sectors ranked.")


def cmd_select():
    """完整选股"""
    from rotation_engine import run_rotation
    result = run_rotation()
    print(f"\n{'='*60}")
    print(f"Selection complete: {result['n_total']} stocks selected")
    print(f"Top sectors: {', '.join(result['top_sectors'])}")
    print(f"{'='*60}")


def cmd_backtest():
    """回测"""
    from backtest import backtest_rotation
    result = backtest_rotation()
    if result:
        print(f"\nBacktest complete. See above for results.")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1].lower()
    if cmd == 'scan':
        cmd_scan()
    elif cmd == 'select':
        cmd_select()
    elif cmd == 'backtest':
        cmd_backtest()
    else:
        print(f"Unknown command: {cmd}")
        print(__doc__)
        sys.exit(1)


if __name__ == '__main__':
    main()
