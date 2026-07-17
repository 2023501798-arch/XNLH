"""
逐日回测：ask_pressure<-0.3 有/无 Vol 过滤
==========================================
用标准引擎，按天拆分，对比每天表现。
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant/backtest')
import ob_signals
ob_signals.DB_PATH = 'D:/XNLH/data/orderbook.db'

from ob_signals import load_orderbook
from run_ob_backtest import run_backtest_shared
import numpy as np

df = load_orderbook()
print(f'Data: {len(df)} rows, {df.timestamp.min()} ~ {df.timestamp.max()}\n')

# Split by US session (22:00-04:00 Beijing = 14:00-20:00 UTC)
# Each "trading day" = 22:00 Beijing to 04:00+1 Beijing
# We'll group by the date of the 22:00 start
df['hour'] = df['timestamp'].dt.hour + df['timestamp'].dt.minute / 60.0
df['date_label'] = df['timestamp'].dt.strftime('%m-%d')

# Define trading sessions: 22:00-04:00
# 7/5 22:00 ~ 7/6 04:00 = session "7/5"
# 7/6 22:00 ~ 7/7 04:00 = session "7/6"
# 7/7 22:00 ~ 7/8 04:00 = session "7/7"
# Also include 7/8 22:00 ~ 7/9 04:00 if data exists

sessions = [
    ('7/5 美股盘', '2026-07-05 22:00:00', '2026-07-06 04:00:00'),
    ('7/6 美股盘', '2026-07-06 22:00:00', '2026-07-07 04:00:00'),
    ('7/7 美股盘', '2026-07-07 22:00:00', '2026-07-08 04:00:00'),
    ('7/8 美股盘', '2026-07-08 22:00:00', '2026-07-09 04:00:00'),
    # Also test full days for more data
    ('7/6 全天', '2026-07-06 00:00:00', '2026-07-07 00:00:00'),
    ('7/7 全天', '2026-07-07 00:00:00', '2026-07-08 00:00:00'),
    ('7/8 全天', '2026-07-08 00:00:00', '2026-07-09 00:00:00'),
]

cfg_base = {
    'symbols': ['SNDK', 'MU', 'SKHYNIX', 'HYPE', 'ZEC', 'SPCX', 'XAU', 'SOXL', 'SOL', 'BTC', 'ETH'],
    'direction': 'short',
    'tp_pct': 0.005,
    'sl_pct': 0.01,
    'max_hold_hours': 4,
    'pos_pct': 0.2,
    'leverage': 1.0,
    'fee_taker': 0.0005,
    'fee_maker': 0.0002,
    'slippage_bps': 2.0,
    'us_hours_only': True,
}

def run_single(df_slice, cfg):
    trades, eq = run_backtest_shared(df_slice, cfg)
    if not trades:
        return None
    wins = [t for t in trades if t['pnl'] > 0]
    losses = [t for t in trades if t['pnl'] <= 0]
    wr = len(wins) / len(trades) * 100
    pf = abs(sum(t['pnl'] for t in wins)) / abs(sum(t['pnl'] for t in losses)) if losses and sum(t['pnl'] for t in losses) != 0 else 999
    pnl = sum(t['pnl'] for t in trades)
    eq_vals = eq['equity'].values
    mdd = ((eq_vals - np.maximum.accumulate(eq_vals)) / np.maximum.accumulate(eq_vals)).min() * 100
    return {'trades': len(trades), 'wr': round(wr, 1), 'pf': round(pf, 2), 'pnl': round(pnl, 2), 'mdd': round(mdd, 2)}


print('=' * 80)
print('  ask_pressure<-0.3 逐日回测: 无过滤 vs +Vol过滤')
print('=' * 80)

# Table header
print(f'\n{"Session":14s} │ {"无过滤":>20s} │ {"+Vol过滤":>20s} │ {"ΔPF":>6s}')
print(f'{"":14s} │ {"# WR% PF PnL":>20s} │ {"# WR% PF PnL":>20s} │')
print('─' * 75)

for label, start, end in sessions:
    mask = (df['timestamp'] >= start) & (df['timestamp'] < end)
    df_slice = df[mask]
    if len(df_slice) < 50:
        continue

    # No filter
    cfg_no = cfg_base.copy()
    cfg_no['signal'] = 'ask_pressure'
    cfg_no['threshold'] = 0.3
    cfg_no['us_hours_only'] = False  # already filtered by date range
    r_no = run_single(df_slice, cfg_no)

    # With Vol filter (ask_pressure_regime filters uptrend + high_vol)
    cfg_vol = cfg_base.copy()
    cfg_vol['signal'] = 'ask_pressure_regime'
    cfg_vol['threshold'] = 0.3
    cfg_vol['us_hours_only'] = False
    r_vol = run_single(df_slice, cfg_vol)

    if r_no and r_vol:
        no_str = f'{r_no["trades"]:>3d} {r_no["wr"]:>4.0f}% {r_no["pf"]:>4.1f} {r_no["pnl"]:>+6.1f}'
        vol_str = f'{r_vol["trades"]:>3d} {r_vol["wr"]:>4.0f}% {r_vol["pf"]:>4.1f} {r_vol["pnl"]:>+6.1f}'
        delta = r_vol['pf'] - r_no['pf']
        print(f'{label:14s} │ {no_str:>20s} │ {vol_str:>20s} │ {delta:>+5.2f}')
    elif r_no:
        no_str = f'{r_no["trades"]:>3d} {r_no["wr"]:>4.0f}% {r_no["pf"]:>4.1f} {r_no["pnl"]:>+6.1f}'
        print(f'{label:14s} │ {no_str:>20s} │ {"0 trades":>20s} │')
    else:
        print(f'{label:14s} │ {"0 trades":>20s} │ {"0 trades":>20s} │')

# Total
print('─' * 75)
print(f'{"全量":14s} │', end=' ')

cfg_no = cfg_base.copy()
cfg_no['signal'] = 'ask_pressure'
cfg_no['threshold'] = 0.3
r_no = run_single(df, cfg_no)

cfg_vol = cfg_base.copy()
cfg_vol['signal'] = 'ask_pressure_regime'
cfg_vol['threshold'] = 0.3
r_vol = run_single(df, cfg_vol)

if r_no and r_vol:
    no_str = f'{r_no["trades"]:>3d} {r_no["wr"]:>4.0f}% {r_no["pf"]:>4.1f} {r_no["pnl"]:>+6.1f}'
    vol_str = f'{r_vol["trades"]:>3d} {r_vol["wr"]:>4.0f}% {r_vol["pf"]:>4.1f} {r_vol["pnl"]:>+6.1f}'
    delta = r_vol['pf'] - r_no['pf']
    print(f'{no_str:>20s} │ {vol_str:>20s} │ {delta:>+5.2f}')
