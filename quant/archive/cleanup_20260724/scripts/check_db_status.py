import sqlite3
import os
from trading.drawdown_monitor import drawdown_monitor

def main():
    db_path = '/opt/xnlh/data/trading_log.db'
    if not os.path.exists(db_path):
        db_path = 'data/trading_log.db'
        
    print(f"Database: {db_path}")
    conn = sqlite3.connect(db_path)
    
    # 1. Check trades PNL
    rows = conn.execute("SELECT ts, pnl, fee_total FROM trades ORDER BY rowid DESC LIMIT 5").fetchall()
    print("\n--- Recent Trades PnL ---")
    for r in rows:
        print(f"TS: {r[0]} | PnL: {r[1]} | Fee: {r[2]}")
        
    # 2. Check drawdown monitor status
    print("\n--- Drawdown Monitor ---")
    # Drawdown monitor updates consecutive losses from database automatically
    drawdown_monitor._update_consecutive_losses()
    print(f"Consecutive Losses: {drawdown_monitor.consecutive_losses} / {drawdown_monitor.max_consecutive_losses}")
    
    # 3. Check calculated deposits and yield metrics
    # Simulate app.py logic
    row = conn.execute("SELECT value FROM shadow_state WHERE key='capital'").fetchone()
    base_capital = row[0] if row else 500
    
    row_pnl = conn.execute("SELECT SUM(pnl) FROM trades").fetchone()
    total_realized_pnl = row_pnl[0] if (row_pnl and row_pnl[0] is not None) else 0.0
    
    total_deposits = base_capital - total_realized_pnl
    if total_deposits <= 0:
        total_deposits = base_capital
        
    total_return_pct = (total_realized_pnl / total_deposits) * 100 if total_deposits > 0 else 0
    
    print("\n--- Dashboard Metrics ---")
    print(f"Current Balance (Binance Equity): {base_capital} USDT")
    print(f"Total Realized PnL: {total_realized_pnl} USDT")
    print(f"Calculated Net Deposits: {total_deposits} USDT")
    print(f"Calculated Total Yield: {total_return_pct:.4f}%")
    
    conn.close()

if __name__ == '__main__':
    main()
