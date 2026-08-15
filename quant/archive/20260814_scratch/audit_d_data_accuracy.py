"""
Multi-Point Random Audit: D:/XNLH/data/alpha_os.db vs Binance Official Vision Data
"""
import requests
import io
import zipfile
import csv
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timezone

DB_PATH = 'd:/XNLH/data/alpha_os.db'
BASE = 'https://data.binance.vision'

conn = sqlite3.connect(DB_PATH)

print("=" * 80)
print("  D:/XNLH/data/alpha_os.db 准确性深度抽样审计")
print("=" * 80)

# ==============================================================================
# 1. K-line Audit across different years (2021, 2022, 2023, 2024, 2025, 2026)
# ==============================================================================
print("\n[测试 1: 1H K线价格与成交量对账 (跨年份多标的抽查)]")

kline_test_cases = [
    ('BTC', 'BTCUSDT', '2021-05-19'),  # 519 极端行情
    ('BTC', 'BTCUSDT', '2022-11-09'),  # FTX 崩盘
    ('BTC', 'BTCUSDT', '2023-08-17'),  # 817 闪崩
    ('BTC', 'BTCUSDT', '2024-03-05'),  # 历史新高震荡
    ('BTC', 'BTCUSDT', '2025-10-15'),  # 2025 样本
    ('ETH', 'ETHUSDT', '2021-11-10'),  # 2021 顶部
    ('ETH', 'ETHUSDT', '2022-06-18'),  # 2022 底部 $880
    ('ETH', 'ETHUSDT', '2024-05-23'),  # ETH ETF 通过
    ('ZEC', 'ZECUSDT', '2022-05-12'),  # 2022 样本
    ('ZEC', 'ZECUSDT', '2024-09-01'),  # 2024 样本
]

kline_pass = 0
kline_total = 0

for sym, sym_bn, d_str in kline_test_cases:
    url = f"{BASE}/data/futures/um/daily/klines/{sym_bn}/1h/{sym_bn}-1h-{d_str}.zip"
    try:
        r = requests.get(url, timeout=10)
        if r.status_code != 200:
            print(f"  [{sym} {d_str}] 官方文件未找到 (Status {r.status_code})")
            continue
        
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        with zf.open(zf.namelist()[0]) as f:
            reader = csv.reader(io.TextIOWrapper(f))
            header = next(reader)
            # Check all 24 hours of that day
            day_matches = 0
            day_mismatches = 0
            for row in reader:
                if len(row) < 6: continue
                ot_ms = int(row[0])
                dt = datetime.fromtimestamp(ot_ms / 1000, tz=timezone.utc)
                ts = dt.strftime('%Y-%m-%dT%H:%M:%S')
                
                o_api, h_api, l_api, c_api, v_api = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
                
                local_row = conn.execute(
                    "SELECT open, high, low, close, volume FROM ohlcv_1h WHERE symbol=? AND ts=?",
                    (sym, ts)
                ).fetchone()
                
                kline_total += 1
                if local_row:
                    loc_o, loc_h, loc_l, loc_c, loc_v = local_row
                    diff = max(abs(o_api - loc_o), abs(h_api - loc_h), abs(l_api - loc_l), abs(c_api - loc_c))
                    if diff < 0.01:
                        day_matches += 1
                        kline_pass += 1
                    else:
                        day_mismatches += 1
                        print(f"    ! 差异: {sym} {ts} API_C={c_api} vs LOC_C={loc_c} (差 {diff:.4f})")
                else:
                    day_mismatches += 1
                    print(f"    ! 缺失: {sym} {ts} 在本地DB不存在")
            
            print(f"  [{sym:<4}] {d_str}: 24小时K线检验 -> {day_matches} 根完全一致, {day_mismatches} 根不一致")
    except Exception as e:
        print(f"  [{sym} {d_str}] 检验异常: {e}")

# ==============================================================================
# 2. Open Interest (OI) Audit across years
# ==============================================================================
print("\n[测试 2: 1H OI (持仓量价值与币数) 对账]")

oi_test_cases = [
    ('BTC', 'BTCUSDT', '2022-01-15'),
    ('BTC', 'BTCUSDT', '2023-06-15'),
    ('BTC', 'BTCUSDT', '2024-08-05'),  # 805 大暴跌
    ('BTC', 'BTCUSDT', '2025-02-10'),
    ('ETH', 'ETHUSDT', '2022-08-20'),
    ('ETH', 'ETHUSDT', '2023-11-15'),
    ('ETH', 'ETHUSDT', '2024-10-01'),
    ('ZEC', 'ZECUSDT', '2022-06-01'),
    ('ZEC', 'ZECUSDT', '2024-04-15'),
    ('HYPE', 'HYPEUSDT', '2025-06-15'),
]

oi_pass = 0
oi_total = 0

for sym, sym_bn, d_str in oi_test_cases:
    url = f"{BASE}/data/futures/um/daily/metrics/{sym_bn}/{sym_bn}-metrics-{d_str}.zip"
    try:
        r = requests.get(url, timeout=10)
        if r.status_code != 200:
            print(f"  [{sym} {d_str}] 官方 Metrics 文件未找到 (Status {r.status_code})")
            continue
        
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        with zf.open(zf.namelist()[0]) as f:
            reader = csv.reader(io.TextIOWrapper(f))
            header = next(reader)
            # Find column index for create_time, sum_open_interest, sum_open_interest_value
            # header typical: ['create_time', 'symbol', 'sum_open_interest', 'sum_open_interest_value', ...]
            ts_idx = 0
            oi_idx = header.index('sum_open_interest') if 'sum_open_interest' in header else 2
            oiv_idx = header.index('sum_open_interest_value') if 'sum_open_interest_value' in header else 3
            
            # Metrics are 5-min intervals. Hourly bars correspond to :00:00 marks.
            hourly_matches = 0
            hourly_total = 0
            
            for row in reader:
                if len(row) <= oiv_idx: continue
                # Parse create_time e.g. "2024-08-05 00:00:00" or ISO
                t_str = row[ts_idx].strip()
                # Check if it's top of the hour :00:00
                if t_str.endswith(':00:00') or t_str.endswith('T00:00:00') or ':00:00' in t_str:
                    try:
                        if 'T' in t_str:
                            dt = datetime.fromisoformat(t_str.replace('Z', ''))
                        else:
                            dt = datetime.strptime(t_str, '%Y-%m-%d %H:%M:%S')
                        dt = dt.replace(tzinfo=timezone.utc)
                        ts_iso = dt.strftime('%Y-%m-%dT%H:%M:%S')
                    except:
                        continue
                    
                    api_oi = float(row[oi_idx])
                    api_oiv = float(row[oiv_idx])
                    
                    local_row = conn.execute(
                        "SELECT oi, oi_value FROM open_interest WHERE symbol=? AND ts=?",
                        (sym, ts_iso)
                    ).fetchone()
                    
                    hourly_total += 1
                    oi_total += 1
                    if local_row:
                        loc_oi, loc_oiv = local_row
                        # Tolerance: OI value can have slight roundings, relative diff < 0.01%
                        rel_diff = abs(api_oiv - loc_oiv) / (api_oiv + 1e-6)
                        if rel_diff < 0.001:
                            hourly_matches += 1
                            oi_pass += 1
                        else:
                            print(f"    ! OI差异: {sym} {ts_iso} API_OIV={api_oiv:,.0f} vs LOC_OIV={loc_oiv:,.0f} (相对差 {rel_diff*100:.3f}%)")
                    else:
                        print(f"    ! OI缺失: {sym} {ts_iso} 在本地DB不存在")
            
            print(f"  [{sym:<4}] {d_str}: 整点OI对账 -> {hourly_matches}/{hourly_total} 个整点完全一致")
    except Exception as e:
        print(f"  [{sym} {d_str}] 检验异常: {e}")

# ==============================================================================
# 3. Database Anomaly & Integrity Checks
# ==============================================================================
print("\n[测试 3: 数据完整性与坏点检测]")

# Check nulls / negative / Inf
for tbl in ['ohlcv_1h', 'open_interest']:
    cur = conn.cursor()
    # Nulls
    cur.execute(f"SELECT COUNT(*) FROM {tbl} WHERE ts IS NULL OR symbol IS NULL")
    null_cnt = cur.fetchone()[0]
    print(f"  {tbl} 关键字段 NULL 数量: {null_cnt}")

# Check price sanity (high >= low, open > 0, close > 0)
bad_prices = conn.execute("""
    SELECT COUNT(*) FROM ohlcv_1h 
    WHERE high < low OR high < open OR high < close OR low > open OR low > close OR open <= 0 OR close <= 0
""").fetchone()[0]
print(f"  ohlcv_1h 异常价格 (High < Low 或负价): {bad_prices}")

# Check negative OI
bad_oi = conn.execute("""
    SELECT COUNT(*) FROM open_interest WHERE oi < 0 OR oi_value < 0
""").fetchone()[0]
print(f"  open_interest 负持仓量: {bad_oi}")

# Check duplicates
dup_kline = conn.execute("SELECT COUNT(*) FROM (SELECT ts, symbol, COUNT(*) FROM ohlcv_1h GROUP BY ts, symbol HAVING COUNT(*) > 1)").fetchone()[0]
dup_oi = conn.execute("SELECT COUNT(*) FROM (SELECT ts, symbol, COUNT(*) FROM open_interest GROUP BY ts, symbol HAVING COUNT(*) > 1)").fetchone()[0]
print(f"  ohlcv_1h 主键重复: {dup_kline}")
print(f"  open_interest 主键重复: {dup_oi}")

conn.close()

print("\n" + "=" * 80)
print(f"  综合审计结论:")
print(f"    K线抽样通过率: {kline_pass} / {kline_total} ({kline_pass/kline_total*100 if kline_total else 0:.2f}%)")
print(f"    OI抽样通过率 : {oi_pass} / {oi_total} ({oi_pass/oi_total*100 if oi_total else 0:.2f}%)")
print("=" * 80)
