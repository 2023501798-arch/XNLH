"""展示测试集每笔交易详情（共享资金池版本）"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np

DB_PATH = '/opt/xnlh/data/orderbook.db'
TARGET_COINS = ['SNDK', 'MU', 'SKHYNIX', 'HYPE', 'ZEC', 'SPCX', 'XAU', 'SOXL', 'SOL']

IMB_THRESHOLD = 0.5
TP_PCT = 0.005
SL_PCT = 0.01
MAX_HOLD_HOURS = 4
POS_PCT = 0.2
LEVERAGE = 1.0
FEE_MAKER = 0.0002
SLIPPAGE_BPS = 2.0

conn = sqlite3.connect(DB_PATH)
syms = [f'{c}/USDT:USDT' for c in TARGET_COINS]
placeholders = ','.join(['?'] * len(syms))
df = pd.read_sql(f'''
    SELECT timestamp, symbol, last_price, imbalance
    FROM snapshots WHERE symbol IN ({placeholders})
    ORDER BY timestamp
''', conn, params=syms)
conn.close()
df['timestamp'] = pd.to_datetime(df['timestamp'], format='mixed')

# Test set only
cutoff = pd.Timestamp('2026-07-06 21:30:00')
test = df[df['timestamp'] >= cutoff].copy()

# Shared capital backtest
slip = SLIPPAGE_BPS / 10000
capital = 1000.0
positions = {}
all_trades = []

for _, row in test.iterrows():
    sym = row['symbol']
    price = row['last_price']
    t = row['timestamp']
    imb = row['imbalance']

    # EXIT
    if sym in positions:
        pos = positions[sym]
        ret = (pos['entry_price'] - price) / pos['entry_price']
        hours = (t - pos['entry_time']) / np.timedelta64(1, 'h')
        exit_reason = None
        if ret >= TP_PCT:
            exit_reason = 'tp'
        elif ret <= -SL_PCT:
            exit_reason = 'sl'
        elif hours >= MAX_HOLD_HOURS:
            exit_reason = 'timeout'

        if exit_reason:
            exit_price = price * (1 + slip)
            actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
            fee = pos['margin'] * FEE_MAKER
            pnl = pos['margin'] * actual_ret * LEVERAGE - fee
            capital += pos['margin'] + pnl
            all_trades.append({
                'sym': sym.replace('/USDT:USDT', ''),
                'imb': pos['signal_imb'],
                'entry_t': str(pos['entry_time'])[:19],
                'exit_t': str(t)[:19],
                'entry_px': pos['entry_price'],
                'exit_px': exit_price,
                'ret': actual_ret * 100,
                'pnl': pnl,
                'margin': pos['margin'],
                'reason': exit_reason,
                'hrs': hours,
                'cap': capital,
            })
            del positions[sym]

    # ENTRY
    if sym not in positions and imb > IMB_THRESHOLD:
        total_margin = sum(p['margin'] for p in positions.values())
        available = capital - total_margin
        needed = capital * POS_PCT
        if available >= needed and needed > 1.0:
            entry_price = price * (1 - slip)
            positions[sym] = {
                'entry_price': entry_price,
                'entry_time': t,
                'margin': needed,
                'signal_imb': imb,
            }
            capital -= needed

# Close remaining
for sym in list(positions.keys()):
    pos = positions[sym]
    last_row = test[test['symbol'] == sym].iloc[-1]
    price = last_row['last_price']
    exit_price = price * (1 + slip)
    actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
    fee = pos['margin'] * FEE_MAKER
    pnl = pos['margin'] * actual_ret * LEVERAGE - fee
    capital += pos['margin'] + pnl
    all_trades.append({
        'sym': sym.replace('/USDT:USDT', ''),
        'imb': pos['signal_imb'],
        'entry_t': str(pos['entry_time'])[:19],
        'exit_t': str(last_row['timestamp'])[:19],
        'entry_px': pos['entry_price'],
        'exit_px': exit_price,
        'ret': actual_ret * 100,
        'pnl': pnl,
        'margin': pos['margin'],
        'reason': 'end_of_data',
        'hrs': 0,
        'cap': capital,
    })

all_trades.sort(key=lambda x: x['entry_t'])

# Print
print(f'Total trades: {len(all_trades)}')
print()
hdr = f'{"#":>3} {"Sym":<7} {"IMB":>5} {"EntryTime":>19} {"ExitTime":>19} {"EntryPx":>10} {"ExitPx":>10} {"Ret%":>6} {"PnL":>7} {"Margin":>6} {"Reason":<9} {"Hrs":>4} {"Capital":>8}'
print(hdr)
print('-' * len(hdr))

for i, t in enumerate(all_trades):
    print(f'{i+1:>3} {t["sym"]:<7} {t["imb"]:>+5.2f} {t["entry_t"]:>19} {t["exit_t"]:>19} '
          f'{t["entry_px"]:>10.4f} {t["exit_px"]:>10.4f} '
          f'{t["ret"]:>+5.2f}% {t["pnl"]:>+6.2f} {t["margin"]:>6.1f} '
          f'{t["reason"]:<9} {t["hrs"]:>4.1f} {t["cap"]:>8.2f}')

wins = [t for t in all_trades if t['pnl'] > 0]
losses = [t for t in all_trades if t['pnl'] <= 0]
cum = sum(t['pnl'] for t in all_trades)
print(f'\nWins: {len(wins)} | Losses: {len(losses)} | WR: {len(wins)/len(all_trades)*100:.1f}% | Total PnL: {cum:+.2f}')
print(f'Capital: 1000.00 -> {all_trades[-1]["cap"]:.2f} ({(all_trades[-1]["cap"]/1000-1)*100:+.2f}%)')
