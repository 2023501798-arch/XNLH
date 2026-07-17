"""
XAU Regime Filter — 黄金避险降仓机制
=====================================
当黄金短期急涨+中期趋势向上时，降低BTC仓位。

触发条件：xau_7d > 2% AND xau_30d > 5%
逻辑：全球资金Flight to Quality，BTC被抛售

关键工程：
- 休市期状态保持（State Hold）
- 交易日对齐（非自然日）
- 周一开盘平滑处理
"""

import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import duckdb
import pandas as pd
import numpy as np
from datetime import datetime, timedelta


def load_daily(symbol):
    """加载日线数据。"""
    con = duckdb.connect('D:/XNLH/data/market_data_server.duckdb', read_only=True)
    df = con.execute(
        "SELECT ts, close FROM klines WHERE bar='1D' AND inst_id='" + symbol + "' ORDER BY ts"
    ).fetchdf()
    con.close()
    df['ts'] = pd.to_datetime(df['ts']).dt.normalize()
    df.set_index('ts', inplace=True)
    df = df[~df.index.duplicated(keep='last')]
    return df


def build_xau_filter():
    """
    构建 XAU Regime Filter。

    返回：DataFrame，包含 filter 信号和仓位调整系数。
    """
    # 加载数据
    xau = load_daily('XAU-USDT-SWAP')
    btc = load_daily('BTC-USDT-SWAP')

    # 合并
    combined = pd.DataFrame({
        'xau': xau['close'],
        'btc': btc['close'],
    }).dropna()

    # 计算黄金动量
    combined['xau_ret_7d'] = combined['xau'].pct_change(7)
    combined['xau_ret_30d'] = combined['xau'].pct_change(30)
    combined['xau_bias'] = combined['xau'] / combined['xau'].rolling(30).mean() - 1

    # 触发条件
    trigger = (combined['xau_ret_7d'] > 0.02) & (combined['xau_ret_30d'] > 0.05)

    # === 状态保持逻辑 ===
    # 传统市场周末休市，BTC 7x24 交易
    # 解决方案：用交易日对齐，休市期保持上一个交易日的状态

    # 标记交易日（XAU 有数据的日子 = 交易日）
    combined['is_trading_day'] = combined['xau'].notna()

    # 状态保持：休市期保持上一个交易日的 filter 状态
    filter_state = pd.Series(0.0, index=combined.index)
    current_state = 0.0

    for i in range(len(combined)):
        if combined['is_trading_day'].iloc[i]:
            # 交易日：更新状态
            if trigger.iloc[i]:
                current_state = 1.0  # 触发降仓
            else:
                current_state = 0.0  # 正常仓位
        # 非交易日：保持上一个状态（不更新）
        filter_state.iloc[i] = current_state

    # === 仓位调整系数 ===
    # filter_state = 1 时，仓位降为 50%
    # filter_state = 0 时，仓位保持 100%
    combined['filter_state'] = filter_state
    combined['position_mult'] = 1.0 - filter_state * 0.5  # 1.0 or 0.5

    # === 周一平滑处理 ===
    # 如果周一触发降仓，但周五没有触发，说明是周末事件
    # 此时应该在周一开盘时就降仓，而不是等到收盘
    combined['weekday'] = combined.index.weekday  # 0=Monday
    combined['is_monday'] = combined['weekday'] == 0

    # 如果周一触发降仓，标记为紧急降仓
    combined['emergency_reduce'] = (
        combined['is_monday'] &
        (combined['filter_state'] == 1.0) &
        (combined['filter_state'].shift(1) == 0.0)
    )

    return combined


def get_current_filter():
    """获取当前的 Filter 状态。"""
    combined = build_xau_filter()
    latest = combined.iloc[-1]

    return {
        'date': combined.index[-1].strftime('%Y-%m-%d'),
        'xau_7d': latest['xau_ret_7d'],
        'xau_30d': latest['xau_ret_30d'],
        'xau_bias': latest['xau_bias'],
        'filter_state': latest['filter_state'],
        'position_mult': latest['position_mult'],
        'emergency_reduce': latest['emergency_reduce'],
    }


def main():
    print("=" * 60)
    print("XAU REGIME FILTER")
    print("=" * 60)

    combined = build_xau_filter()

    # 统计
    total_days = len(combined)
    trigger_days = (combined['filter_state'] == 1.0).sum()
    emergency_days = combined['emergency_reduce'].sum()

    print(f"\nTotal days: {total_days}")
    print(f"Trigger days: {trigger_days} ({trigger_days/total_days*100:.1f}%)")
    print(f"Emergency reduce (Monday): {emergency_days}")

    # 最近30天状态
    print(f"\n=== Recent 30 Days ===")
    recent = combined.tail(30)
    print(f"{'Date':<12} {'XAU_7d':>8} {'XAU_30d':>8} {'Filter':>8} {'Pos':>6}")
    print("-" * 45)
    for idx, row in recent.iterrows():
        if row['is_trading_day']:
            print(f"{idx.strftime('%Y-%m-%d'):<12} {row['xau_ret_7d']:>+7.2%} {row['xau_ret_30d']:>+7.2%} {row['filter_state']:>8.0f} {row['position_mult']:>5.0%}")

    # 当前状态
    current = get_current_filter()
    print(f"\n=== Current State ===")
    print(f"Date: {current['date']}")
    print(f"XAU 7d: {current['xau_7d']:+.2%}")
    print(f"XAU 30d: {current['xau_30d']:+.2%}")
    print(f"Filter: {current['filter_state']}")
    print(f"Position: {current['position_mult']:.0%}")
    if current['emergency_reduce']:
        print("WARNING: Emergency reduce (Monday gap)")

    # 历史触发分析
    print(f"\n=== Trigger History ===")
    triggers = combined[combined['filter_state'] == 1.0]
    if len(triggers) > 0:
        # 每次触发的持续时间
        trigger_starts = triggers.index[triggers.index.to_series().diff() > pd.Timedelta(days=1)]
        print(f"Trigger episodes: {len(trigger_starts)}")
        print(f"Average duration: {len(triggers)/max(len(trigger_starts),1):.1f} days")

    return combined


if __name__ == '__main__':
    main()
