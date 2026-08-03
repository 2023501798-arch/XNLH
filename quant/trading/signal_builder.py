import pandas as pd
import numpy as np

def build_signal(sym: str, ohlcv_raw, oi_raw, lookback: int = 24, threshold: int = 20):
    """
    全系统唯一的标准 6H OIV 信号生成函数 (实盘与回测 100% 物理同源共享)
    """
    df = ohlcv_raw[ohlcv_raw['symbol'] == sym].copy()
    io = oi_raw[oi_raw['symbol'] == sym].copy()

    if df.empty or io.empty:
        return None

    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.set_index('ts').sort_index()
    io['ts'] = pd.to_datetime(io['ts'], format='mixed', utc=True)
    io = io.set_index('ts').sort_index()

    # P0-13: 数据库存在双格式时间戳 (空格分隔 vs T分隔)，
    # pd.to_datetime 解析后变为重复索引，导致 resample 不确定。
    # 修复: 按关键列排序后去重，保留较大值 (确定性，不依赖 SQLite 返回顺序)
    if df.index.has_duplicates:
        df = df.sort_values('close')
        df = df[~df.index.duplicated(keep='last')]
    if io.index.has_duplicates:
        oi_col_dedup = 'oi_value' if 'oi_value' in io.columns else 'oi'
        io = io.sort_values(oi_col_dedup)
        io = io[~io.index.duplicated(keep='last')]

    d6 = df.resample('6h').agg({
        'open': 'first', 'high': 'max',
        'low': 'min', 'close': 'last'
    }).dropna()

    oi_col = 'oi_value' if 'oi_value' in io.columns else 'oi'
    o6 = io[oi_col].resample('6h').last().dropna()

    # P0-16: Filter out zero/negative OI values that would cause inf pct_change
    o6 = o6[o6 > 0]

    # 1. 价格与持仓量精确求交集 (how='inner')
    d6 = d6.join(o6.rename('oiv'), how='inner').dropna(subset=['oiv'])
    d6['chg'] = d6['oiv'].pct_change()

    if len(d6) < lookback:
        return None

    # 2. 滚动分位数计算
    ph = d6['chg'].rolling(lookback).quantile((100 - threshold) / 100)
    pl = d6['chg'].rolling(lookback).quantile(threshold / 100)

    sig = pd.Series(0, index=d6.index)
    # P0-12: 数据停滞时 ph==pl==0, chg=0 同时满足两个条件导致虚假做空信号
    # 退化检测: ph == pl 表示分位数无区分度（数据停滞或全零），信号应为 FLAT
    degenerate = (ph == pl) | ph.isna() | pl.isna()
    sig[d6['chg'] <= pl] = -1
    sig[d6['chg'] >= ph] = 1
    sig[degenerate] = 0  # 退化区间强制 FLAT

    d6['signal'] = sig
    d6['ph'] = ph
    d6['pl'] = pl
    return d6
