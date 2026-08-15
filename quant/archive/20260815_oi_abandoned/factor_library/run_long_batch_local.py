"""
盘口做多因子本地批量回测
========================
在本地跑，不依赖服务器。
9个通过 Layer 1 的信号，用标准引擎跑全量回测。
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant/backtest')

# Override DB_PATH to local
import ob_signals
ob_signals.DB_PATH = 'D:/XNLH/data/orderbook.db'

from ob_signals import SignalFactory, load_orderbook, split_by_symbol, _REGISTRY, register
from run_ob_backtest import run_backtest_shared
import numpy as np

# Register custom long signals
@register("wall_long")
def signal_wall_long(df, threshold=1.5, **_):
    """买墙>卖墙 N 倍 → 做多"""
    return (df['bid_wall_20'] > df['ask_wall_20'] * threshold).astype(int)

@register("depth_vanish_ask_long")
def signal_depth_vanish_ask(df, threshold=0.5, **_):
    """卖盘撤退：ask_wall < 50% 均值 → 做多"""
    rolling_mean = df['ask_wall_20'].rolling(30, min_periods=5).mean()
    return (df['ask_wall_20'] / (rolling_mean + 1e-10) < threshold).astype(int)

@register("depth_surge_bid_long")
def signal_depth_surge_bid_long(df, threshold=2.0, **_):
    """买盘暴增：bid_wall > N 倍均值 → 做多"""
    rolling_mean = df['bid_wall_20'].rolling(30, min_periods=5).mean()
    return (df['bid_wall_20'] / (rolling_mean + 1e-10) > threshold).astype(int)

@register("surge_vanish_long")
def signal_surge_vanish_long(df, **_):
    """买盘暴增 OR 卖盘撤退 → 做多"""
    rolling_mean_bid = df['bid_wall_20'].rolling(30, min_periods=5).mean()
    rolling_mean_ask = df['ask_wall_20'].rolling(30, min_periods=5).mean()
    surge = (df['bid_wall_20'] / (rolling_mean_bid + 1e-10) > 2.0)
    vanish = (df['ask_wall_20'] / (rolling_mean_ask + 1e-10) < 0.5)
    return (surge | vanish).astype(int)

@register("imb_wall_long")
def signal_imb_wall_long(df, **_):
    """买压 + 买墙 → 做多"""
    imb = df['imbalance'] > 0.3
    wall = df['bid_wall_20'] > df['ask_wall_20'] * 1.2
    return (imb & wall).astype(int)


print('Loading local orderbook data...')
df = load_orderbook()
print(f'Data: {len(df)} rows, {df["symbol"].nunique()} symbols\n')

# 9 signals with 30s avg > 0.004%
signals_to_test = [
    ('imb_short', {'threshold': 0.3}, 'imb>0.3 做多'),
    ('imb_short', {'threshold': 0.5}, 'imb>0.5 做多'),
    ('imb_short', {'threshold': 0.7}, 'imb>0.7 做多'),
    ('wall_long', {'threshold': 1.5}, 'wall_long 1.5x'),
    ('wall_long', {'threshold': 2.0}, 'wall_long 2.0x'),
    ('depth_vanish_ask_long', {'threshold': 0.5}, '卖盘撤退'),
    ('depth_surge_bid_long', {'threshold': 2.0}, '买盘暴增'),
    ('surge_vanish_long', {}, '暴增+撤退'),
    ('imb_wall_long', {}, '买压+买墙'),
]

base_cfg = {
    'symbols': ['SNDK', 'MU', 'SKHYNIX', 'HYPE', 'ZEC', 'SPCX', 'XAU', 'SOXL', 'SOL', 'BTC', 'ETH'],
    'direction': 'long',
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

print('=' * 75)
print('  盘口做多因子 Layer 2 本地回测 (TP0.5/SL1/4h/US hours)')
print('=' * 75)
print(f'\n{"Signal":25s} {"#":>5s} {"WR%":>6s} {"PF":>6s} {"PnL":>8s} {"MDD":>8s}')
print('-' * 65)

results = []
for sig_name, params, label in signals_to_test:
    cfg = base_cfg.copy()
    cfg['signal'] = sig_name
    cfg['threshold'] = params.get('threshold', 0.5)

    try:
        trades, eq = run_backtest_shared(df, cfg)
    except Exception as e:
        print(f'  {label:25s} ERROR: {e}')
        continue

    if not trades:
        print(f'  {label:25s} {"0":>5s}')
        continue

    wins = [t for t in trades if t['pnl'] > 0]
    losses = [t for t in trades if t['pnl'] <= 0]
    wr = len(wins) / len(trades) * 100
    pf = abs(sum(t['pnl'] for t in wins)) / abs(sum(t['pnl'] for t in losses)) if losses and sum(t['pnl'] for t in losses) != 0 else 999
    pnl = sum(t['pnl'] for t in trades)

    eq_vals = eq['equity'].values
    peak = np.maximum.accumulate(eq_vals)
    dd = (eq_vals - peak) / peak
    mdd = dd.min() * 100

    status = '✓' if pf > 1.0 else '✗'
    print(f'  {label:25s} {len(trades):>5d} {wr:>5.0f}% {pf:>5.2f} {pnl:>+7.2f} {mdd:>+7.2f}% {status}')
    results.append((label, len(trades), wr, pf, pnl, mdd))

# Rank by PF
print(f'\n--- 排名 (by PF) ---')
results.sort(key=lambda x: x[3], reverse=True)
print(f'{"Rank":>4s} {"Signal":25s} {"#":>5s} {"WR%":>6s} {"PF":>6s} {"PnL":>8s}')
print('-' * 58)
for i, (label, n, wr, pf, pnl, mdd) in enumerate(results, 1):
    status = '✓' if pf > 1.0 else '✗'
    print(f'  {i:>2d}. {label:25s} {n:>5d} {wr:>5.0f}% {pf:>5.2f} {pnl:>+7.2f} {status}')
