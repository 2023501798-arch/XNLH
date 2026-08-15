import sqlite3, requests, json

DB = 'D:/XNLH/shabi/alpha_os.db'
conn = sqlite3.connect(DB)

print("=== 1. DB价格 vs 币安Futures实时价格 ===")
# 从币安fapi拉最新BTC价格
try:
    r = requests.get('https://fapi.binance.com/fapi/v1/klines',
                     params={'symbol':'BTCUSDT','interval':'1h','limit':2}, timeout=10)
    if r.status_code == 200:
        api_data = r.json()
        api_close = float(api_data[-1][4])
        api_ts = api_data[-1][0]
        print(f"  币安Futures API BTC最新close: {api_close}")
    else:
        print(f"  币安Futures API返回 {r.status_code}, 用data.binance.vision替代")
        r = requests.get('https://data.binance.vision/api/v3/klines',
                         params={'symbol':'BTCUSDT','interval':'1h','limit':2}, timeout=10)
        api_data = r.json()
        api_close = float(api_data[-1][4])
        print(f"  币安Spot API BTC最新close: {api_close}")
except Exception as e:
    print(f"  API请求失败: {e}")
    api_close = None

# DB最新价格
r = conn.execute("SELECT ts, close FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts DESC LIMIT 1").fetchone()
print(f"  DB BTC最新: ts={r[0]}, close={r[1]}")

print("\n=== 2. 逐时段对比 DB价格 vs 币安Futures历史K线 ===")
# 用data.binance.vision的futures monthly数据对比几个时间点
test_points = [
    ('2022-06-01T00:00:00', 'BTCUSDT', 'BTC'),
    ('2023-06-01T00:00:00', 'BTCUSDT', 'BTC'),
    ('2024-01-01T00:00:00', 'BTCUSDT', 'BTC'),
    ('2025-06-01T00:00:00', 'BTCUSDT', 'BTC'),
    ('2022-06-01T00:00:00', 'ETHUSDT', 'ETH'),
    ('2024-01-01T00:00:00', 'ETHUSDT', 'ETH'),
    ('2025-06-01T00:00:00', 'ETHUSDT', 'ETH'),
]

for ts_str, bn_sym, db_sym in test_points:
    # DB价格
    db_row = conn.execute("SELECT open, high, low, close, volume FROM ohlcv_1h WHERE symbol=? AND ts=?", (db_sym, ts_str)).fetchone()
    if not db_row:
        print(f"  {db_sym} {ts_str}: DB无数据")
        continue

    # 币安Futures历史价格 (从data.binance.vision)
    d = ts_str[:10]
    url = f'https://data.binance.vision/data/futures/um/daily/klines/{bn_sym}/1h/{bn_sym}-1h-{d}.zip'
    try:
        resp = requests.get(url, timeout=15)
        if resp.status_code != 200:
            print(f"  {db_sym} {ts_str}: DB close={db_row[3]:.2f} vol={db_row[4]:.1f} | Vision无此日数据")
            continue
        import io, zipfile, csv
        zf = zipfile.ZipFile(io.BytesIO(resp.content))
        fname = zf.namelist()[0]
        with zf.open(fname) as f:
            rows = list(csv.reader(io.TextIOWrapper(f, encoding='utf-8')))
        # 找到匹配的时间戳
        ts_ms = int(__import__('datetime').datetime.fromisoformat(ts_str).replace(tzinfo=__import__('datetime').timezone.utc).timestamp() * 1000)
        found = None
        for row in rows:
            if len(row) >= 6 and row[0] != 'open_time':
                if int(row[0]) == ts_ms:
                    found = row
                    break
        if found:
            fut_o = float(found[1])
            fut_c = float(found[4])
            fut_v = float(found[5])
            price_diff = abs(db_row[3] - fut_c) / fut_c * 100 if fut_c > 0 else 0
            vol_ratio = db_row[4] / fut_v if fut_v > 0 else 0
            print(f"  {db_sym} {ts_str}: DB close={db_row[3]:.2f} vol={db_row[4]:.1f} | Futures close={fut_c:.2f} vol={fut_v:.1f} | price_diff={price_diff:.4f}% vol_ratio={vol_ratio:.3f}")
        else:
            print(f"  {db_sym} {ts_str}: DB close={db_row[3]:.2f} | Futures该小时无匹配")
    except Exception as e:
        print(f"  {db_sym} {ts_str}: DB close={db_row[3]:.2f} | 请求失败: {e}")

print("\n=== 3. OI值来源验证 — DB的OI是合约OI还是现货 ===")
# BTC OI 2024-01-01 应该在3万亿USDT级别 (futures)
for sym in ['BTC', 'ETH']:
    r = conn.execute("SELECT ts, oi_value FROM open_interest WHERE symbol=? AND ts LIKE '2024-01-01%' ORDER BY ts LIMIT 1", (sym,)).fetchone()
    if r:
        print(f"  {sym} {r[0]}: oi_value = {r[1]:,.0f}")
        if sym == 'BTC' and r[1] > 1e9:
            print(f"    -> ~3B USDT级别, 是合约OI (Futures Open Interest)")
        elif sym == 'ETH' and r[1] > 1e9:
            print(f"    -> ~1.8B USDT级别, 是合约OI (Futures Open Interest)")

print("\n=== 4. OHLCV vs OI 时间戳对齐 ===")
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    ohlcv_range = conn.execute("SELECT MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
    oi_range = conn.execute("SELECT MIN(ts), MAX(ts) FROM open_interest WHERE symbol=?", (sym,)).fetchone()
    print(f"  {sym}: OHLCV {ohlcv_range[0]} -> {ohlcv_range[1]}")
    print(f"  {sym}: OI     {oi_range[0]} -> {oi_range[1]}")

conn.close()
