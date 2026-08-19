import pandas as pd
import numpy as np
from typing import Optional, Set


def build_dual_mode_opening_signal(
    sym: str,
    ohlcv_raw: pd.DataFrame,
    hold_hours: int = 1,
    wick_threshold: float = 0.38,
    body_threshold: float = 0.55
) -> Optional[pd.DataFrame]:
    """
    全系统标准开盘双模态信号生成函数 (实盘与回测 100% 物理同源共享)
    ===============================================================
    模态 A: 流动性掠夺 / 插针洗盘 (Pinbar lower/upper wick > 38%, 站回 EMA21)
    模态 B: 放量真突破 (实体 > 55%, 站上首根开盘区间 Range High/Low, 顺 EMA9 方向)

    同 bar 双模态优先级 (M-4 成文): A、B 同 bar 同向成立时均入场, 但止损价取
    模态 A (扫荡) 口径 — 信号 bar 与前 bar 的极值 ±0.3%, 比模态 B 的开盘价
    ±0.3% 更宽且锚定结构点。这是保守方向的既定行为, 非未定义分支。

    风控与出场:
      - 动态止损 (sl_price): 极值点外侧 0.3%
      - 持仓周期: hold_hours (默认 1~3 小时)
      - 日内硬清仓: 20:00 UTC (北京时间 04:00) 强制归零 (EOD Hard Exit)
    """
    df = ohlcv_raw[ohlcv_raw['symbol'] == sym].copy()
    if df.empty:
        return None

    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.sort_values('ts').reset_index(drop=True)
    if df['ts'].duplicated().any():
        df = df[~df['ts'].duplicated(keep='last')].reset_index(drop=True)

    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date
    
    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    df['range_len'] = df['high'] - df['low'] + 1e-6
    df['body_len'] = abs(df['close'] - df['open'])
    df['body_ratio'] = df['body_len'] / df['range_len']
    df['lower_wick_ratio'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['range_len']
    df['upper_wick_ratio'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['range_len']
    
    sig = pd.Series(0, index=df.index)
    sl_prices = pd.Series(np.nan, index=df.index)
    
    unique_dates = sorted(df['date_utc'].unique())
    US_SESSION_HOURS = set(range(13, 21))
    
    for cur_date in unique_dates:
        if cur_date.weekday() >= 5:
            continue
        day_indices = df[df['date_utc'] == cur_date].index
        us_indices = [i for i in day_indices if df.loc[i, 'hour_utc'] in US_SESSION_HOURS]
        if len(us_indices) < 2:
            continue
            
        open_idx = us_indices[0]
        range_high = df.loc[open_idx, 'high']
        range_low = df.loc[open_idx, 'low']
        
        has_entered_today = False
        
        for idx in us_indices[1:]:
            hr = df.loc[idx, 'hour_utc']
            
            # EOD Hard Exit: close all at 20:00 UTC
            if hr >= 20:
                sig.loc[idx] = 0
                continue
                
            if not has_entered_today and hr in [14, 15, 16]:
                cur_bar = df.loc[idx]
                prev_bar = df.loc[idx - 1]
                
                # Mode A: Liquidity Sweep
                is_bull_sweep = (cur_bar['lower_wick_ratio'] > wick_threshold or prev_bar['lower_wick_ratio'] > wick_threshold) and (cur_bar['close'] > cur_bar['ema_21']) and (cur_bar['close'] > cur_bar['open'])
                is_bear_sweep = (cur_bar['upper_wick_ratio'] > wick_threshold or prev_bar['upper_wick_ratio'] > wick_threshold) and (cur_bar['close'] < cur_bar['ema_21']) and (cur_bar['close'] < cur_bar['open'])
                
                # Mode B: Clean Breakout
                is_bull_break = (cur_bar['close'] > range_high) and (cur_bar['body_ratio'] > body_threshold) and (cur_bar['close'] > cur_bar['ema_9']) and (cur_bar['close'] > cur_bar['open'])
                is_bear_break = (cur_bar['close'] < range_low) and (cur_bar['body_ratio'] > body_threshold) and (cur_bar['close'] < cur_bar['ema_9']) and (cur_bar['close'] < cur_bar['open'])
                
                if is_bull_sweep or is_bull_break:
                    dir_val = 1
                    sl_val = min(cur_bar['low'], prev_bar['low']) * 0.997 if is_bull_sweep else cur_bar['open'] * 0.997
                    has_entered_today = True
                elif is_bear_sweep or is_bear_break:
                    dir_val = -1
                    sl_val = max(cur_bar['high'], prev_bar['high']) * 1.003 if is_bear_sweep else cur_bar['open'] * 1.003
                    has_entered_today = True
                else:
                    continue

                # Set signal for hold_hours
                for h in range(hold_hours):
                    target_idx = idx + h
                    if target_idx < len(df) and df.loc[target_idx, 'date_utc'] == cur_date and df.loc[target_idx, 'hour_utc'] < 20:
                        sig.loc[target_idx] = dir_val
                        sl_prices.loc[target_idx] = sl_val
                        
    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df


def build_5d_swing_signal(
    sym: str,
    ohlcv_1h: pd.DataFrame,
    daily_selection_dates: Set,
    hold_days: int = 5,
    trailing_sl: float = 0.035
) -> Optional[pd.DataFrame]:
    """
    全系统标准 5D 日线中周期波段信号生成函数 (实盘与回测 100% 物理同源共享)
    ======================================================================
    v3.0 标准化输出规范 — 与 build_dual_mode_opening_signal 统一接口:
      输入:  ohlcv_1h DataFrame (必须含 'symbol' 和 'ts' 列)
      输出:  DataFrame, 含 'signal' (-1/0/1) 和 'sl_price' 列

    信号逻辑:
      1. 入场: 在 daily_selection_dates (零前视盘前选股锁定的日期) 的
         开盘首根 1H Bar (13:30 UTC) 触发做多信号 (signal=1)
      2. 移动止损: 自买入后的盘中最高价回撤 trailing_sl (默认 3.5%) 时
         触发止损离场 (signal 归 0, sl_price 清 NaN)
      3. 时间退出: 无论盈亏，持满 hold_days (默认 5 个交易日) 在收盘前
         平仓离场 (signal 归 0)

    v3.0 修复:
      - days_held 只在交易日递增 (跳过周末/非交易日)
      - 退出时清除 sl_price (与 dual_mode 一致)
      - 最后一根 bar 时间退出时 signal 归 0 (显式标记离场)
      - 跳过周末 (cur_date.weekday() >= 5)
    """
    df = ohlcv_1h[ohlcv_1h['symbol'] == sym].copy()
    if df.empty:
        return None

    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.sort_values('ts').reset_index(drop=True)
    if df['ts'].duplicated().any():
        df = df[~df['ts'].duplicated(keep='last')].reset_index(drop=True)

    df['date_utc'] = df['ts'].dt.date
    df['hour_utc'] = df['ts'].dt.hour

    sig = pd.Series(0, index=df.index)
    sl_prices = pd.Series(np.nan, index=df.index)

    is_holding = False
    current_entry_p = 0.0
    highest_p = 0.0
    days_held = 0  # 只在交易日递增

    unique_dates = sorted(df['date_utc'].unique())
    US_SESSION_HOURS = set(range(13, 21))

    for cur_date in unique_dates:
        # 跳过周末
        if cur_date.weekday() >= 5:
            continue

        day_indices = df[df['date_utc'] == cur_date].index
        us_indices = [idx for idx in day_indices if df.loc[idx, 'hour_utc'] in US_SESSION_HOURS]
        if not us_indices:
            continue

        first_bar_idx = us_indices[0]

        # 1. 检查今日是否为新入场日
        if not is_holding and cur_date in daily_selection_dates:
            is_holding = True
            current_entry_p = df.loc[first_bar_idx, 'open']
            highest_p = df.loc[first_bar_idx, 'open']
            days_held = 0

        # 2. 若持仓中，仅在美股时段逐 1H 推进并标记信号与移动止损
        if is_holding:
            days_held += 1  # 交易日计数
            exited_today = False
            for idx in us_indices:
                b_high = df.loc[idx, 'high']
                b_low = df.loc[idx, 'low']

                if b_high > highest_p:
                    highest_p = b_high

                # 盘中跌破移动止损
                if (b_low / highest_p - 1.0) <= -trailing_sl:
                    is_holding = False
                    sig.loc[idx] = 0  # 触发离场
                    sl_prices.loc[idx] = np.nan  # 清除止损价
                    exited_today = True
                    break
                else:
                    sig.loc[idx] = 1
                    sl_prices.loc[idx] = highest_p * (1.0 - trailing_sl)

            # 持满 hold_days 平仓
            if is_holding and days_held >= hold_days:
                is_holding = False
                # 最后一根美股时段 bar 显式标记离场
                if us_indices:
                    last_us_idx = us_indices[-1]
                    sig.loc[last_us_idx] = 0
                    sl_prices.loc[last_us_idx] = np.nan

    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df
