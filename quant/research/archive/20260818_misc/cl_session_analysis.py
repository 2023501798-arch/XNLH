#!/usr/bin/env python3
"""
CL (Crude Oil) 时段分析 + 双模态信号探索
==========================================
1. 成交量按小时分布 — 找出原油的活跃时段
2. 在活跃时段测试 dual_mode 信号 — wick/body 阈值是否有效
3. 对比美股开盘时段 vs 能源时段的表现
"""
import requests, json, sys, sqlite3
from datetime import datetime, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / 'quant'))

import pandas as pd
import numpy as np

# ============================================================
# 1. 加载 CL 数据 (已有在 semiconductor_data.db)
# ============================================================

DB_PATH = 'd:/XNLH/data/semiconductor_data.db'
con = sqlite3.connect(DB_PATH)
df = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='CL' ORDER BY ts", con)
con.close()

df['ts_dt'] = pd.to_datetime(df['ts'], utc=True)
df = df.sort_values('ts_dt').reset_index(drop=True)
for col in ['open','high','low','close','volume']:
    df[col] = df[col].astype(float)

print("=" * 100)
print("  CL (Crude Oil WTI) 时段分析")
print("=" * 100)

print(f"\n  数据: {len(df)} 行, {df['ts'].iloc[0]} ~ {df['ts'].iloc[-1]}")
print(f"  价格: ${df['low'].min():.2f} ~ ${df['high'].max():.2f}")

# ============================================================
# 2. 成交量按小时分布 — 找出原油活跃时段
# ============================================================

print("\n" + "=" * 100)
print("  成交量按 UTC 小时分布")
print("=" * 100)

df['hour'] = df['ts_dt'].dt.hour
df['weekday'] = df['ts_dt'].dt.weekday

# 工作日 only
df_wkday = df[df['weekday'] < 5].copy()
hour_vol = df_wkday.groupby('hour')['volume'].mean()
hour_vol_pct = hour_vol / hour_vol.sum() * 100

print(f"\n  {'UTC小时':8s} {'北京时间':8s} {'平均成交量':>12s} {'占比':>6s}  分布")
print(f"  {'-'*8} {'-'*8} {'-'*12} {'-'*6}  {'-'*40}")

peak_hours = []
for h in range(24):
    v = hour_vol.get(h, 0)
    p = hour_vol_pct.get(h, 0)
    bar = '#' * int(p * 2)
    bj = f"{(h+8)%24:02d}:00"
    flag = ''
    if v > hour_vol.mean() * 1.5:
        flag = ' <<<' 
        peak_hours.append(h)
    print(f"  {h:02d}:00   {bj:8s} {v:>12.0f} {p:>5.1f}%  {bar}{flag}")

print(f"\n  高活跃时段 (成交量 > 均值1.5x): {peak_hours}")

# ============================================================
# 3. 成交量按 4 小时块分析 — 识别能源交易时段
# ============================================================

print("\n" + "=" * 100)
print("  成交量按 4 小时时段块")
print("=" * 100)

blocks = {
    '00-03 UTC (亚洲早盘)': range(0, 4),
    '04-07 UTC (亚洲午盘)': range(4, 8),
    '08-11 UTC (欧洲早盘)': range(8, 12),
    '12-15 UTC (欧洲午盘/美股前)': range(12, 16),
    '16-19 UTC (美股午盘)': range(16, 20),
    '20-23 UTC (美股尾盘/亚洲夜)': range(20, 24),
}

print(f"\n  {'时段':30s} {'平均成交量':>12s} {'占比':>6s}")
print(f"  {'-'*30} {'-'*12} {'-'*6}")
for name, hrs in blocks.items():
    v = df_wkday[df_wkday['hour'].isin(hrs)]['volume'].mean()
    total = hour_vol.sum()
    v_block = df_wkday[df_wkday['hour'].isin(hrs)]['volume'].sum()
    pct = v_block / total * 100
    print(f"  {name:30s} {v:>12.0f} {pct:>5.1f}%")

# ============================================================
# 4. 在不同时段测试 dual_mode 信号
# ============================================================

print("\n" + "=" * 100)
print("  dual_mode 信号在不同时段的表现")
print("=" * 100)

sys.path.insert(0, str(PROJECT_ROOT / 'quant'))
from trading.signal_builder import build_dual_mode_opening_signal
from backtest.engine import SLTPEngine

# 原始 build_dual_mode_opening_signal 固定在 13-20 UTC 美股时段
# 我们需要测试不同时段 — 手动构建信号

def build_custom_session_signal(df, session_hours, hold_hours=3,
                                wick_threshold=0.38, body_threshold=0.55):
    """在指定时段构建双模态信号"""
    d = df.copy()
    d['hour_utc'] = d['ts_dt'].dt.hour
    d['date_utc'] = d['ts_dt'].dt.date

    d['ema_9'] = d['close'].ewm(span=9).mean()
    d['ema_21'] = d['close'].ewm(span=21).mean()
    d['range_len'] = d['high'] - d['low'] + 1e-6
    d['body_len'] = abs(d['close'] - d['open'])
    d['body_ratio'] = d['body_len'] / d['range_len']
    d['lower_wick_ratio'] = (d[['open','close']].min(axis=1) - d['low']) / d['range_len']
    d['upper_wick_ratio'] = (d['high'] - d[['open','close']].max(axis=1)) / d['range_len']

    sig = pd.Series(0, index=d.index)
    sl_prices = pd.Series(np.nan, index=d.index)

    session_set = set(session_hours)
    unique_dates = sorted(d['date_utc'].unique())

    for cur_date in unique_dates:
        if cur_date.weekday() >= 5:
            continue
        day_indices = d[d['date_utc'] == cur_date].index
        session_indices = [i for i in day_indices if d.loc[i, 'hour_utc'] in session_set]
        if len(session_indices) < 2:
            continue

        open_idx = session_indices[0]
        range_high = d.loc[open_idx, 'high']
        range_low = d.loc[open_idx, 'low']

        has_entered = False
        # 入场窗口 = session 开始后第 2-4 根 bar
        entry_indices = session_indices[1:min(5, len(session_indices))]

        for idx in entry_indices:
            if has_entered:
                break
            cur_bar = d.loc[idx]
            prev_bar = d.loc[idx - 1]

            is_bull_sweep = (cur_bar['lower_wick_ratio'] > wick_threshold or
                           prev_bar['lower_wick_ratio'] > wick_threshold) and \
                           (cur_bar['close'] > cur_bar['ema_21']) and \
                           (cur_bar['close'] > cur_bar['open'])
            is_bear_sweep = (cur_bar['upper_wick_ratio'] > wick_threshold or
                           prev_bar['upper_wick_ratio'] > wick_threshold) and \
                           (cur_bar['close'] < cur_bar['ema_21']) and \
                           (cur_bar['close'] < cur_bar['open'])
            is_bull_break = (cur_bar['close'] > range_high) and \
                           (cur_bar['body_ratio'] > body_threshold) and \
                           (cur_bar['close'] > cur_bar['ema_9']) and \
                           (cur_bar['close'] > cur_bar['open'])
            is_bear_break = (cur_bar['close'] < range_low) and \
                           (cur_bar['body_ratio'] > body_threshold) and \
                           (cur_bar['close'] < cur_bar['ema_9']) and \
                           (cur_bar['close'] < cur_bar['open'])

            if is_bull_sweep or is_bull_break:
                dir_val = 1
                sl_val = min(cur_bar['low'], prev_bar['low']) * 0.997 if is_bull_sweep else cur_bar['open'] * 0.997
                has_entered = True
            elif is_bear_sweep or is_bear_break:
                dir_val = -1
                sl_val = max(cur_bar['high'], prev_bar['high']) * 1.003 if is_bear_sweep else cur_bar['open'] * 1.003
                has_entered = True
            else:
                continue

            for h in range(hold_hours):
                target_idx = idx + h
                if target_idx < len(d) and d.loc[target_idx, 'date_utc'] == cur_date:
                    sig.loc[target_idx] = dir_val
                    sl_prices.loc[target_idx] = sl_val

    d['signal'] = sig
    d['sl_price'] = sl_prices
    return d

# 测试不同时段
sessions = {
    '美股开盘 13-20 UTC (当前)': list(range(13, 21)),
    '欧洲早盘 08-12 UTC': list(range(8, 13)),
    '能源时段 14-18 UTC (NYMEX)': list(range(14, 19)),
    '伦敦+纽约 13-17 UTC': list(range(13, 18)),
    '亚洲夜 00-04 UTC': list(range(0, 5)),
    '全天 00-24 UTC': list(range(24)),
}

HOLD = 3
WICK = 0.38
BODY = 0.55

for name, hours in sessions.items():
    df_test = df[df['ts'] >= '2026-05-01'].copy()
    if len(df_test) < 200:
        continue

    df_sig = build_custom_session_signal(df_test, hours, hold_hours=HOLD,
                                         wick_threshold=WICK, body_threshold=BODY)
    n_sig = (df_sig['signal'] != 0).sum()
    if n_sig == 0:
        print(f"\n  {name}: 无信号")
        continue

    d = df_sig.copy()
    d['ts'] = pd.to_datetime(d['ts'], utc=True)
    d = d.set_index('ts')
    engine = SLTPEngine(
        fixed_sl=0.03, trailing_sl=0.015, take_profit=0.15,
        pos_size=1.0, leverage=2.0,
        fee_taker=0.0005, fee_maker=0.0002,
        slippage=0.0003, stop_slippage_mult=3.0,
        funding_rate_per_8h=0.0001,
        max_hold=HOLD, bar_hours=1.0, bars_per_year=8760,
        reentry_block=True
    )
    stats, trades, eq = engine.run(d, d['signal'], sl_prices=d['sl_price'])

    print(f"\n  {name} ({n_sig}信号bar):")
    print(f"    交易: {stats['Trades']}笔  胜率: {stats['WR%']:.1f}%  PF: {stats['PF']:.2f}")
    print(f"    收益: {stats['TotalRet%']:+.2f}%  MDD: {stats['MDD%']:.2f}%  Sharpe: {stats['Sharpe']:.3f}")
    print(f"    出场: {stats.get('ExitTypes', {})}")

# ============================================================
# 5. 原油波动率按时段分析 — 哪个时段最适合做双模态
# ============================================================

print("\n" + "=" * 100)
print("  原油时段波动率分析 (1H bar 振幅)")
print("=" * 100)

df_wkday['bar_range_pct'] = (df_wkday['high'] - df_wkday['low']) / df_wkday['close'] * 100

print(f"\n  {'时段':30s} {'平均振幅%':>10s} {'中位振幅%':>10s} {'>2%占比':>8s}")
print(f"  {'-'*30} {'-'*10} {'-'*10} {'-'*8}")
for name, hrs in blocks.items():
    sub = df_wkday[df_wkday['hour'].isin(hrs)]
    if len(sub) == 0:
        continue
    avg = sub['bar_range_pct'].mean()
    med = sub['bar_range_pct'].median()
    pct_big = (sub['bar_range_pct'] > 2).sum() / len(sub) * 100
    print(f"  {name:30s} {avg:>9.2f}% {med:>9.2f}% {pct_big:>7.1f}%")

print("\n  完成")
