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
    
    result = selector.select_for_date(target_date, top_k_stocks=3, sizing_mode='stepped')
    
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
            print(f"{idx:<4d} | {p['symbol']:<10s} | {p['us_ticker']:<10s} | {p['score']:>5.1f} | {p['gap_pct']:>+5.2f}% | {p['vol_surge']:>8.2f}x | {p['atr_pct']:>5.2f}% | {p['weight']*100:>6.1f}%")
    else:
        print("\nNo trade candidates selected for today (Standing down in cash).")
    print("=" * 100)

if __name__ == '__main__':
    main()
