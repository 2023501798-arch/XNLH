"""CL 回测 — 直接 SSH 拉数据"""
import sys, os, json, subprocess
from pathlib import Path

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT.parent))

import pandas as pd
import numpy as np
import sqlite3

print("=" * 100)
print("  CL (Celestica) 数据拉取 + 审计 + 回测")
print("=" * 100)

# 1. 通过 SSH 在服务器上拉取 CL 数据
print("\n  -> SSH 服务器拉取 CLUSDT 1H...")

result = subprocess.run(
    ['ssh', '-i', os.path.expanduser('~/.ssh/xnlh-new'),
     '-o', 'StrictHostKeyChecking=no',
     'ubuntu@43.160.193.84',
     'python3 /tmp/cl_fetch.py'],
    capture_output=True, text=True, timeout=60, encoding='utf-8'
)

if result.returncode != 0:
    print(f"  SSH stderr: {result.stderr[:300]}")
    sys.exit(1)

try:
    records = json.loads(result.stdout)
except:
    print(f"  JSON 解析失败, stdout 前 200 字符: {result.stdout[:200]}")
    sys.exit(1)

print(f"  -> 拉取到 {len(records)} 行")

# 写入数据库
DB_PATH = 'd:/XNLH/data/semiconductor_data.db'
con = sqlite3.connect(DB_PATH)
for r in records:
    con.execute(
        'INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) '
        'VALUES (?,?,?,?,?,?,?)',
        (r['ts'], r['symbol'], r['open'], r['high'], r['low'], r['close'], r['volume'])
    )
con.commit()
con.close()
print(f"  -> 已写入数据库")

df_cl = pd.DataFrame(records)

# 2. 数据审计
print("\n" + "=" * 100)
print("  数据质量审计")
print("=" * 100)

df_cl['ts_dt'] = pd.to_datetime(df_cl['ts'], utc=True)
df_cl = df_cl.sort_values('ts_dt').reset_index(drop=True)
for col in ['open', 'high', 'low', 'close', 'volume']:
    df_cl[col] = df_cl[col].astype(float)

n_days = (df_cl['ts_dt'].iloc[-1] - df_cl['ts_dt'].iloc[0]).days
print(f"\n  行数: {len(df_cl)}, 覆盖: {df_cl['ts'].iloc[0]} ~ {df_cl['ts'].iloc[-1]} ({n_days}天)")

# UTC 偏移检查
hour_vol = df_cl.groupby(df_cl['ts_dt'].dt.hour)['volume'].mean()
peak_hour = hour_vol.idxmax()
print(f"  成交量峰值: {peak_hour}:00 UTC (期望13-14)")
print(f"    13:00={hour_vol.get(13,0):.0f}, 14:00={hour_vol.get(14,0):.0f}, 21:00={hour_vol.get(21,0):.0f}")

# 周末/工作日
df_cl['weekday'] = df_cl['ts_dt'].dt.weekday
wkday = df_cl[df_cl['weekday'] < 5]['volume'].mean()
wkend = df_cl[df_cl['weekday'] >= 5]['volume'].mean()
print(f"  周末/工作日成交量比: {wkday/wkend:.1f}x" if wkend > 0 else "  周末无数据")

# 价格
print(f"  价格: ${df_cl['low'].min():.2f} ~ ${df_cl['high'].max():.2f} (avg ${df_cl['close'].mean():.2f})")
zero = (df_cl[['open','high','low','close']] <= 0).any(axis=1).sum()
ohlc_bad = ((df_cl['high'] < df_cl['low']) | (df_cl['high'] < df_cl['open']) |
            (df_cl['high'] < df_cl['close']) | (df_cl['low'] > df_cl['open']) |
            (df_cl['low'] > df_cl['close'])).sum()
print(f"  零/负价格: {zero}, OHLC错误: {ohlc_bad}, 重复: {df_cl['ts'].duplicated().sum()}")

# 缺口
diffs = df_cl['ts_dt'].diff().dropna()
gaps = diffs[diffs > pd.Timedelta(hours=72)]
print(f"  缺口>72h: {len(gaps)}")
for g in gaps.items():
    idx = g[0]
    if idx > 0:
        print(f"    {df_cl.loc[idx-1,'ts']} -> {df_cl.loc[idx,'ts']}")

# 3. 回测
print("\n" + "=" * 100)
print("  dual_mode_1h 回测")
print("=" * 100)

from trading.signal_builder import build_dual_mode_opening_signal
from backtest.engine import SLTPEngine

HOLD, WICK, BODY = 3, 0.38, 0.55
STARTS = ['2026-04-01', '2026-05-01', '2026-06-01', '2026-07-01']

for start in STARTS:
    df_sub = df_cl[df_cl['ts'] >= start].copy()
    if len(df_sub) < 200:
        print(f"\n  CL {start}: 数据不足({len(df_sub)}行)")
        continue

    df_sig = build_dual_mode_opening_signal('CL', df_sub, hold_hours=HOLD,
                                            wick_threshold=WICK, body_threshold=BODY)
    if df_sig is None or df_sig.empty:
        print(f"\n  CL {start}: 无信号")
        continue

    n_sig = (df_sig['signal'] != 0).sum()
    if n_sig == 0:
        print(f"\n  CL {start}: 信号bar=0")
        continue

    d = df_sig.set_index('ts')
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

    print(f"\n  CL {start} ({len(df_sub)}行, {n_days}天, 信号={n_sig}bar):")
    print(f"    交易: {stats['Trades']}笔  胜率: {stats['WR%']:.1f}%  PF: {stats['PF']:.2f}")
    print(f"    收益: {stats['TotalRet%']:+.2f}%  MDD: {stats['MDD%']:.2f}%  Sharpe: {stats['Sharpe']:.3f}")
    print(f"    均赢/均亏: +{stats['AvgWin%']:.2f}% / {stats['AvgLoss%']:.2f}%")
    print(f"    出场: {stats.get('ExitTypes', {})}")

# 4. SNDK/MU 对比
print("\n" + "=" * 100)
print("  SNDK / MU 对比 (同参数)")
print("=" * 100)

con = sqlite3.connect(DB_PATH)
for sym in ['SNDK', 'MU']:
    df_sym = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", con)
    for start in STARTS:
        df_sub = df_sym[df_sym['ts'] >= start].copy()
        if len(df_sub) < 200:
            continue
        df_sig = build_dual_mode_opening_signal(sym, df_sub, hold_hours=HOLD,
                                                wick_threshold=WICK, body_threshold=BODY)
        if df_sig is None or df_sig.empty:
            continue
        n_sig = (df_sig['signal'] != 0).sum()
        if n_sig == 0:
            continue
        d = df_sig.set_index('ts')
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
        print(f"  {sym} {start}: {stats['Trades']}笔 胜率={stats['WR%']:.1f}% PF={stats['PF']:.2f} "
              f"收益={stats['TotalRet%']:+.2f}% MDD={stats['MDD%']:.2f}%")
con.close()

print("\n  完成")
