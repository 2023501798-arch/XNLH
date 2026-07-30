import os
import sys
import sqlite3
import pandas as pd
from datetime import datetime, timezone

# Ensure project root is in path
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '.')

def run_system_scan():
    print("=" * 60)
    print("      XNLH TRADING SYSTEM AUDIT & FULL SYSTEM SCAN      ")
    print(f"      Time: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print("=" * 60)
    
    data_dir = os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data' if os.path.exists('/opt/xnlh/data') else 'data')
    alpha_db = os.path.join(data_dir, 'alpha_os.db')
    trading_db = os.path.join(data_dir, 'trading_log.db')
    
    # 1. Check Database Files Existence
    print("\n[1. Database Assets & File Integrity]")
    print(f"  alpha_os.db: {'EXISTS (' + str(os.path.getsize(alpha_db)//1024) + ' KB)' if os.path.exists(alpha_db) else 'MISSING'}")
    print(f"  trading_log.db: {'EXISTS (' + str(os.path.getsize(trading_db)//1024) + ' KB)' if os.path.exists(trading_db) else 'MISSING'}")
    
    # 2. Check Latest Open Interest Data Timestamps
    print("\n[2. Open Interest Data Audit (alpha_os.db)]")
    if os.path.exists(alpha_db):
        conn = sqlite3.connect(alpha_db)
        symbols = ['BTC', 'HYPE', 'ZEC']
        for sym in symbols:
            row = conn.execute("SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT 1", (sym,)).fetchone()
            if row:
                print(f"  {sym}: Latest OI Timestamp = {row[0]} | Value = {row[1]:,.2f}")
            else:
                print(f"  {sym}: NO OI DATA FOUND!")
        conn.close()

    # 3. Test Alpha Engine Signal Generation
    print("\n[3. Alpha Engine Signal Audit]")
    try:
        from trading.alpha_engine import AlphaEngine
        engine = AlphaEngine(db_path=alpha_db)
        signals = engine.generate_signals(symbols)
        print(f"  Generated Signals Count: {len(signals)}")
        for s in signals:
            print(f"    -> Symbol: {s.symbol} | Direction: {s.direction.name} | Score: {s.score:.4f} | Reason: {s.reason}")
    except Exception as e:
        print(f"  [ERROR] AlphaEngine execution failed: {e}")
        
    # 4. Check Processed Signals & Recent Trades
    print("\n[4. Signal Locks & Database Records Audit (trading_log.db)]")
    if os.path.exists(trading_db):
        conn = sqlite3.connect(trading_db)
        conn.row_factory = sqlite3.Row
        
        # Check recent processed signals
        rows = conn.execute("SELECT * FROM processed_signals ORDER BY rowid DESC LIMIT 5").fetchall()
        print("  Recent Processed Signals:")
        if rows:
            for r in rows:
                print(f"    - ID: {r['id']} | Symbol: {r['symbol']} | Dir: {r['direction']} | Period: {r['signal_period']}")
        else:
            print("    (None found)")
            
        # Check recent completed trades
        trades = conn.execute("SELECT rowid, trade_id, symbol, direction, entry_price, exit_price, pnl, pnl_pct, signal_period, ts FROM trades ORDER BY rowid DESC LIMIT 5").fetchall()
        print("\n  Recent Trades in Database:")
        if trades:
            for t in trades:
                pnl_val = t['pnl'] if t['pnl'] is not None else 0.0
                pnl_pct_val = t['pnl_pct'] if t['pnl_pct'] is not None else 0.0
                period_val = t['signal_period'] if t['signal_period'] is not None else 'N/A'
                print(f"    - [{t['ts']}] ID: {t['trade_id']} | {t['symbol']} {t['direction']} | Entry: {t['entry_price']} Exit: {t['exit_price']} | PnL: {pnl_val:+.2f} ({pnl_pct_val:+.2%}) | Period: {period_val}")
        else:
            print("    (No trades in database)")
        conn.close()

    # 5. Check Exchange Position & Open Orders
    print("\n[5. Binance Futures Real Exchange Status]")
    try:
        from dotenv import load_dotenv
        env_path = '/opt/xnlh/.env' if os.path.exists('/opt/xnlh/.env') else '.env'
        load_dotenv(env_path)
        
        from trading.exchange import ExchangeAdapter
        ex = ExchangeAdapter(
            api_key=os.getenv('BINANCE_API_KEY', ''),
            api_secret=os.getenv('BINANCE_API_SECRET', ''),
            testnet=False
        )
        balance = ex.get_balance()
        positions = ex.get_positions()
        
        print(f"  Wallet Equity: {balance.get('margin', balance.get('total', 0)):.2f} USDT")
        print(f"  Active Positions: {len(positions)}")
        if positions:
            for sym, pos in positions.items():
                print(f"    -> {sym}: Side={pos.get('side')} | Qty={pos.get('quantity')} | Entry={pos.get('entry_price')} | Unrealized PnL={pos.get('unrealized_pnl'):+.2f}")
        else:
            print("    (No active positions on exchange)")
            
        # Check Open Orders on Exchange for symbols
        print("\n  Exchange Open Orders Check:")
        open_orders_found = 0
        for sym in symbols:
            ccxt_sym = ex._ccxt_symbol(sym)
            orders = ex.exchange.fetch_open_orders(ccxt_sym)
            if orders:
                open_orders_found += len(orders)
                for o in orders:
                    print(f"    -> {sym} Order ID: {o['id']} | Type: {o['type']} | Side: {o['side']} | Amount: {o['amount']} | StopPrice: {o.get('stopPrice')}")
        if open_orders_found == 0:
            print("    (No open orders found for target symbols on exchange - CLEAN)")
            
    except Exception as e:
        print(f"  [ERROR] Exchange query failed: {e}")

    print("\n" + "=" * 60)
    print("                      SCAN COMPLETE                     ")
    print("=" * 60)

if __name__ == '__main__':
    run_system_scan()
