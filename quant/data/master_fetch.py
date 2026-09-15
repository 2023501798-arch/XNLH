import sys, os, json, sqlite3, time, urllib.request
from datetime import datetime, timezone

_DEFAULT_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))), 'data')
DB_PATH = os.path.join(os.environ.get('XNLH_DATA_DIR', _DEFAULT_DATA_DIR), 'binance_tradifi.db')
FAPI_KLINES = 'https://fapi.binance.com/fapi/v1/klines'
FAPI_INFO = 'https://fapi.binance.com/fapi/v1/exchangeInfo'

INTERVALS = {'15m': {'table': 'ohlcv_15m', 'batch': 1500}, '1h': {'table': 'ohlcv_1h', 'batch': 1500}, '1d':  {'table': 'ohlcv_1d',  'batch': 1500}}
def get_tradifi_symbols():
    resp = urllib.request.urlopen(FAPI_INFO, timeout=30)
    d = json.loads(resp.read())
    syms = []
    for s in d.get('symbols', []):
        if s.get('quoteAsset') == 'USDT' and s.get('status') == 'TRADING' and s.get('contractType') == 'TRADIFI_PERPETUAL':
            syms.append(s['symbol'].replace('USDT', ''))
    return sorted(syms)

def fetch_klines_paginated(symbol, interval, batch_size):
    pair = symbol + 'USDT'
    all_rows = []
    end_time = None
    max_records = 50000
    fetch_failed = False  # E1 修复: 分页中断 → 返回失败标记, 调用方放弃替换 (防静默截断)
    while len(all_rows) < max_records:
        url = FAPI_KLINES + '?symbol=' + pair + '&interval=' + interval + '&limit=' + str(batch_size)
        if end_time:
            url = url + '&endTime=' + str(end_time)
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'XNLH/2.0'})
            resp = urllib.request.urlopen(req, timeout=30)
            rows = json.loads(resp.read())
            if not isinstance(rows, list) or not rows:
                break
            for k in rows:
                ts = datetime.fromtimestamp(k[0] / 1000, tz=timezone.utc)
                all_rows.append((ts.strftime('%Y-%m-%d %H:%M:%S'), symbol, float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5])))
            oldest_ts = rows[0][0]
            end_time = oldest_ts - 1
            if len(rows) < batch_size:
                break
            time.sleep(0.15)
        except Exception as e:
            print('    ' + symbol + ' ' + interval + ': ERROR ' + type(e).__name__ + ': ' + str(e)[:80])
            fetch_failed = True
            break
    if len(all_rows) >= max_records:
        print('    ' + symbol + ' ' + interval + ': WARNING hit max_records=' +
              str(max_records) + ' - history beyond cap not fetched')
    if fetch_failed:
        print('    ' + symbol + ' ' + interval + ': ABORTED (partial fetch, keep existing DB data)')
        return []
    seen = set()
    unique = []
    for r in all_rows:
        if r[0] not in seen:
            seen.add(r[0])
            unique.append(r)
    unique.sort(key=lambda x: x[0])
    return unique

def init_tables(conn):
    for iv, cfg in INTERVALS.items():
        tbl = cfg['table']
        conn.execute('CREATE TABLE IF NOT EXISTS ' + tbl + ' (ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, PRIMARY KEY (ts, symbol))')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_' + tbl + '_sym_ts ON ' + tbl + '(symbol, ts)')
    conn.commit()

def show_status(conn):
    print('\n=== Data Status ===')
    for iv, cfg in INTERVALS.items():
        tbl = cfg['table']
        try:
            cur = conn.execute('SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM ' + tbl + ' GROUP BY symbol ORDER BY symbol')
            rows = cur.fetchall()
            if rows:
                print('\n[' + tbl + ']  ' + str(len(rows)) + ' symbols:')
                for sym, cnt, mn, mx in rows:
                    print('  ' + sym.ljust(15) + ' ' + str(cnt).rjust(6) + ' bars  ' + mn + ' ~ ' + mx)
            else:
                print('\n[' + tbl + '] empty')
        except Exception as e:
            print('\n[' + tbl + '] error: ' + str(e))

def fetch_all():
    symbols = get_tradifi_symbols()
    print('TRADIFI symbols found: ' + str(len(symbols)))
    print('Symbols: ' + ', '.join(symbols))
    print('Intervals: ' + str(list(INTERVALS.keys())))
    print()
    conn = sqlite3.connect(DB_PATH, timeout=30)
    init_tables(conn)
    total_bars = {iv: 0 for iv in INTERVALS}
    total_syms = {iv: 0 for iv in INTERVALS}
    for i, sym in enumerate(symbols):
        print('[' + str(i+1).rjust(3) + '/' + str(len(symbols)) + '] ' + sym + ':')
        for iv, cfg in INTERVALS.items():
            tbl = cfg['table']
            recs = fetch_klines_paginated(sym, iv, cfg['batch'])
            if recs:
                conn.execute('DELETE FROM  ' + tbl + ' WHERE symbol=?', (sym,))
                conn.executemany('INSERT OR REPLACE INTO ' + tbl + ' (ts, symbol, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?)', recs)
                conn.commit()
                total_bars[iv] += len(recs)
                total_syms[iv] += 1
                print('  ' + iv.ljust(3) + ' ' + str(len(recs)).rjust(6) + ' bars  ' + recs[0][0] + ' ~ ' + recs[-1][0])
            else:
                print('  ' + iv.ljust(3) + ' NO DATA')
            time.sleep(0.1)
        print()
    conn.close()
    print('=== Summary ===')
    for iv in INTERVALS:
        print('  ' + iv.ljust(3) + ': ' + str(total_syms[iv]) + ' symbols, ' + str(total_bars[iv]) + ' bars total')
    print('Done!')

if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'fetch'
    if cmd == 'fetch':
        fetch_all()
    elif cmd == '--status':
        conn = sqlite3.connect(DB_PATH)
        show_status(conn)
        conn.close()
    else:
        print('Usage: master_fetch.py [fetch|--status]')
