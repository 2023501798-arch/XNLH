import sys, os, sqlite3, time
import yfinance as yf
DB = os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data') + '/alpha_os.db'
TICKERS = ['SNDK','SPCX','AAPL','AMD','AMZN','GOOGL','MSFT','NVDA','TSLA','META','NFLX','INTC','MU','MRVL','AVGO','QCOM','TXN','LRCX','KLAC','AMAT','ADBE','CRM','ORCL','CSCO','DELL','WDC','STX','HPQ','JPM','GS','DIS','KO','HD','WMT','COST','NKE','PFE','BABA','SHOP','COIN','HOOD','UBER','PLTR','SNOW','NET','CRWD','DKNG','PYPL','EBAY','TTWO','ZM','PANW','NOW','SONY','TSM','AAOI','LITE','CIEN','GLW','NOK','TER','ONDS','CRDO','ALAB','ARM','SMCI','APP','HIMS','SOFI','RDDT','RIVN','RKLB','GME','CART','LLY','NVO','BX','V','SPY','QQQ','SOXL','SOXS','TQQQ','SQQQ','UVXY','IWM','EWY','EWJ','EWT','EWZ','GDX','XBI','XLE','KORU']
PERIOD = '10y'
IV = {'1d': 'ohlcv_us_1d', '1wk': 'ohlcv_us_1wk', '1mo': 'ohlcv_us_1mo'}
def init_tables(conn):
    for iv, tbl in IV.items():
        conn.execute('CREATE TABLE IF NOT EXISTS ' + tbl + ' (ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL, PRIMARY KEY (ts, symbol))')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_' + tbl + '_sym ON ' + tbl + '(symbol)')
    conn.commit()
def fetch_sym(sym, conn):
    for iv, tbl in IV.items():
        try:
            df = yf.download(sym, period=PERIOD, interval=iv, progress=False, auto_adjust=False)
            if df is None or len(df) == 0:
                print('  ' + iv + ' NO DATA')
                continue
            recs = []
            for idx, row in df.iterrows():
                ts = idx.strftime('%Y-%m-%d %H:%M:%S')
                o = float(row['Open']) if row['Open'] == row['Open'] else 0.0
                h = float(row['High']) if row['High'] == row['High'] else 0.0
                l = float(row['Low']) if row['Low'] == row['Low'] else 0.0
                c = float(row['Close']) if row['Close'] == row['Close'] else 0.0
                v = float(row['Volume']) if row['Volume'] == row['Volume'] else 0.0
                recs.append((ts, sym, o, h, l, c, v))
            if recs:
                conn.execute('DELETE FROM ' + tbl + ' WHERE symbol=?', (sym,))
                conn.executemany('INSERT OR REPLACE INTO ' + tbl + ' (ts, symbol, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?)', recs)
                conn.commit()
                print('  ' + iv + ' ' + str(len(recs)).rjust(6) + ' bars  ' + recs[0][0] + ' ~ ' + recs[-1][0])
            else:
                print('  ' + iv + ' NO DATA')
        except Exception as e:
            print('  ' + iv + ' ERROR: ' + str(e)[:80])
        time.sleep(0.5)
def fetch_all():
    print('US Stock tickers: ' + str(len(TICKERS)))
    print('Period: ' + PERIOD)
    print()
    conn = sqlite3.connect(DB, timeout=30)
    init_tables(conn)
    for i, sym in enumerate(TICKERS):
        print('[' + str(i+1).rjust(3) + '/' + str(len(TICKERS)) + '] ' + sym + ':')
        fetch_sym(sym, conn)
        time.sleep(0.5)
    conn.close()
    print('Done!')
if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'fetch'
    if cmd == 'fetch':
        fetch_all()
    elif cmd == '--status':
        conn = sqlite3.connect(DB)
        for iv, tbl in IV.items():
            try:
                cur = conn.execute('SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM ' + tbl + ' GROUP BY symbol ORDER BY symbol')
                rows = cur.fetchall()
                if rows:
                    print('[' + tbl + '] ' + str(len(rows)) + ' symbols')
                    for sym, cnt, mn, mx in rows:
                        print('  ' + sym.ljust(10) + ' ' + str(cnt).rjust(6) + ' bars  ' + mn + ' ~ ' + mx)
                else:
                    print('[' + tbl + '] empty')
            except Exception as e:
                print('[' + tbl + '] error: ' + str(e))
        conn.close()
    else:
        print('Usage: fetch_us_stocks.py [fetch|--status]')
