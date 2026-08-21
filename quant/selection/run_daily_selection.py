# -*- coding: utf-8 -*-
"""
每日选标命令行运行器 (Daily Universe Selection CLI)
===================================================
用法:
  python d:/XNLH/quant/selection/run_daily_selection.py [YYYY-MM-DD]
"""

import sys
import os
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from selection.universe_selector import UniverseSelector

def main():
    selector = UniverseSelector()
    
    if len(sys.argv) > 1:
        target_date = datetime.strptime(sys.argv[1], '%Y-%m-%d').date()
    else:
        # 默认使用最新交易日
        target_date = datetime(2026, 8, 18).date()
        
    print("=" * 100)
    print(f"       XNLH UNIVERSE SELECTION ENGINE (DATE: {target_date})")
    print("=" * 100)
    
    # Wave 2.5 修复: sizing_mode 合法值 'aggressive_stepped' (旧 'stepped' 使 picks 无 weight 键)
    result = selector.select_for_date(target_date, top_k_stocks=3, sizing_mode='aggressive_stepped')
    
    print(f"Decision Status : {result['status']}")
    if result.get('decision_time_bjt'):
        print(f"Decision Time   : {result['decision_time_bjt']} BJT (NYSE_OPEN - 31min, ZERO LOOKAHEAD)")
    if result.get('leading_sectors'):
        print(f"Leading Sectors : {result['leading_sectors']}")
    if result.get('reason'):
        print(f"Reason          : {result['reason']}")
        
    picks = result.get('picks', [])
    if picks:
        print(f"\nFinal Selected Weapons ({len(picks)} Top Stocks):")
        print(f"{'Rank':<4s} | {'Symbol':<10s} | {'US Ticker':<10s} | {'Score':<6s} | {'Gap %':<7s} | {'Vol Surge':<10s} | {'ATR %':<7s} | {'Alloc Weight'}")
        print("-" * 100)
        for idx, p in enumerate(picks, 1):
            # Wave 2.5 修复: pick 字典无 us_ticker 键 → 用 symbol; weight 缺失兜底 0.0
            us_tk = p.get('us_ticker', p.get('symbol', '-'))
            w = p.get('weight', 0.0) or 0.0
            print(f"{idx:<4d} | {p['symbol']:<10s} | {us_tk:<10s} | {p.get('score', 0.0):>5.1f} | {p.get('gap_pct', 0.0):>+5.2f}% | {p.get('vol_surge', 0.0):>8.2f}x | {p.get('atr_pct', 0.0):>5.2f}% | {w*100:>6.1f}%")
    else:
        print("\nNo trade candidates selected for today (Standing down in cash).")
    print("=" * 100)

if __name__ == '__main__':
    main()
