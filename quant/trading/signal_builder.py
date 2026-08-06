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


def build_volume_signal(sym: str, ohlcv_raw, oi_raw=None,
                        lookback: int = 24, threshold: int = 20):
    """
    Volume-Weighted Price Reversal Factor (vwpr_6h)

    假设: 放量极端价格变动倾向于反转 (exhaustion reversal)
      - VWR 极负 → 放量下跌 → 恐慌抛售耗尽 → LONG (反转向上)
      - VWR 极正 → 放量上涨 → FOMO 追高耗尽 → SHORT (反转向下)

    与 oiv_chg_6h (动量因子) 方向相反, 天然独立, 互为补充。

    VWR = sum(vol_i * ret_i, i=1..6) / sum(vol_i, i=1..6)
    即过去 6 根 6H bar (1.5 天) 的成交量加权平均收益率。

    物理同源设计: 与 build_signal 使用完全相同的数据加载/去重/resample 逻辑。
    """
    df = ohlcv_raw[ohlcv_raw['symbol'] == sym].copy()

    if df.empty:
        return None

    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.set_index('ts').sort_index()

    # 与 build_signal 完全相同的去重逻辑
    if df.index.has_duplicates:
        df = df.sort_values('close')
        df = df[~df.index.duplicated(keep='last')]

    # Resample to 6H — 增加 volume 聚合
    agg_dict = {
        'open': 'first', 'high': 'max',
        'low': 'min', 'close': 'last'
    }
    if 'volume' in df.columns:
        agg_dict['volume'] = 'sum'

    d6 = df.resample('6h').agg(agg_dict).dropna()

    if 'volume' not in d6.columns or d6['volume'].isna().all():
        return None

    # 如果有 OI 数据, join 上 (保持与 build_signal 的数据对齐)
    if oi_raw is not None:
        io = oi_raw[oi_raw['symbol'] == sym].copy()
        if not io.empty:
            io['ts'] = pd.to_datetime(io['ts'], format='mixed', utc=True)
            io = io.set_index('ts').sort_index()
            if io.index.has_duplicates:
                oi_col_dedup = 'oi_value' if 'oi_value' in io.columns else 'oi'
                io = io.sort_values(oi_col_dedup)
                io = io[~io.index.duplicated(keep='last')]
            oi_col = 'oi_value' if 'oi_value' in io.columns else 'oi'
            o6 = io[oi_col].resample('6h').last().dropna()
            o6 = o6[o6 > 0]
            d6 = d6.join(o6.rename('oiv'), how='inner').dropna(subset=['oiv'])

    if len(d6) < lookback + 6:
        return None

    # === 核心因子计算 ===
    # 单根 6H bar 的收益率
    ret = d6['close'].pct_change()
    vol = d6['volume']

    # Volume-Weighted Return (VWR): 过去6根bar的成交量加权平均收益率
    # 正值 → 放量上涨 (买压主导)  → 超买 → SHORT
    # 负值 → 放量下跌 (卖压主导)  → 超卖 → LONG
    d6['vwr'] = (vol * ret).rolling(6).sum() / (vol.rolling(6).sum() + 1e-10)

    # 滚动分位数计算 (与 build_signal 完全一致的框架)
    ph = d6['vwr'].rolling(lookback).quantile((100 - threshold) / 100)
    pl = d6['vwr'].rolling(lookback).quantile(threshold / 100)

    sig = pd.Series(0, index=d6.index)
    degenerate = (ph == pl) | ph.isna() | pl.isna()

    # 反转信号 (与 OI 动量因子方向相反)
    sig[d6['vwr'] <= pl] = 1    # 放量超卖 → LONG
    sig[d6['vwr'] >= ph] = -1   # 放量超买 → SHORT
    sig[degenerate] = 0

    d6['signal'] = sig
    d6['ph'] = ph
    d6['pl'] = pl
    d6['factor_val'] = d6['vwr']
    return d6
