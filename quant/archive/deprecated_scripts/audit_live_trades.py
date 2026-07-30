"""
Audit Live Server Trades
========================
Extracts and analyzes all live trades from trading_log.db over the past 7 days.
"""
import sqlite3
import json
import pandas as pd
from datetime import datetime, timedelta

def main():
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn.row_factory = sqlite3.Row

    print("=================== LIVE TRADES HISTORY (PAST 10 TRADES) ===================")
    trades = conn.execute('SELECT * FROM trades ORDER BY rowid DESC LIMIT 15').fetchall()
    
    if not trades:
        print("No trade records found in trading_log.db")
        return

    trade_list = [dict(t) for t in trades]
    df = pd.DataFrame(trade_list)
    
    for t in trade_list:
        pnl = t.get('pnl') or 0.0
        pnl_pct = (t.get('pnl_pct') or 0.0) * 100
        sign = "🟢 WIN " if pnl > 0 else "🔴 LOSS"
        print(f"[{t.get('entry_time', '')[:16]}] {t.get('symbol'):5s} {t.get('direction'):5s} | {sign} | PnL: {pnl:+6.2f} USDT ({pnl_pct:+5.2f}%) | Exit: {t.get('exit_type')}")

    win_count = sum(1 for t in trade_list if (t.get('pnl') or 0.0) > 0)
    loss_count = sum(1 for t in trade_list if (t.get('pnl') or 0.0) < 0)
    win_rate = (win_count / len(trade_list)) * 100 if trade_list else 0
    total_pnl = sum((t.get('pnl') or 0.0) for t in trade_list)

    print("\n=================== STATS FOR LAST 15 REAL TRADES ===================")
    print(f" Total Trades: {len(trade_list)}")
    print(f" Win Count:    {win_count}  |  Loss Count: {loss_count}")
    print(f" Win Rate:     {win_rate:.1f}%")
    print(f" Total PnL:    {total_pnl:+.2f} USDT")

if __name__ == '__main__':
    main()
