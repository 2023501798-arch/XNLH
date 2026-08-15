import sqlite3

c = sqlite3.connect('d:/XNLH/quant/data/alpha_os.db')

print('=' * 80)
print('  alpha_os.db — Futures K线数据完整性验证')
print('=' * 80)

for sym in ['BTC', 'ETH', 'ZEC']:
    r = c.execute('SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?', (sym,)).fetchone()
    print(f'\n--- {sym} ---')
    print(f'  Total: {r[0]} rows')
    print(f'  Range: {r[1]} -> {r[2]}')

    # 按年统计
    yearly = c.execute(
        "SELECT substr(ts,1,4) as y, COUNT(*) FROM ohlcv_1h WHERE symbol=? GROUP BY y ORDER BY y", (sym,)
    ).fetchall()
    print('  By year:')
    for y, cnt in yearly:
        expected = 8784 if y in ['2020','2024'] else 8760  # 闰年多一天
        if y == '2019':
            expected = 2952  # 9月上线
        if y == '2026':
            expected = 5832  # 到8月12日
        if y == '2020' and sym == 'ETH':
            expected = 8784
        if y == '2019' and sym == 'ETH':
            expected = 0
        if y == '2020' and sym == 'ZEC':
            expected = 3672  # 8月上线
        flag = ' OK' if cnt >= expected * 0.98 else f' LOW (expected ~{expected})'
        print(f'    {y}: {cnt}{flag}')

    # Volume 检查 (futures 应该是合约数量, BTC ~10000-50000)
    print('  Volume samples:')
    for sample_month in ['2021-06', '2023-01', '2024-06', '2025-06']:
        vol = c.execute(
            f"SELECT AVG(volume) FROM ohlcv_1h WHERE symbol=? AND ts LIKE '{sample_month}%'", (sym,)
        ).fetchone()[0]
        if vol:
            print(f'    {sample_month}: avg vol = {vol:,.1f}')
        else:
            print(f'    {sample_month}: NO DATA')

    # 价格合理性
    price = c.execute(
        f"SELECT MIN(low), MAX(high) FROM ohlcv_1h WHERE symbol=?", (sym,)
    ).fetchone()
    print(f'  Price range: {price[0]:,.2f} -> {price[1]:,.2f}')

    # 连续性检查 (是否有缺口)
    gaps = []
    rows = c.execute(
        "SELECT ts FROM ohlcv_1h WHERE symbol=? ORDER BY ts", (sym,)
    ).fetchall()
    if rows:
        from datetime import datetime, timedelta
        prev = None
        for r in rows:
            cur_ts = datetime.fromisoformat(r[0])
            if prev:
                diff = (cur_ts - prev).total_seconds() / 3600
                if diff > 1.5:  # 大于1.5小时 = 缺口
                    gaps.append((prev.strftime('%Y-%m-%d %H:%M'), cur_ts.strftime('%Y-%m-%d %H:%M'), diff))
            prev = cur_ts
        if gaps:
            print(f'  Gaps: {len(gaps)} found')
            for g in gaps[:5]:
                print(f'    {g[0]} -> {g[1]} ({g[2]:.1f}h)')
        else:
            print(f'  Gaps: 0 (perfectly continuous)')

c.close()
