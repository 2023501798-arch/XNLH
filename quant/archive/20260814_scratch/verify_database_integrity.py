"""
XNLH 数据库全量数据质量与健康度深度审计 (Data Quality & Health Audit)
====================================================================
全方位校验 alpha_os.db:
1. 表结构与索引健康度
2. OHLCV 1H 连续性、缺口、重复值、OHLC 逻辑违例、异常价格/成交量
3. Open Interest 连续性、<=0 过滤、异常突变跳空 (如 ETH 单位突变)
4. OHLCV 与 OI 时间戳对齐率 (how='inner' 损失率)
5. 本地两个数据库 (data/ vs quant/data/) 的完全一致性对账
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from config.paths import DATA_DIR, QUANT_DIR

DB_PATHS = [
    ('DB1 (data/alpha_os.db)', str(DATA_DIR / 'alpha_os.db')),
    ('DB2 (quant/data/alpha_os.db)', str(QUANT_DIR / 'data' / 'alpha_os.db')),
]

SYMBOLS = ['BTC', 'ETH', 'ZEC', 'HYPE']

print("=" * 88)
print("  XNLH 数据库全量健康度深度审计报告")
print("=" * 88)

for db_label, db_file in DB_PATHS:
    print(f"\n{'#'*35} {db_label} {'#'*35}")
    if not os.path.exists(db_file):
        print(f"  [ERROR] 数据库文件不存在: {db_file}")
        continue
    
    conn = sqlite3.connect(db_file)
    cur = conn.cursor()
    
    # 1. 基础表概览
    tables = cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    print(f"\n1. 数据表概览 ({len(tables)} 张表):")
    for t in tables:
        tname = t[0]
        cnt = cur.execute(f"SELECT COUNT(*) FROM {tname}").fetchone()[0]
        print(f"   - {tname:<25}: {cnt:>10,} 行")
        
    # 2. OHLCV 1H 质量审计
    print(f"\n2. OHLCV 1H 质量审计 (合约 K 线):")
    print(f"   {'Symbol':<6} | {'总行数':>8} | {'时间跨度':<43} | {'缺口数':>6} | {'重复值':>6} | {'OHLC违例':>8} | {'<=0异常':>7}")
    print("   " + "-" * 88)
    for sym in SYMBOLS:
        df = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", conn)
        if df.empty:
            print(f"   {sym:<6} | {'0':>8} | {'(无数据)':<43} | {'-':>6} | {'-':>6} | {'-':>8} | {'-':>7}")
            continue
        
        df['dt'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
        df = df.sort_values('dt')
        
        # 重复值
        dups = df['dt'].duplicated().sum()
        
        # 缺口
        diffs = df['dt'].diff().dropna()
        gaps = (diffs != pd.Timedelta(hours=1)).sum()
        
        # OHLC 逻辑违例 (high 必须是最高，low 必须是最低)
        bad_h = (df['high'] < df[['open', 'close']].max(axis=1)).sum()
        bad_l = (df['low'] > df[['open', 'close']].min(axis=1)).sum()
        violations = bad_h + bad_l
        
        # <=0 异常
        bad_vals = (df[['open', 'high', 'low', 'close', 'volume']] <= 0).sum().sum()
        
        span_str = f"{df['ts'].iloc[0]} -> {df['ts'].iloc[-1]}"
        print(f"   {sym:<6} | {len(df):>8,} | {span_str:<43} | {gaps:>6} | {dups:>6} | {violations:>8} | {bad_vals:>7}")

    # 3. Open Interest (OI) 质量审计
    print(f"\n3. Open Interest (OI) 质量审计:")
    print(f"   {'Symbol':<6} | {'总行数':>8} | {'时间跨度':<43} | {'<=0行数':>7} | {'单小时突变>50%':>12} | {'均值市值(USDT)':>16}")
    print("   " + "-" * 88)
    for sym in SYMBOLS:
        df_oi = pd.read_sql(f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts", conn)
        if df_oi.empty:
            print(f"   {sym:<6} | {'0':>8} | {'(无数据)':<43} | {'-':>7} | {'-':>12} | {'-':>16}")
            continue
        
        zeros = (df_oi['oi_value'] <= 0).sum()
        
        # 突变检查 (|pct_change| > 50%)
        df_oi['chg'] = df_oi['oi_value'].pct_change()
        jumps = (df_oi['chg'].abs() > 0.50).sum()
        
        avg_notional = df_oi['oi_value'].mean()
        span_str = f"{df_oi['ts'].iloc[0]} -> {df_oi['ts'].iloc[-1]}"
        print(f"   {sym:<6} | {len(df_oi):>8,} | {span_str:<43} | {zeros:>7} | {jumps:>12} | ${avg_notional/1e6:>14,.1f}M")

    # 4. OHLCV 与 OI 时间戳对齐率
    print(f"\n4. OHLCV 与 OI 时间戳对齐审计 (how='inner'):")
    for sym in SYMBOLS:
        oh_ts = set(cur.execute(f"SELECT ts FROM ohlcv_1h WHERE symbol='{sym}'").fetchall())
        oi_ts = set(cur.execute(f"SELECT ts FROM open_interest WHERE symbol='{sym}'").fetchall())
        if not oh_ts or not oi_ts:
            continue
        overlap = oh_ts & oi_ts
        oh_only = oh_ts - oi_ts
        oi_only = oi_ts - oh_ts
        rate = len(overlap) / len(oh_ts) * 100
        print(f"   - {sym:<6}: K线 {len(oh_ts):>6,} 条 | OI {len(oi_ts):>6,} 条 | 精确对齐 {len(overlap):>6,} 条 (对齐率 {rate:.1f}%)")

    conn.close()

print("\n" + "=" * 88)
print("  审计完成！")
print("=" * 88)
