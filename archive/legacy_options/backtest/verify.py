"""
验证脚本: 新回测引擎功能验证
=============================
用模拟 BTC 价格数据验证引擎逻辑 (避免依赖币安 API)。
"""
import sys
import os

# P1 修复 (2026-08-22): 本文件位于 options/backtest/ 下, 需要向上三级才是仓库根
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import numpy as np
import pandas as pd
from datetime import date, timedelta

from options.backtest import OptionsBacktestEngine
from options.backtest.iv_surface import IVSurface, IVMode
from options.backtest.strategies import (
    signal_long_call, signal_long_put,
    signal_short_call, signal_short_put,
    signal_short_strangle, signal_bull_call_spread,
    signal_iron_condor,
    signal_bear_put_spread, signal_long_straddle,
    signal_jade_lizard, signal_iron_butterfly,
)


def generate_btc_data(days: int = 500, start_price: float = 60000,
                      daily_vol: float = 0.025) -> pd.DataFrame:
    """生成模拟 BTC 日线数据 (几何布朗运动)"""
    np.random.seed(42)
    returns = np.random.normal(0.0003, daily_vol, days)  # 微正偏移
    prices = [start_price]
    for r in returns:
        prices.append(prices[-1] * (1 + r))

    start_date = date(2025, 1, 1)
    dates = [start_date + timedelta(days=i) for i in range(days + 1)]

    df = pd.DataFrame({
        'date': dates,
        'open': prices,
        'high': [p * (1 + abs(np.random.normal(0, 0.01))) for p in prices],
        'low': [p * (1 - abs(np.random.normal(0, 0.01))) for p in prices],
        'close': prices,
        'volume': np.random.uniform(1e9, 5e9, days + 1),
    })
    df['daily_return'] = df['close'].pct_change()
    df['daily_vol'] = df['daily_return'].rolling(20).std()
    return df


def main():
    print("=" * 70)
    print("  期权回测引擎验证 — 模拟 BTC 500 天")
    print("=" * 70)

    # 1. 生成数据
    df = generate_btc_data(500)
    print(f"\n数据: {len(df)} 天 ({df.iloc[0]['date']} → {df.iloc[-1]['date']})")
    print(f"价格: ${df['close'].min():,.0f} ~ ${df['close'].max():,.0f}")
    print(f"平均日波动率: {df['daily_vol'].mean():.4f} "
          f"(年化 {df['daily_vol'].mean() * np.sqrt(365):.1%})")

    # 2. 初始化引擎
    engine = OptionsBacktestEngine(
        initial_capital=10000,
        risk_free_rate=0.045,
        fee_rate=0.0003,
        iv_surface=IVSurface(mode=IVMode.HV_PREMIUM, hv_premium=1.15),
        max_position_pct=1.0,
        max_positions=500,
    )

    # 3. 跑各策略
    strategies = [
        ('Long Call (ATM, 7D)', signal_long_call,
         {'dte': 7, 'otm_pct': 0.0, 'capital_per_trade': 1000}),
        ('Long Put (ATM, 7D)', signal_long_put,
         {'dte': 7, 'otm_pct': 0.0, 'capital_per_trade': 1000}),
        ('Short Call (5% OTM, 7D)', signal_short_call,
         {'dte': 7, 'otm_pct': 0.05, 'capital_per_trade': 1000}),
        ('Short Put (5% OTM, 7D)', signal_short_put,
         {'dte': 7, 'otm_pct': 0.05, 'capital_per_trade': 1000}),
        ('Short Strangle (5%/5%, 7D)', signal_short_strangle,
         {'dte': 7, 'otm_call': 0.05, 'otm_put': 0.05, 'capital_per_trade': 1000}),
        ('Bull Call Spread (14D)', signal_bull_call_spread,
         {'dte': 14, 'long_otm': 0.0, 'short_otm': 0.05, 'capital_per_trade': 1000}),
        ('Bear Put Spread (14D)', signal_bear_put_spread,
         {'dte': 14, 'long_otm': 0.0, 'short_otm': 0.05, 'capital_per_trade': 1000}),
        ('Long Straddle (ATM, 7D)', signal_long_straddle,
         {'dte': 7, 'capital_per_trade': 1000}),
        ('Jade Lizard (5%/5%/3%, 14D)', signal_jade_lizard,
         {'dte': 14, 'otm_put': 0.05, 'otm_call': 0.05, 'call_spread_width': 0.03, 'capital_per_trade': 1000}),
        ('Iron Butterfly (5%, 14D)', signal_iron_butterfly,
         {'dte': 14, 'wing_width': 0.05, 'capital_per_trade': 1000}),
        ('Iron Condor (5%/5%/3%, 14D)', signal_iron_condor,
         {'dte': 14, 'otm_call': 0.05, 'otm_put': 0.05, 'wing_width': 0.03,
          'capital_per_trade': 1000}),
    ]

    print(f"\n{'策略':<35} {'交易':>5} {'胜率':>7} {'总PnL':>12} "
          f"{'Sharpe':>7} {'MaxDD':>10}")
    print(f"{'-' * 35} {'-' * 5} {'-' * 7} {'-' * 12} {'-' * 7} {'-' * 10}")

    for name, func, kwargs in strategies:
        result = engine.run(df, func, signal_kwargs=kwargs)
        s = result.stats
        print(f"{name:<35} {s['total_trades']:>5} {s['win_rate']:>6.1f}% "
              f"${s['total_pnl']:>10,.0f} {s['sharpe']:>7.2f} "
              f"${s['max_drawdown']:>8,.0f}")

    # 4. Long Call 详细报告
    result = engine.run(df, signal_long_call,
                        signal_kwargs={'dte': 7, 'capital_per_trade': 1000})
    result.print_report('Long Call (ATM, 7D) — 详细')

    # 5. Short Strangle 详细报告
    result = engine.run(df, signal_short_strangle,
                        signal_kwargs={'dte': 7, 'otm_call': 0.05, 'otm_put': 0.05,
                                       'capital_per_trade': 1000})
    result.print_report('Short Strangle (5%/5%, 7D) — 详细')

    print("\n验证完成 [OK]")


if __name__ == '__main__':
    main()
