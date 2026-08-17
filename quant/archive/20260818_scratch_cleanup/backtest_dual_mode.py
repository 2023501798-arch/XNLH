"""
dual_mode_1h 策略全量回测验证
==============================
数据源: alpha_os.db (SNDK + SPCX, 2026-04~08)
信号:   trading.signal_builder.build_dual_mode_opening_signal (物理同源)
引擎:   backtest.engine.SLTPEngine
参数:   冻结参数 v2.0 (hold=3h, wick=0.38, body=0.55, SL=3%, TS=1.5%, 2x)
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3, pandas as pd, numpy as np
from backtest.engine import SLTPEngine
from trading.signal_builder import build_dual_mode_opening_signal

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
conn.close()

print(f"数据加载: {len(ohlcv_raw)} rows")
print(f"标的: {ohlcv_raw['symbol'].unique().tolist()}")

# ============================================================
# 冻结参数 (与 shadow_dual_mode.py / alpha_engine.py 完全一致)
# ============================================================
FROZEN_SIG = dict(hold_hours=3, wick_threshold=0.38, body_threshold=0.55)
FROZEN_ENGINE = dict(
    fixed_sl=0.03,
    trailing_sl=0.015,
    take_profit=0.99,
    pos_size=1.0,       # 单标的满仓 (组合权重在汇总层体现)
    leverage=2.0,
    fee_taker=0.0005,
    fee_maker=0.0002,
    slippage=0.0003,
    stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold=3,          # 3 bars = 3 hours (1H 频率)
    bar_hours=1.0,
    bars_per_year=8760,
    reentry_block=True
)

WEIGHTS = {'SNDK': 0.75, 'SPCX': 0.25}

# ============================================================
# 1. 主策略回测: SNDK + SPCX
# ============================================================
results = {}
all_trades = []

for sym in ['SNDK', 'SPCX']:
    print(f"\n{'='*70}")
    print(f"  {sym} — dual_mode_1h 全量回测")
    print(f"{'='*70}")

    df = build_dual_mode_opening_signal(sym, ohlcv_raw, **FROZEN_SIG)
    if df is None or df.empty:
        print(f"  NO DATA for {sym}")
        continue

    df = df.set_index('ts').sort_index()

    signal = df['signal'].astype(int)
    sl_prices = df['sl_price']

    n_signals = int((signal != 0).sum())
    n_long = int((signal == 1).sum())
    n_short = int((signal == -1).sum())
    print(f"  bars={len(df)}, signals={n_signals} (L={n_long} S={n_short})")
    print(f"  range: {df.index[0]} ~ {df.index[-1]}")

    engine = SLTPEngine(**FROZEN_ENGINE)
    stats, trades, equity = engine.run(df, signal, sl_prices=sl_prices)

    print(f"\n  --- {sym} 绩效 ---")
    for k in ['Trades', 'WR%', 'PF', 'TotalRet%', 'AnnRet%', 'MDD%', 'Sharpe', 'Calmar',
              'AvgWin%', 'AvgLoss%', 'AvgHold', 'Capital_Expectancy%', 'discrepancy']:
        print(f"  {k:25s}: {stats.get(k, 'N/A')}")
    print(f"  ExitTypes: {stats.get('ExitTypes', {})}")

    results[sym] = {'stats': stats, 'trades': trades, 'equity': equity, 'df': df}
    for t in trades:
        t['symbol'] = sym
        all_trades.append(t)

# ============================================================
# 2. 组合汇总 (SNDK 75% + SPCX 25%)
# ============================================================
print(f"\n{'='*70}")
print(f"  组合汇总 (SNDK 75% + SPCX 25%, 2x 杠杆)")
print(f"{'='*70}")

# 组合收益 = 各标的收益 × 权重
portfolio_trades = []
for t in all_trades:
    t_copy = t.copy()
    t_copy['capital_return_weighted'] = t['capital_return'] * WEIGHTS.get(t['symbol'], 0)
    portfolio_trades.append(t_copy)

total_trades = len(portfolio_trades)
wins = len([t for t in portfolio_trades if t.get('capital_return', 0) > 0])
gp = sum(t.get('capital_return_weighted', 0) for t in portfolio_trades if t.get('capital_return', 0) > 0)
gl = abs(sum(t.get('capital_return_weighted', 0) for t in portfolio_trades if t.get('capital_return', 0) <= 0))
pf = gp / gl if gl > 0 else float('inf')
wr = wins / total_trades * 100 if total_trades else 0
net_ret = sum(t.get('capital_return_weighted', 0) for t in portfolio_trades)

print(f"  总笔数:     {total_trades}")
print(f"  胜率:       {wr:.1f}%")
print(f"  盈亏比(PF): {pf:.2f}")
print(f"  总盈利:     +{gp*100:.2f}%")
print(f"  总亏损:     -{gl*100:.2f}%")
print(f"  净收益:     {net_ret*100:+.2f}%")

# 按标的
print(f"\n  --- 按标的 ---")
for sym in ['SNDK', 'SPCX']:
    if sym not in results:
        continue
    s = results[sym]['stats']
    print(f"  {sym} (权重{WEIGHTS[sym]*100:.0f}%): {s['Trades']}笔, WR={s['WR%']:.1f}%, PF={s['PF']:.2f}, "
          f"Ret={s['TotalRet%']:+.2f}%, MDD={s['MDD%']:.2f}%, Sharpe={s['Sharpe']:.2f}")

# 按月
print(f"\n  --- 按月 ---")
trade_df = pd.DataFrame(portfolio_trades)
if not trade_df.empty and 'entry_idx' in trade_df.columns:
    trade_df['entry_ts'] = trade_df.apply(
        lambda r: results[r['symbol']]['df'].index[r['entry_idx']]
                  if r['entry_idx'] < len(results[r['symbol']]['df']) else None, axis=1)
    trade_df['month'] = pd.to_datetime(trade_df['entry_ts'], utc=True).dt.strftime('%Y-%m')
    print(f"  {'月份':<8} {'笔数':>4} {'胜率':>6} {'月收益%':>10}")
    print("  " + "-" * 35)
    for month, group in trade_df.groupby('month'):
        mn = len(group)
        mw = len(group[group['capital_return'] > 0])
        mr = sum(group['capital_return_weighted']) * 100
        print(f"  {month:<8} {mn:>4} {mw/mn*100:>5.1f}% {mr:>9.2f}%")

# ============================================================
# 3. 逐笔明细
# ============================================================
print(f"\n  --- 逐笔明细 ({total_trades}笔) ---")
print(f"  {'#':>3} {'标的':<5} {'方向':<6} {'入场时间':<20} {'出场类型':<16} {'净收益%':>8} {'持仓h':>5}")
print("  " + "-" * 75)
for i, t in enumerate(portfolio_trades, 1):
    d = 'LONG' if t['direction'] == 1 else 'SHORT'
    sym = t['symbol']
    entry_ts = results[sym]['df'].index[t['entry_idx']]
    et = t.get('exit_type', '')[:14]
    r = t.get('capital_return', 0) * 100
    h = t.get('bars_held', 0)
    print(f"  {i:>3} {sym:<5} {d:<6} {str(entry_ts)[:19]:<20} {et:<16} {r:>7.2f}% {h:>5}h")

# ============================================================
# 4. Buy & Hold 对照
# ============================================================
print(f"\n  --- Buy & Hold 对照 ---")
for sym in ['SNDK', 'SPCX']:
    if sym not in results:
        continue
    df = results[sym]['df']
    bh_ret = (df['close'].iloc[-1] / df['close'].iloc[0] - 1) * 100
    s = results[sym]['stats']
    print(f"  {sym}: B&H={bh_ret:+.2f}%, 策略={s['TotalRet%']:+.2f}%, 超额={s['TotalRet%']-bh_ret:+.2f}%")
