"""
Direct Ground-Truth Comparison against Binance Official Servers
==============================================================
1. Live REST API: fapi.binance.com (Futures Klines & OI)
2. Archive: data.binance.vision (Raw CSV from ZIP without processing)
3. Compare directly with alpha_os.db, binance_vision_2021_2025.db, and _fresh_data2.db
"""
import sys, os, sqlite3, requests, io, zipfile, csv, json, pandas as pd
from datetime import datetime, timezone

sys.stdout.reconfigure(encoding='utf-8')

print("=" * 110)
print("  【币安官方源直连验真：以币安官方服务器为唯一物理基准】")
print("=" * 110)

# -------------------------------------------------------------
# 1. 抓取币安官方归档源 2025-08-01 原始 K线 CSV 第一行
# -------------------------------------------------------------
url_kline_zip = "https://data.binance.vision/data/futures/um/monthly/klines/ETHUSDT/1h/ETHUSDT-1h-2025-08.zip"
print(f"1. 正在从币安官方归档服务器下载 K线原始 ZIP: {url_kline_zip}")
resp_k = requests.get(url_kline_zip, timeout=30)
zf_k = zipfile.ZipFile(io.BytesIO(resp_k.content))
fname_k = zf_k.namelist()[0]
with zf_k.open(fname_k) as f:
    reader = csv.reader(io.TextIOWrapper(f, encoding='utf-8'))
    first_k_row = next(reader)
    if first_k_row[0] == 'open_time':
        first_k_row = next(reader)

# 原始字段: open_time, open, high, low, close, volume, close_time
raw_ot = int(first_k_row[0])
dt_utc = datetime.fromtimestamp(raw_ot / 1000, tz=timezone.utc)
print(f"   [币安官方原始 K线第 1 行]:")
print(f"   • 原始毫秒时间戳: {raw_ot}")
print(f"   • UTC 真实时间:   {dt_utc.strftime('%Y-%m-%d %H:%M:%S UTC')}")
print(f"   • 原始开盘价 Open: {first_k_row[1]}")
print(f"   • 原始收盘价 Close: {first_k_row[4]}")
print(f"   • 原始成交量 Vol:   {first_k_row[5]}")

# -------------------------------------------------------------
# 2. 抓取币安官方归档源 2025-08-01 原始持仓量 (Metrics) 第一行
# -------------------------------------------------------------
url_oi_zip = "https://data.binance.vision/data/futures/um/daily/metrics/ETHUSDT/ETHUSDT-metrics-2025-08-01.zip"
print(f"\n2. 正在从币安官方归档服务器下载 持仓量原始 ZIP: {url_oi_zip}")
resp_oi = requests.get(url_oi_zip, timeout=30)
zf_oi = zipfile.ZipFile(io.BytesIO(resp_oi.content))
fname_oi = zf_oi.namelist()[0]
with zf_oi.open(fname_oi) as f:
    reader_oi = csv.DictReader(io.TextIOWrapper(f, encoding='utf-8'))
    first_oi_row = next(reader_oi)

print(f"   [币安官方原始 OI 第 1 行]:")
print(f"   • 原始 create_time:           {first_oi_row['create_time']}")
print(f"   • 原始持仓币数 sum_open_interest:  {first_oi_row['sum_open_interest']}")
print(f"   • 原始美元价值 sum_open_interest_value: {first_oi_row['sum_open_interest_value']}")

# -------------------------------------------------------------
# 3. 直连本地 3 个数据库对比这一行数据
# -------------------------------------------------------------
print("\n" + "=" * 110)
print("3. 本地 3 个数据库中，这一行（2025-08-01 首根 K 线与 OI）分别存了什么？")
print("=" * 110)

databases = [
    ("d:/XNLH/data/alpha_os.db", "alpha_os.db (旧本地库)"),
    ("d:/XNLH/data/binance_vision_2021_2025.db", "binance_vision_2021_2025.db (历史大库)"),
    ("d:/XNLH/quant/scratch/_fresh_data2.db", "_fresh_data2.db (全新下载库)")
]

for db_path, db_name in databases:
    if not os.path.exists(db_path): continue
    conn = sqlite3.connect(db_path)
    
    # 查 K线
    k_res_utc = conn.execute("SELECT ts, open, close, volume FROM ohlcv_1h WHERE symbol='ETH' AND (ts LIKE '2025-08-01%00:00:00' OR ts LIKE '2025-08-01%08:00:00')").fetchall()
    # 查 OI
    oi_res = conn.execute("SELECT ts, oi, oi_value FROM open_interest WHERE symbol='ETH' AND ts LIKE '2025-08-01%00:00:00'").fetchall()
    
    conn.close()
    
    print(f"\n▶ 数据库: 【{db_name}】")
    print(f"   • K 线记录:")
    for r in k_res_utc:
        print(f"     - 时间标签: {r[0]} | Open={r[1]} | Close={r[2]} | Vol={r[3]}")
    print(f"   • OI 记录:")
    for r in oi_res:
        print(f"     - 时间标签: {r[0]} | oi={r[1]} | oi_value={r[2]}")

print("\n" + "=" * 110)
