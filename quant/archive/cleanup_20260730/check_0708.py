import sqlite3, json
conn = sqlite3.connect('/home/ubuntu/regime_history.db')
row = conn.execute("SELECT matrix_json FROM daily WHERE date='2026-07-08'").fetchone()
conn.close()
if row:
    m = json.loads(row[0])
    print('=== 2026-07-08 Regime Matrix ===')
    print()
    for k in ['trend_down', 'trend_range', 'trend_up', 'vol_normal', 'vol_high', 'vol_low', 'all']:
        d = m.get(k, {})
        if d.get('trades', 0) > 0:
            print(f'  {k:15s}: {d["trades"]:3d} trades  WR={d["wr"]:.1f}%  PF={d["pf"]:.2f}  PnL={d["pnl"]:+.2f}%')
    print()
    print('  Trend x Volatility:')
    print(f'  {"":14s} {"Normal":>14s} {"High Vol":>14s}')
    print(f'  {"-"*44}')
    for trend in ['downtrend', 'ranging', 'uptrend']:
        row_str = f'  {trend:12s}'
        for vol in ['normal', 'high_vol']:
            key = f'{trend}_{vol}'
            d = m.get(key, {})
            if d.get('trades', 0) >= 3:
                cell = f'{d["trades"]:3d} | PF{d["pf"]:.1f}'
            else:
                cell = '  -'
            row_str += f' {cell:>14s}'
        print(row_str)
    print()
    print('  PnL:')
    print(f'  {"":14s} {"Normal":>14s} {"High Vol":>14s}')
    print(f'  {"-"*44}')
    for trend in ['downtrend', 'ranging', 'uptrend']:
        row_str = f'  {trend:12s}'
        for vol in ['normal', 'high_vol']:
            key = f'{trend}_{vol}'
            d = m.get(key, {})
            if d.get('pnl') is not None:
                cell = f'PnL={d["pnl"]:+.1f}%'
            else:
                cell = '  -'
            row_str += f' {cell:>14s}'
        print(row_str)
