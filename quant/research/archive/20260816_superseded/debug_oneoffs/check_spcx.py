import sqlite3

for db in ['semiconductor_5m_data.db', 'semiconductor_data.db']:
    conn = sqlite3.connect(rf'd:\XNLH\data\{db}')
    print('=' * 60)
    print(db)
    for row in conn.execute("""
        SELECT symbol, MIN(ts), MAX(ts), COUNT(*) FROM ohlcv_5m
        WHERE symbol='SPCX' GROUP BY symbol
    """).fetchall() if '5m' in db else conn.execute("""
        SELECT symbol, MIN(ts), MAX(ts), COUNT(*) FROM ohlcv_1h
        WHERE symbol='SPCX' GROUP BY symbol
    """).fetchall():
        print(row)
    conn.close()
