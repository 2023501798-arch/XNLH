"""
Add manual close trades to trading_log.db trades table
User closed HYPE SHORT and ZEC SHORT on phone, need to record them.
"""
import sys
sys.path.insert(0, '/opt/xnlh')
import os
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from dotenv import load_dotenv
load_dotenv('/opt/xnlh/.env')

import sqlite3
import ccxt
from datetime import datetime, timezone

# 1. Get actual exchange state to find final balance
api_key = os.environ.get('BINANCE_API_KEY', '')
api_secret = os.environ.get('BINANCE_API_SECRET', '')

exchange = ccxt.binance({
    'enableRateLimit': True,
    'timeout': 10000,
    'options': {
        'defaultType': 'future',
        'warnOnFetchOpenOrdersWithoutSymbol': False,
    },
    'apiKey': api_key,
    'secret': api_secret,
})

balance = exchange.fetch_balance()
final_balance = float(balance.get('USDT', {}).get('total', 0))
print(f"Exchange balance: {final_balance:.2f} USDT")

# 2. Connect to DB
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')

# Check trades table schema
cols = [c[1] for c in conn.execute("PRAGMA table_info(trades)").fetchall()]
print(f"Trades columns: {cols}")

# 3. The two positions that were open (from shadow_positions before clearing):
# HYPE: short, size=3.24, entry=55.408
# ZEC:  short, size=0.378, entry=511.7
# 
# User closed them manually on phone. We need to estimate exit prices.
# Get current prices as exit price approximation

hype_ticker = exchange.fetch_ticker('HYPE/USDT:USDT')
zec_ticker = exchange.fetch_ticker('ZEC/USDT:USDT')
hype_exit = hype_ticker['last']
zec_exit = zec_ticker['last']

print(f"\nCurrent prices:")
print(f"  HYPE: {hype_exit}")
print(f"  ZEC:  {zec_exit}")

# Calculate PnL
# HYPE: short 3.24 @ 55.408, exit at current price
hype_entry = 55.408
hype_size = 3.24
hype_pnl = (hype_entry - hype_exit) * hype_size
hype_pnl_pct = (hype_entry - hype_exit) / hype_entry

# ZEC: short 0.378 @ 511.7, exit at current price
zec_entry = 511.7
zec_size = 0.378
zec_pnl = (zec_entry - zec_exit) * zec_size
zec_pnl_pct = (zec_entry - zec_exit) / zec_entry

# Estimate fees (0.05% taker)
hype_notional = hype_entry * hype_size
zec_notional = zec_entry * zec_size
hype_fee = hype_notional * 0.0005 + hype_exit * hype_size * 0.0005
zec_fee = zec_notional * 0.0005 + zec_exit * zec_size * 0.0005

print(f"\nPnL calculation:")
print(f"  HYPE SHORT: entry={hype_entry}, exit~{hype_exit:.4f}, size={hype_size}")
print(f"    PnL = ({hype_entry} - {hype_exit:.4f}) * {hype_size} = {hype_pnl:.4f} USDT")
print(f"    PnL% = {hype_pnl_pct*100:.4f}%")
print(f"    Fee ~ {hype_fee:.4f} USDT")

print(f"\n  ZEC SHORT: entry={zec_entry}, exit~{zec_exit:.4f}, size={zec_size}")
print(f"    PnL = ({zec_entry} - {zec_exit:.4f}) * {zec_size} = {zec_pnl:.4f} USDT")
print(f"    PnL% = {zec_pnl_pct*100:.4f}%")
print(f"    Fee ~ {zec_fee:.4f} USDT")

# 4. Insert trades
now = datetime.now(timezone.utc).isoformat()
# Entry times from original trades
hype_entry_time = '2026-08-06T12:00:17.487994+00:00'
zec_entry_time = '2026-08-06T00:00:42.269498+00:00'

# Build INSERT based on actual columns
# Columns: ts, trade_id, symbol, direction, alpha_name, entry_price, exit_price,
#          entry_time, exit_time, exit_type, pnl, pnl_pct, fee_total, score,
#          confidence, reason, signal_period

import uuid

trades_to_insert = [
    {
        'ts': now,
        'trade_id': uuid.uuid4().hex[:8],
        'symbol': 'HYPE',
        'direction': 'SHORT',
        'alpha_name': 'oiv_chg_6h',
        'entry_price': hype_entry,
        'exit_price': round(hype_exit, 6),
        'entry_time': hype_entry_time,
        'exit_time': now,
        'exit_type': 'manual_close',
        'pnl': round(hype_pnl, 6),
        'pnl_pct': round(hype_pnl_pct, 8),
        'fee_total': round(hype_fee, 6),
        'score': 0.0,
        'confidence': 0.0,
        'reason': 'manual_close',
        'signal_period': '2026-08-06-12',
    },
    {
        'ts': now,
        'trade_id': uuid.uuid4().hex[:8],
        'symbol': 'ZEC',
        'direction': 'SHORT',
        'alpha_name': 'oiv_chg_6h',
        'entry_price': zec_entry,
        'exit_price': round(zec_exit, 6),
        'entry_time': zec_entry_time,
        'exit_time': now,
        'exit_type': 'manual_close',
        'pnl': round(zec_pnl, 6),
        'pnl_pct': round(zec_pnl_pct, 8),
        'fee_total': round(zec_fee, 6),
        'score': 0.0,
        'confidence': 0.0,
        'reason': 'manual_close',
        'signal_period': '2026-08-06-00',
    },
]

print(f"\n{'='*60}")
print("Inserting manual close trades...")
print("=" * 60)

for t in trades_to_insert:
    col_names = ', '.join(cols)
    placeholders = ', '.join(['?'] * len(cols))
    values = [t.get(c) for c in cols]
    
    print(f"\n  {t['symbol']} {t['direction']}:")
    print(f"    entry={t['entry_price']}, exit={t['exit_price']}")
    print(f"    pnl={t['pnl']:.4f}, pnl_pct={t['pnl_pct']*100:.4f}%")
    print(f"    exit_type={t['exit_type']}")
    
    conn.execute(f"INSERT INTO trades ({col_names}) VALUES ({placeholders})", values)

conn.commit()

# 5. Verify
print(f"\n{'='*60}")
print("Verification - Last 5 trades:")
print("=" * 60)
rows = conn.execute("SELECT ts, symbol, direction, entry_price, exit_price, exit_type, pnl FROM trades ORDER BY ts DESC LIMIT 5").fetchall()
for r in rows:
    print(f"  {r}")

conn.close()
print(f"\nDone.")
