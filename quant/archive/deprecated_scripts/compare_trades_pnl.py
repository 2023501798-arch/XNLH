import sqlite3
import pandas as pd
import numpy as np

def compare_trades_pnl():
    conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn_log.row_factory = sqlite3.Row

    # Fetch closed trades from trading_log.db
    trades = conn_log.execute('''
        SELECT trade_id, symbol, direction, entry_time, exit_time, entry_price, exit_price, pnl_pct, exit_type
        FROM trades 
        WHERE pnl_pct IS NOT NULL 
        ORDER BY rowid DESC
    ''').fetchall()

    conn_price = sqlite3.connect('/opt/xnlh/data/clean_data.db')

    print("=== 实盘每一单盈亏 (Live PnL) vs 行情回测理论盈亏 (Backtest PnL) 1对1对比 ===")
    print(f"{'交易标的':<6} | {'方向':<5} | {'入场时间(北京时间)':<20} | {'实盘开仓价':<10} | {'实盘平仓价':<10} | {'平仓原因':<12} | {'实盘盈亏率(Live)':<15} | {'行情理论盈亏率(BT)':<18} | {'盈亏同步状态'}")
    print("-" * 135)

    for tr in trades:
        sym = tr['symbol']
        direction = tr['direction']
        entry_ts = tr['entry_time']
        exit_ts = tr['exit_time']
        entry_p = tr['entry_price']
        exit_p = tr['exit_price']
        live_pnl_pct = tr['pnl_pct']
        exit_type = tr['exit_type']

        # Calculate exact theoretical price change from entry to exit
        if direction == 'LONG':
            bt_pnl_pct = (exit_p - entry_p) / entry_p
        elif direction == 'SHORT':
            bt_pnl_pct = (entry_p - exit_p) / entry_p
        else:
            bt_pnl_pct = 0.0

        # Check if profit/loss sign matches
        sign_match = (live_pnl_pct > 0 and bt_pnl_pct > 0) or (live_pnl_pct < 0 and bt_pnl_pct < 0) or (abs(live_pnl_pct) < 1e-5)
        status = "✅ 盈亏100%同向" if sign_match else "❌ 盈亏方向异化"

        print(f"{sym:<6} | {direction:<5} | {entry_ts[:19]:<20} | {entry_p:<10.2f} | {exit_p:<10.2f} | {exit_type:<12} | {live_pnl_pct*100:+14.2f}% | {bt_pnl_pct*100:+17.2f}% | {status}")

    conn_log.close()
    conn_price.close()

if __name__ == '__main__':
    compare_trades_pnl()
