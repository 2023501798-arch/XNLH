"""
BTC 单标的回测 — 与实盘完全一致
DB: D:/XNLH/shabi/alpha_os.db (服务器原始数据)
逻辑: build_signal + RegimeGate(IC>0.10 AND activity>=1.452%) + PortfolioBacktestEngine
全量数据 2021-01 ~ 2026-08
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/shabi'
sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

import sqlite3
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from backtest.portfolio_engine import PortfolioBacktestEngine
from trading.signal_builder import build_signal
from trading.strategy_config import get_step_size, get_min_qty, get_min_cost

DB = 'D:/XNLH/shabi/alpha_os.db'
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516
INIT_CAP = 547.0
SYM = 'BTC'

print('=' * 74)
print(f'  BTC 单标的回测 — 与实盘完全一致')
print(f'  DB: {DB}')
print(f'  Factor: oiv_chg_6h (lookback=24, threshold=20)')
print(f'  Gate: IC>{IC_THRESHOLD} AND activity>={ACTIVITY_THRESHOLD}')
print(f'  Engine: PortfolioBacktestEngine (Kill Switch FIXED)')
print(f'  Params: SL=5% Trail=4% TP=5% fee=0.05% slip=0.05% funding=0.01%/8h')
print(f'  Capital: ${INIT_CAP}, 1x, max_hold=24h, bar=6h')
print('=' * 74)

# === 加载数据 ===
conn = sqlite3.connect(DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()
print(f'  DB rows: OHLCV={len(ohlcv_raw):,}, OI={len(oi_raw):,}')

# === build_signal — 与实盘 100% 同源 ===
d6 = build_signal(SYM, ohlcv_raw, oi_raw, lookback=24, threshold=20)
if d6 is None:
    print(f'  {SYM}: No data')
    sys.exit(1)
d6 = d6.copy()
print(f'  {SYM} 6H bars: {len(d6)} | {d6.index[0]} -> {d6.index[-1]}')

# === RegimeGate: IC + activity — 与实盘完全一致 ===
d6['oi_chg'] = d6['oiv'].pct_change(1)
d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()

ic_7d = pd.Series(np.nan, index=d6.index)
for i in range(28, len(d6)):
    chunk = d6.iloc[i-28:i]
    v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
    if len(v) >= 15:
        ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
        ic_7d.iloc[i] = ic if not np.isnan(ic) else 0

# 门控
signal_gated = d6['signal'].astype(int).copy()
for i in range(len(d6)):
    if signal_gated.iloc[i] != 0:
        ic = ic_7d.iloc[i]
        act = d6['activity'].iloc[i]
        if np.isnan(ic) or np.isnan(act) or not (ic > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
            signal_gated.iloc[i] = 0

d6['signal'] = signal_gated

n_long = int((d6['signal'] == 1).sum())
n_short = int((d6['signal'] == -1).sum())
n_flat = int((d6['signal'] == 0).sum())
print(f'  Gated signals: {n_long + n_short} (LONG={n_long}, SHORT={n_short})')

# IC 统计
valid_ic = ic_7d.dropna()
if len(valid_ic) > 0:
    print(f'  IC: mean={valid_ic.mean():.4f}, median={valid_ic.median():.4f}, >0.10: {(valid_ic > 0.10).sum()}/{len(valid_ic)} ({(valid_ic > 0.10).sum()/len(valid_ic)*100:.1f}%)')

valid_act = d6['activity'].dropna()
if len(valid_act) > 0:
    print(f'  Activity: mean={valid_act.mean()*100:.3f}%, >=1.452%: {(valid_act >= ACTIVITY_THRESHOLD).sum()}/{len(valid_act)} ({(valid_act >= ACTIVITY_THRESHOLD).sum()/len(valid_act)*100:.1f}%)')

# === PortfolioBacktestEngine 单标的 — 与实盘参数完全一致 ===
eng = PortfolioBacktestEngine(
    weights={SYM: 1.0},
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
    stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    max_positions=1, sweep_last_position=True, sweep_reserve=0.98,
    kill_switch_dd=0.10, kill_switch_daily_loss=0.05,
    kill_switch_cooldown_bars=2, initial_capital=INIT_CAP,
)

res = eng.run({SYM: d6})
stats = res['stats']
trades = res['trades']
equity = res['equity']
ks = res['kill_switch']

n = len(trades)
wins = len([t for t in trades if t.get('capital_return', 0) > 0])
wr = wins / n * 100 if n > 0 else 0
gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
gl = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
pf = gp / gl if gl > 0 else float('inf')
ret_pct = (equity.iloc[-1] / INIT_CAP - 1) * 100

avg_win = np.mean([t['capital_return'] for t in trades if t['capital_return'] > 0]) * 100 if wins > 0 else 0
avg_loss = np.mean([t['capital_return'] for t in trades if t['capital_return'] <= 0]) * 100 if (n - wins) > 0 else 0

print(f'\n{"=" * 74}')
print(f'  BTC 回测结果')
print(f'  Period: {d6.index[0]} -> {d6.index[-1]} ({len(d6)} bars)')
print(f'{"=" * 74}')
print(f'  Trades: {n} ({wins}W / {n-wins}L)')
print(f'  Win Rate: {wr:.1f}%')
print(f'  Profit Factor: {pf:.2f}')
print(f'  Avg Win: {avg_win:+.2f}%')
print(f'  Avg Loss: {avg_loss:.2f}%')
print(f'  Total Return: {ret_pct:+.1f}%')
print(f'  Final Equity: ${equity.iloc[-1]:,.2f}')
print(f'  Max Equity: ${equity.max():,.2f}')
print(f'  Min Equity: ${equity.min():,.2f}')
print(f'  MDD: {stats.get("MDD%", 0)}%')
print(f'  Sharpe: {stats.get("Sharpe", 0)}')
print(f'  Kill Switch: triggers={ks["triggers"]}, halted_bars={ks["halted_bars"]}')
print(f'  Exit Types: {stats.get("ExitTypes", {})}')

# === 年度明细 ===
yearly = {}
for t in trades:
    ei = t.get('entry_idx', 0)
    if ei < len(equity):
        yr = str(equity.index[ei].year)
    else:
        yr = '?'
    if yr not in yearly:
        yearly[yr] = {'n': 0, 'w': 0, 'gp': 0.0, 'gl': 0.0}
    yearly[yr]['n'] += 1
    cr = t.get('capital_return', 0)
    if cr > 0:
        yearly[yr]['w'] += 1
        yearly[yr]['gp'] += cr
    else:
        yearly[yr]['gl'] += abs(cr)

print(f'\n--- 年度 ---')
print(f'  {"Year":<6} {"Trades":>7} {"WR":>6} {"PF":>6} {"NetRet%":>10} {"Equity$":>14}')
print(f'  ' + '-' * 55)
for yr in sorted(yearly.keys()):
    d = yearly[yr]
    wr_y = d['w'] / d['n'] * 100 if d['n'] > 0 else 0
    pf_y = d['gp'] / d['gl'] if d['gl'] > 0 else float('inf')
    yr_end = pd.Timestamp(f'{yr}-12-31', tz='UTC')
    eq_idx = equity.index.get_indexer([yr_end], method='nearest')[0]
    eq_val = equity.iloc[eq_idx] if eq_idx < len(equity) else equity.iloc[-1]
    print(f'  {yr:<6} {d["n"]:>7} {wr_y:>5.1f}% {pf_y:>6.2f} {d["gp"]-d["gl"]:>+9.1f}% {eq_val:>13.2f}')

# === 逐笔明细 ===
print(f'\n--- 逐笔明细 ({n}笔) ---')
print(f'{"#":>4} {"Dir":<6} {"Entry":<20} {"Exit":<20} {"Type":<16} {"NetRet%":>9} {"Equity$":>10}')
print('-' * 90)
trades_sorted = sorted(trades, key=lambda t: (t.get('exit_idx', 0), t.get('entry_idx', 0)))
for i, t in enumerate(trades_sorted, 1):
    d = 'LONG' if t['direction'] == 1 else 'SHORT'
    et = str(d6.index[t['entry_idx']])[:19] if t['entry_idx'] < len(d6) else ''
    xt = str(d6.index[t['exit_idx']])[:19] if t['exit_idx'] < len(d6) else ''
    xt2 = t.get('exit_type', '')[:14]
    r = t.get('capital_return', 0) * 100
    eq_i = min(t['exit_idx'], len(equity) - 1)
    eq = equity.iloc[eq_i]
    print(f'{i:>4} {d:<6} {et:<20} {xt:<20} {xt2:<16} {r:>8.2f}% {eq:>9.2f}')
