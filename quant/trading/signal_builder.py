from datetime import date, timedelta
from typing import Optional
import numpy as np
import pandas as pd


def is_us_daylight_saving(d: date) -> bool:
    """判断指定 UTC 日期是否处于美股夏令时 (3月第二个周日 ~ 11月第一个周日)"""
    year = d.year
    march_first = date(year, 3, 1)
    days_to_first_sun = (7 - (march_first.weekday() + 1) % 7) % 7
    second_sunday_march = march_first + timedelta(days=days_to_first_sun + 7)

    nov_first = date(year, 11, 1)
    days_to_nov_sun = (7 - (nov_first.weekday() + 1) % 7) % 7
    first_sunday_nov = nov_first + timedelta(days=days_to_nov_sun)

    return second_sunday_march <= d < first_sunday_nov


# 韩股标的种子清单: 历史人工确认的保底集合 (2026-08-14 批量上市韩股曾漏网)
# 2026-08-24 执行线: 判定升级为三级 — 种子清单 → 美盘例外 → 成交量时段指纹
# (config/session_detect.py), 新上市韩股不再依赖手工补录。
KR_STOCK_CODES = {'SAMSUNG', 'SKHYNIX', 'SKHY', 'KORU', 'DRAM',
                  'HANMI', 'LGELECTRONICS', 'NAVER', 'KODEX200', 'HYUNDAI',
                  'SAMSUNGEM', 'SMSN', 'SKHX', 'KR200'}
# 冻结决策覆盖 (优先级高于指纹): EWY/EWJ 原生韩盘但流动性在美盘,
# v2.0 实测美盘信号表现更优 (90D Exp +0.56% vs +0.05%) — 维持美股时段。
US_SESSION_OVERRIDE = {'EWY', 'EWJ'}

# 日股标的种子清单 (T-FIX-13, 2026-09-29 收口; 与 Rust `JP_STOCK_CODES` 同源)。
# 收录动因: HL xyz DEX 上的日股以公司名上架 (非东证代码), KIOXIA 进生产池前
# 该表缺失, `classify_session` 落 Default=Us, 引擎 is_eod 完全反置 (T-42)。
# 本表另解 T-FIX-13: 日股此前只靠成交量指纹落 KR 同时窗, KIOXIA 实测 KR 窗
# 占比 61.15% (14 日回看 55.77%), 距 60% 门槛极近 — 指纹一旦 None 信号窗即
# 静默翻美股, 与 is_eod/东证假日割裂。显式收录用结构性保证替代"恰好落对"。
# TSE 与 KRX 交易窗同为 UTC 0..6, 收益口径与修复前一致。
JP_STOCK_CODES = {'KIOXIA', 'SOFTBANK', 'IBIDEN'}


# 纯 Crypto 标的集合 (24/7 全天候交易，无 EOD 强制平仓)
CRYPTO_SYMBOLS = {
    'BTC', 'ETH', 'SOL', 'BNB', 'DOGE', 'XRP', '1000PEPE', 'NEAR', 'LINK',
    'ZEC', 'PUMP', 'HYPE', 'RED', 'EDEN', 'CYS', 'CLO', 'BTW', 'BSP', 'FWDI',
    'VVV', 'CRCL', 'BMNR', 'BNC', 'AVAX', 'SUI', 'APT', 'FET', 'TAO', 'RENDER',
    'BITO', '1000SHIB', '1000BONK', 'WIF', 'PEPE', 'FLOKI', 'SATS', 'PURR'
}


def classify_session(sym: str) -> str:
    """分类标的交易时段属性 (解耦非韩即美二元假设):
    - 'KR': 韩国股票 (KST 09:00-15:30 = UTC 00:00-06:00, 06:00 UTC EOD)
      —— 亦覆盖日股 (TSE 同为 UTC 00:00-06:00, T-FIX-13 显式映射, 见 JP_STOCK_CODES)
    - 'CRYPTO': 24/7 全天候加密货币 (全天候交易，豁免 EOD 强制清仓)
    - 'US': 美股股票代币 (UTC 13:00-20:00, 20:00 UTC EOD)
    """
    base = sym.replace('XYZ-', '').replace('USDT', '')
    if base in KR_STOCK_CODES:
        return 'KR'
    if base in US_SESSION_OVERRIDE:
        return 'US'
    if base in CRYPTO_SYMBOLS:
        return 'CRYPTO'
    # T-FIX-13: 日股显式映射到 KR 同时窗 (TSE/KRX 同为 UTC 0..6), 不依赖指纹。
    if base in JP_STOCK_CODES:
        return 'KR'
    try:
        from config.session_detect import detect_by_volume
        v_res = detect_by_volume(base)
        if v_res == 'KR':
            return 'KR'
        elif v_res == 'US':
            return 'US'
    except Exception:
        pass
    return 'US'


def _is_korean_symbol(sym: str) -> bool:
    """判断是否为韩股标的 (向后兼容委托 classify_session)"""
    return classify_session(sym) == 'KR'


def is_crypto_symbol(sym: str) -> bool:
    """判断是否为 24/7 全天候加密资产"""
    return classify_session(sym) == 'CRYPTO'


def build_breakout_opening_signal(
    sym: str,
    ohlcv_raw: pd.DataFrame,
    hold_hours: int = 3,
    wick_threshold: float = 0.38,
    body_threshold: float = 0.55,
    enable_sweep: bool = False,
    *, session: Optional[str] = None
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
    # An explicitly reviewed offline contract may bind to the existing fixed UTC session.
    # No default classification or window/threshold is changed.
    if session is not None and session not in ('US', 'KR'):
        raise ValueError('explicit signal session must be US or KR')
    is_kr = _is_korean_symbol(sym) if session is None else session == 'KR'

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

