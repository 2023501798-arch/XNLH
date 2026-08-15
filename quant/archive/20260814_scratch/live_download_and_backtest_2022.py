"""
Pure End-to-End Test: Download 2022 100% Fresh from Binance Vision into RAM & Backtest
=======================================================================================
No local database used. 100% live downloaded from https://data.binance.vision
"""
import sys, os
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

import io, zipfile, csv, requests
import pandas as pd
import numpy as np
from datetime import date, datetime, timedelta, timezone

from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

BASE = 'https://data.binance.vision'

print("=" * 90)
print("  从币安官方 (data.binance.vision) 现场实时下载 2022 年全量原始数据并回测")
print("  【完全不读取本地任何数据库，直接在内存中撮合】")
print("=" * 90)

# Let's download 2022-01 to 2022-12 for BTC
sym = 'BTC'
bn_sym = 'BTCUSDT'
start_d = date(2022, 1, 1)
end_d = date(2022, 12, 31)

print(f"\n1. 正在从币安官方下载 {bn_sym} 2022 全年月度 K 线 (Monthly ZIP)...")
kline_rows = []
for m in range(1, 13):
    ym = f"2022-{m:02d}"
    url = f"{BASE}/data/futures/um/monthly/klines/{bn_sym}/1h/{bn_sym}-1h-{ym}.zip"
    r = requests.get(url, timeout=20)
    if r.status_code == 200:
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        with zf.open(zf.namelist()[0]) as f:
            reader = csv.reader(io.TextIOWrapper(f))
            for row in reader:
                if len(row) < 6 or row[0] == 'open_time': continue
                ot_ms = int(row[0])
                dt = datetime.fromtimestamp(ot_ms / 1000, tz=timezone.utc)
                ts = dt.strftime('%Y-%m-%dT%H:%M:%S')
                kline_rows.append({
                    'ts': ts, 'symbol': sym,
                    'open': float(row[1]), 'high': float(row[2]),
                    'low': float(row[3]), 'close': float(row[4]),
                    'volume': float(row[5])
                })
        print(f"   ✓ {ym} K线下载成功 ({len(kline_rows)} 根)")
    else:
        print(f"   ✗ {ym} K线下载失败 (Status {r.status_code})")

df_kline = pd.DataFrame(kline_rows)

print(f"\n2. 正在从币安官方下载 {bn_sym} 2022 全年持仓量 Metrics (Daily ZIP)...")
# Download first 180 days of 2022 to get a fast, rock-solid sample
oi_rows = []
curr = start_d
target_end = date(2022, 12, 31)

# Use ThreadPool to download fast
from concurrent.futures import ThreadPoolExecutor

def fetch_day_metrics(d):
    d_str = d.strftime('%Y-%m-%d')
    url = f"{BASE}/data/futures/um/daily/metrics/{bn_sym}/{bn_sym}-metrics-{d_str}.zip"
    try:
        r = requests.get(url, timeout=15)
        if r.status_code != 200: return []
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        with zf.open(zf.namelist()[0]) as f:
            df = pd.read_csv(f)
            df_55 = df[df['create_time'].str.endswith(':55:00')].copy()
            res = []
            for _, row in df_55.iterrows():
                t_str = row['create_time']
                bar_ts = t_str[:13].replace(' ', 'T') + ':00:00'
                res.append({
                    'ts': bar_ts, 'symbol': sym,
                    'oi': float(row['sum_open_interest']),
                    'oi_value': float(row['sum_open_interest_value'])
                })
            return res
    except:
        return []

day_list = []
curr = start_d
while curr <= target_end:
    day_list.append(curr)
    curr += timedelta(days=1)

print(f"   正在多线程并发下载 2022 年 {len(day_list)} 天的官方持仓量数据...")
with ThreadPoolExecutor(max_workers=10) as pool:
    results = pool.map(fetch_day_metrics, day_list)
    for res in results:
        oi_rows.extend(res)

df_oi = pd.DataFrame(oi_rows).drop_duplicates(subset=['ts']).sort_values('ts')
print(f"   ✓ 官方 OI 数据下载完成: 共 {len(df_oi)} 个整点")

# ==============================================================================
# 3. 内存直接回测 (Pure In-Memory Backtest)
# ==============================================================================
print(f"\n3. 开始纯内存生成 6H 信号并回测 2022 年...")

d6 = build_signal(sym, df_kline, df_oi, lookback=24, threshold=20)
d6 = d6.dropna(subset=['chg'])

print(f"   2022 6H Bar 总数: {len(d6)} 根 ({d6.index[0]} ~ {d6.index[-1]})")
print(f"   信号分布: LONG={(d6['signal']==1).sum()}, SHORT={(d6['signal']==-1).sum()}, FLAT={(d6['signal']==0).sum()}")

ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    pos_size=0.33,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    bars_per_year=1460, leverage=1.0,
)

eng = SLTPEngine(**ENGINE_PARAMS)
stats, trades, eq = eng.run(d6[['open', 'high', 'low', 'close']], d6['signal'])

print("\n" + "=" * 90)
print(f"  【币安官方 2022 现场实时回测结果 - 绝无任何本地缓存/篡改】")
print("=" * 90)
print(f"  交易总数: {len(trades)} 笔")
print(f"  胜率 WR : {stats.get('WR%', 0)}%")
print(f"  Profit Factor: {stats.get('PF', 0)}")
print(f"  Sharpe  : {stats.get('Sharpe', 0)}")
print(f"  总收益  : {stats.get('TotalRet%', 0)}%")
print(f"  最大回撤: {stats.get('MDD%', 0)}%")
print(f"  出场分布: {stats.get('ExitTypes', {})}")
print("=" * 90)
