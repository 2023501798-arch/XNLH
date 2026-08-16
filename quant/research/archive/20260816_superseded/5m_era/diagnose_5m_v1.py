"""诊断 v1: 多空分布 / 小时分布 / 止损距离 / 再入场churn"""
import sys, os
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd
from backtest_5m_trend import run_symbol

params = dict(donchian_n=48, vol_mult=1.5, ema_trend=100, atr_mult=1.8)
engine_params = dict(
    fixed_sl=0.03, trailing_sl=0.0, take_profit=0.10, pos_size=1.0, leverage=2.0,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0003, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001, max_hold_hours=3, bar_hours=1 / 12,
    chandelier_period=24, chandelier_mult=3.0, bars_per_year=105120)

for sym in ['SNDK', 'MU', 'SOXL']:
    stats, trades, eq, out = run_symbol(sym, params, engine_params)
    df = pd.DataFrame(trades)
    df['dir'] = df['direction'].map({1: 'LONG', -1: 'SHORT'})
    df['entry_ts'] = out.index[df['entry_idx']]
    df['exit_ts'] = out.index[df['exit_idx']]
    df['exit_min'] = df['bars_held'] * 5

    print(f'=== {sym} n={len(df)} ===')
    g = df.groupby('dir').agg(
        n=('return', 'count'),
        wr=('return', lambda s: (s > 0).mean() * 100),
        avg_ret=('return', lambda s: s.mean() * 100),
        sum_ret=('return', lambda s: s.sum() * 100),
        avg_hold_min=('exit_min', 'mean'))
    print(g.round(2).to_string())

    df['hour'] = df['entry_ts'].dt.hour
    gh = df.groupby('hour').agg(n=('return', 'count'), sum_ret=('return', lambda s: s.sum() * 100))
    print('\nby entry hour:')
    print(gh.round(2).to_string())

    # churn: 同方向连续重进 (止损后马上再进)
    df['gap_min'] = (df['entry_ts'] - df['exit_ts'].shift(1)).dt.total_seconds() / 60
    churn = (df['gap_min'] <= 5).sum()
    print(f'\n止损/出场后5分钟内立即再入场: {churn}/{len(df)} ({churn/len(df)*100:.0f}%)')

    # 持仓分钟分布
    print('\nhold minutes quantiles:', df['exit_min'].quantile([.25, .5, .75, .9]).round(0).to_dict())
    # 每笔价格毛收益
    print('gross_return %:', df['gross_return'].mul(100).describe().round(3).to_dict())
