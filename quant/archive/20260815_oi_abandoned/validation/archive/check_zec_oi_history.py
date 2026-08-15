"""Check ZEC OI history to find when oi_value switched from token to USDT."""
import sqlite3

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

# ZEC: check monthly samples to find the transition point
print('ZEC OI History (monthly samples):')
print(f'  {"ts":<28} {"oi":>20} {"oi_value":>20} {"ratio":>10}')

for month in ['2026-01', '2026-02', '2026-03', '2026-04', '2026-05', '2026-06',
              '2026-07-01', '2026-07-08', '2026-07-11', '2026-07-12', '2026-07-13',
              '2026-07-15', '2026-07-20', '2026-07-25', '2026-08-01', '2026-08-03']:
    rows = conn.execute(
        "SELECT ts, oi, oi_value FROM open_interest WHERE symbol='ZEC' AND ts LIKE ? ORDER BY ts LIMIT 1",
        (f'{month}%',)
    ).fetchall()
    if rows:
        r = rows[0]
        oi = r[1] or 0
        oi_val = r[2] or 0
        ratio = oi_val / oi if oi > 0 else 0
        # If ratio > 100, oi_value is USDT and oi is token amount (correct post-fix)
        # If ratio < 1, oi_value might be token amount too
        # If ratio ~ 1, both are same (pre-bug CCXT)
        label = ''
        if oi > 1e8 and oi_val < 1e6:
            label = '❌ oi=USDT, oi_value=TOKEN'
        elif oi < 1e6 and oi_val > 1e8:
            label = '✅ oi=TOKEN, oi_value=USDT'
        elif abs(ratio - 1.0) < 0.01:
            label = '~ both same (USDT)'
        print(f'  {r[0]:<28} {oi:>20,.2f} {oi_val:>20,.2f} {ratio:>10.4f}  {label}')

# Also check BTC and HYPE for the same transition
for sym in ['BTC', 'HYPE']:
    print(f'\n{sym} OI History (key dates):')
    for month in ['2026-01', '2026-06', '2026-07-01', '2026-07-12', '2026-07-13', '2026-08-01']:
        rows = conn.execute(
            "SELECT ts, oi, oi_value FROM open_interest WHERE symbol=? AND ts LIKE ? ORDER BY ts LIMIT 1",
            (sym, f'{month}%')
        ).fetchall()
        if rows:
            r = rows[0]
            oi = r[1] or 0
            oi_val = r[2] or 0
            ratio = oi_val / oi if oi > 0 else 0
            label = ''
            if oi > 1e8 and oi_val > 1e8 and abs(ratio - 1.0) < 0.01:
                label = '~ both same (USDT)'
            elif oi < 1e6 and oi_val > 1e9:
                label = '✅ oi=TOKEN, oi_value=USDT'
            elif oi < 1e7 and oi_val > 1e8:
                label = '✅ oi=TOKEN, oi_value=USDT'
            print(f'  {r[0]:<28} {oi:>20,.2f} {oi_val:>20,.2f} {ratio:>10.4f}  {label}')

conn.close()
