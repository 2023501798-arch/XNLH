import pandas as pd
import numpy as np
from typing import Optional


def build_dual_mode_opening_signal(
    sym: str,
    ohlcv_raw: pd.DataFrame,
    hold_hours: int = 3,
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
    # P0-13: 双格式时间戳会产生重复行, 必须按 ts 列去重 (reset_index 后 index 永不重复)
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

