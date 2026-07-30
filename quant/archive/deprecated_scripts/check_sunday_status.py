import sys
sys.path.insert(0, '/opt/xnlh')

import sqlite3
import pandas as pd

def check_sunday():
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')

    print("=== RECENT TRADES (最新成交与平仓) ===")
    df_trades = pd.read_sql('SELECT rowid, trade_id, symbol, direction, entry_price, exit_price, pnl, pnl_pct, reason, ts, signal_period FROM trades ORDER BY rowid DESC LIMIT 10', conn)
    print(df_trades.to_string())

    print("\n=== RECENT SIGNALS (最新信号) ===")
    df_signals = pd.read_sql('SELECT ts, symbol, direction, score, reason FROM signals ORDER BY rowid DESC LIMIT 10', conn)
    print(df_signals.to_string())

    print("\n=== PROCESSED SIGNALS (最新信号锁) ===")
    df_proc = pd.read_sql('SELECT id, symbol, direction, executed, execution_result FROM processed_signals ORDER BY rowid DESC LIMIT 10', conn)
    print(df_proc.to_string())

    conn.close()

    print("\n=== EXCHANGE BALANCE & POSITIONS (币安当前账户与持仓) ===")
    try:
        from trading.exchange import Exchange
        ex = Exchange(mode='real')
        bal = ex.get_balance()
        margin = bal.get('margin', 0) if bal else 0
        positions = ex.get_positions()
        print(f"  > 当前合约账户总权益: {margin:.2f} USDT")
        print(f"  > 当前活动持仓数量: {len(positions) if positions else 0}")
        if positions:
            for sym, pos in positions.items():
                entry = float(pos.get('entryPrice', 0))
                mark = float(pos.get('markPrice', 0))
                pnl = float(pos.get('unrealizedProfit', 0))
                side = pos.get('side')
                contracts = pos.get('contracts')
                print(f"    - [{sym}] 方向: {side.upper()}, 持仓量: {contracts}, 成本价: {entry:.4f}, 当前价: {mark:.4f}, 未实现盈亏: {pnl:+.4f} USDT")
    except Exception as e:
        print(f"  [ERROR] Exchange check failed: {e}")

if __name__ == '__main__':
    check_sunday()
