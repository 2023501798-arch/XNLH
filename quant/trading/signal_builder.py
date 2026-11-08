from datetime import date, timedelta
from typing import Optional
import numpy as np
import pandas as pd


from quant.core.sessions import (  # noqa: F401  moved 2026-11-08, kept here until the breakout code is archived
    is_us_daylight_saving,
    KR_STOCK_CODES,
    US_SESSION_OVERRIDE,
    JP_STOCK_CODES,
    CRYPTO_SYMBOLS,
    classify_session,
    _is_korean_symbol,
    is_crypto_symbol,
)


def build_breakout_opening_signal(
    sym: str,
    ohlcv_raw: pd.DataFrame,
    hold_hours: int = 3,
    wick_threshold: float = 0.38,
    body_threshold: float = 0.55,
    enable_sweep: bool = False
) -> Optional[pd.DataFrame]:
    """
    全系统标准开盘突破信号生成函数 (纯 Mode B 真突破, 实盘与回测 100% 物理同源共享)
    ===============================================================
    模态 A: 流动性掠夺 / 插针洗盘 (已下线停用: enable_sweep=False, 实证拉大回撤且低胜率)
    模态 B: 放量真突破 (实体 > 55%, 站上首根开盘区间 Range High/Low, 顺 EMA9 方向)

    当前现役逻辑: 仅启用 Mode B 放量真突破，不再做插针反转交易。
    历史同 bar 双模态优先级保留向下兼容 (若显式 enable_sweep=True 则生效)。

    风控与出场:
      - 动态止损 (sl_price): 极值点外侧 0.3%
      - 持仓周期: hold_hours (默认 1~3 小时)
      - 日内硬清仓: EOD Hard Exit (美股夏令时 20:00 UTC / 冬令时 21:00 UTC, 韩股 06:00 UTC)

    交易时段:
      美股: 夏令时 UTC 13:00-20:00 (入场 14/15/16); 冬令时 UTC 14:00-21:00 (入场 15/16/17)
      韩股: UTC 00:00-06:00 (入场 01/02/03)
    """
    is_kr = _is_korean_symbol(sym)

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
    
    for cur_date in unique_dates:
        if cur_date.weekday() >= 5:
            continue

        # T-FIX-20261030: 动态冬夏令时会话/入场/EOD窗口对齐
        if is_kr:
            session_hours = set(range(0, 7))
            entry_hours = [1, 2, 3]
            eod_hour = 6
        elif is_us_daylight_saving(cur_date):
            # 美股夏令时 (EDT): 13:30 开盘, 13 点定区间, 14-16 点入场, 20 点 EOD
            session_hours = set(range(13, 21))
            entry_hours = [14, 15, 16]
            eod_hour = 20
        else:
            # 美股冬令时 (EST): 14:30 开盘, 14 点定区间, 15-17 点入场, 21 点 EOD
            session_hours = set(range(14, 22))
            entry_hours = [15, 16, 17]
            eod_hour = 21

        day_indices = df[df['date_utc'] == cur_date].index
        session_indices = [i for i in day_indices if df.loc[i, 'hour_utc'] in session_hours]
        if len(session_indices) < 2:
            continue
            
        open_idx = session_indices[0]
        range_high = df.loc[open_idx, 'high']
        range_low = df.loc[open_idx, 'low']
        
        has_entered_today = False
        
        for idx in session_indices[1:]:
            hr = df.loc[idx, 'hour_utc']
            
            # EOD Hard Exit
            if hr >= eod_hour:
                sig.loc[idx] = 0
                continue
                
            if not has_entered_today and hr in entry_hours:
                cur_bar = df.loc[idx]
                prev_bar = df.loc[idx - 1]
                
                # Mode A: Liquidity Sweep (插针洗盘 - 默认停用)
                if enable_sweep:
                    is_bull_sweep = (cur_bar['lower_wick_ratio'] > wick_threshold or prev_bar['lower_wick_ratio'] > wick_threshold) and (cur_bar['close'] > cur_bar['ema_21']) and (cur_bar['close'] > cur_bar['open'])
                    is_bear_sweep = (cur_bar['upper_wick_ratio'] > wick_threshold or prev_bar['upper_wick_ratio'] > wick_threshold) and (cur_bar['close'] < cur_bar['ema_21']) and (cur_bar['close'] < cur_bar['open'])
                else:
                    is_bull_sweep = False
                    is_bear_sweep = False

                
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
                    if target_idx < len(df) and df.loc[target_idx, 'date_utc'] == cur_date and df.loc[target_idx, 'hour_utc'] < eod_hour:
                        sig.loc[target_idx] = dir_val
                        sl_prices.loc[target_idx] = sl_val
                    
    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df

