"""
Orderbook Feature Library v2
============================
50+ features across 5 categories.
Works with ob_snapshots table (server collector schema).

Categories:
  1. Static — snapshot-level metrics
  2. Delta  — change speed / momentum
  3. Events — regime shifts in orderbook
  4. Cross  — cross-asset signals
  5. Time   — persistence / streak patterns
"""
import pandas as pd
import numpy as np


# ============================================================
# 1. STATIC FEATURES — single-snapshot metrics
# ============================================================

def imbalance(df):
    """买卖盘不平衡度. 正=买压, 负=卖压."""
    return df['imbalance']

def spread_abs(df):
    """绝对价差."""
    return df['spread']

def spread_bps(df):
    """价差 (bps). spread / mid * 10000."""
    mid = (df['bid'] + df['ask']) / 2
    return df['spread'] / (mid + 1e-10) * 10000

def depth_bid(df):
    """买盘总量 (20档)."""
    return df['bid_wall_20']

def depth_ask(df):
    """卖盘总量 (20档)."""
    return df['ask_wall_20']

def depth_total(df):
    """盘口总深度."""
    return df['bid_wall_20'] + df['ask_wall_20']

def depth_ratio(df):
    """买盘/卖盘深度比. >1=买盘厚, <1=卖盘厚."""
    return df['bid_wall_20'] / (df['ask_wall_20'] + 1e-10)

def buy_ratio(df):
    """最近成交买盘占比."""
    return df['buy_ratio']

def buy_vol(df):
    """最近成交买盘量."""
    return df['buy_vol_50']

def sell_vol(df):
    """最近成交卖盘量."""
    return df['sell_vol_50']

def trade_imbalance(df):
    """成交不平衡. 正=主动买多, 负=主动卖多."""
    total = df['buy_vol_50'] + df['sell_vol_50']
    return (df['buy_vol_50'] - df['sell_vol_50']) / (total + 1e-10)

def funding_rate(df):
    """资金费率."""
    return df['funding_rate']

def open_interest(df):
    """持仓量."""
    return df['open_interest']

def price_vs_mid(df):
    """last_price vs bid/ask midpoint 偏离."""
    mid = (df['bid'] + df['ask']) / 2
    return (df['last_price'] - mid) / (mid + 1e-10) * 10000  # bps

def candle_body_ratio(df):
    """1h K线实体比率. 正=阳线, 负=阴线."""
    body = df['close_1h'] - df['open_1h']
    range_ = df['high_1h'] - df['low_1h']
    return body / (range_ + 1e-10)

def candle_range_norm(df):
    """1h K线振幅 (归一化)."""
    return (df['high_1h'] - df['low_1h']) / (df['close_1h'] + 1e-10)

def vol_1h(df):
    """1h成交量."""
    return df['vol_1h']


# ============================================================
# 2. DELTA FEATURES — change speed / momentum
# ============================================================

def delta(series, periods=1):
    """差分."""
    return series.diff(periods)

def pct_change(series, periods=1):
    """百分比变化."""
    return series.pct_change(periods)

def ema(series, span):
    """指数移动平均."""
    return series.ewm(span=span, adjust=False).mean()

def zscore(series, window=20):
    """滚动Z-score."""
    m = series.rolling(window).mean()
    s = series.rolling(window).std()
    return (series - m) / (s + 1e-10)

def roc(series, periods=1):
    """变化率."""
    return series.diff(periods) / (series.shift(periods) + 1e-10)

def imbalance_chg_1(df):
    """Δimbalance (1期)."""
    return delta(df['imbalance'], 1)

def imbalance_chg_3(df):
    """Δimbalance (3期)."""
    return delta(df['imbalance'], 3)

def imbalance_ema_3(df):
    """EMA3(imbalance). 短期盘口趋势."""
    return ema(df['imbalance'], 3)

def imbalance_ema_5(df):
    """EMA5(imbalance). 中期盘口趋势."""
    return ema(df['imbalance'], 5)

def imbalance_zscore(df, window=20):
    """imbalance Z-score. 异常盘口偏离."""
    return zscore(df['imbalance'], window)

def spread_chg_1(df):
    """Δspread (1期)."""
    return delta(df['spread'], 1)

def spread_zscore(df, window=20):
    """spread Z-score. 异常价差."""
    return zscore(df['spread'], window)

def depth_chg_bid(df):
    """Δbid_wall (1期). 买盘挂单变化."""
    return delta(df['bid_wall_20'], 1)

def depth_chg_ask(df):
    """Δask_wall (1期). 卖盘挂单变化."""
    return delta(df['ask_wall_20'], 1)

def depth_chg_total(df):
    """Δtotal_depth (1期). 总深度变化."""
    return delta(df['bid_wall_20'] + df['ask_wall_20'], 1)

def depth_chg_ratio(df):
    """Δ(depth_ratio) (1期). 买卖盘比例变化."""
    ratio = df['bid_wall_20'] / (df['ask_wall_20'] + 1e-10)
    return delta(ratio, 1)

def buy_ratio_chg_1(df):
    """Δbuy_ratio (1期). 成交方向变化."""
    return delta(df['buy_ratio'], 1)

def buy_ratio_ema_3(df):
    """EMA3(buy_ratio). 短期成交趋势."""
    return ema(df['buy_ratio'], 3)

def oi_chg_1(df):
    """ΔOI (1期). 持仓量变化."""
    return delta(df['open_interest'], 1)

def oi_chg_pct(df):
    """OI变化率."""
    return pct_change(df['open_interest'], 1)

def fr_chg_1(df):
    """ΔFR (1期). 资金费率变化."""
    return delta(df['funding_rate'], 1)


# ============================================================
# 3. EVENT FEATURES — regime shift detection
# ============================================================

def spread_expansion_event(df, threshold=2.0):
    """Spread突然扩大 > threshold倍."""
    ratio = df['spread'] / (df['spread'].rolling(10).mean() + 1e-10)
    return (ratio > threshold).astype(int)

def spread_squeeze_event(df, threshold=0.3):
    """Spread突然收窄 < threshold倍."""
    ratio = df['spread'] / (df['spread'].rolling(10).mean() + 1e-10)
    return (ratio < threshold).astype(int)

def depth_vanish_bid(df, threshold=0.5):
    """买盘深度消失 < threshold倍."""
    ratio = df['bid_wall_20'] / (df['bid_wall_20'].rolling(10).mean() + 1e-10)
    return (ratio < threshold).astype(int)

def depth_vanish_ask(df, threshold=0.5):
    """卖盘深度消失 < threshold倍."""
    ratio = df['ask_wall_20'] / (df['ask_wall_20'].rolling(10).mean() + 1e-10)
    return (ratio < threshold).astype(int)

def depth_surge_bid(df, threshold=2.0):
    """买盘深度暴增 > threshold倍."""
    ratio = df['bid_wall_20'] / (df['bid_wall_20'].rolling(10).mean() + 1e-10)
    return (ratio > threshold).astype(int)

def depth_surge_ask(df, threshold=2.0):
    """卖盘深度暴增 > threshold倍."""
    ratio = df['ask_wall_20'] / (df['ask_wall_20'].rolling(10).mean() + 1e-10)
    return (ratio > threshold).astype(int)

def imbalance_flip(df):
    """盘口从买压翻转为卖压 (或反之)."""
    return ((df['imbalance'] > 0.2) & (df['imbalance'].shift(1) < -0.2) |
            (df['imbalance'] < -0.2) & (df['imbalance'].shift(1) > 0.2)).astype(int)

def buy_ratio_extreme_buy(df, threshold=0.7):
    """极端买盘成交 > threshold."""
    return (df['buy_ratio'] > threshold).astype(int)

def buy_ratio_extreme_sell(df, threshold=0.3):
    """极端卖盘成交 < threshold."""
    return (df['buy_ratio'] < threshold).astype(int)

def oi_surge(df, threshold=0.05):
    """OI暴增 > threshold%."""
    return (pct_change(df['open_interest'], 1) > threshold).astype(int)

def oi_drop(df, threshold=-0.05):
    """OI暴降 < threshold%."""
    return (pct_change(df['open_interest'], 1) < threshold).astype(int)

def fr_extreme_neg(df, threshold=-0.0005):
    """极端负费率."""
    return (df['funding_rate'] < threshold).astype(int)

def fr_extreme_pos(df, threshold=0.0005):
    """极端正费率."""
    return (df['funding_rate'] > threshold).astype(int)


# ============================================================
# 4. CROSS-ASSET FEATURES — lead-lag between symbols
# ============================================================

def cross_imbalance(df, source_symbol, target_symbol, lag=1):
    """
    Cross-asset imbalance signal.
    source_symbol's imbalance -> predict target_symbol's next return.
    Returns source imbalance aligned to target timestamps.
    """
    source = df[df['symbol'] == source_symbol][['timestamp', 'imbalance']].copy()
    source = source.rename(columns={'imbalance': f'imb_{source_symbol}'})
    target = df[df['symbol'] == target_symbol][['timestamp']].copy()

    # Merge with tolerance
    merged = pd.merge_asof(
        target.sort_values('timestamp'),
        source.sort_values('timestamp'),
        on='timestamp',
        tolerance=pd.Timedelta(minutes=15),
        direction='nearest'
    )
    return merged[f'imb_{source_symbol}']

def cross_buy_ratio(df, source_symbol, target_symbol):
    """Cross-asset buy_ratio signal."""
    source = df[df['symbol'] == source_symbol][['timestamp', 'buy_ratio']].copy()
    source = source.rename(columns={'buy_ratio': f'br_{source_symbol}'})
    target = df[df['symbol'] == target_symbol][['timestamp']].copy()
    merged = pd.merge_asof(
        target.sort_values('timestamp'),
        source.sort_values('timestamp'),
        on='timestamp',
        tolerance=pd.Timedelta(minutes=15),
        direction='nearest'
    )
    return merged[f'br_{source_symbol}']

def cross_depth_chg(df, source_symbol, target_symbol):
    """Cross-asset depth change signal."""
    source = df[df['symbol'] == source_symbol][['timestamp', 'bid_wall_20', 'ask_wall_20']].copy()
    source['depth_chg'] = delta(source['bid_wall_20'] + source['ask_wall_20'], 1)
    source = source[['timestamp', 'depth_chg']].rename(columns={'depth_chg': f'dc_{source_symbol}'})
    target = df[df['symbol'] == target_symbol][['timestamp']].copy()
    merged = pd.merge_asof(
        target.sort_values('timestamp'),
        source.sort_values('timestamp'),
        on='timestamp',
        tolerance=pd.Timedelta(minutes=15),
        direction='nearest'
    )
    return merged[f'dc_{source_symbol}']


# ============================================================
# 5. TIME / PERSISTENCE FEATURES — streak and pattern
# ============================================================

def streak_direction(series, threshold=0):
    """
    连续方向计数.
    正值=连续N期高于threshold, 负值=连续N期低于threshold.
    """
    result = pd.Series(0, index=series.index, dtype=int)
    for i in range(1, len(series)):
        if series.iloc[i] > threshold:
            result.iloc[i] = max(result.iloc[i-1], 0) + 1
        elif series.iloc[i] < -threshold:
            result.iloc[i] = min(result.iloc[i-1], 0) - 1
        else:
            result.iloc[i] = 0
    return result

def imbalance_streak(df, threshold=0.1):
    """连续盘口偏向计数. 正=连续买压, 负=连续卖压."""
    return streak_direction(df['imbalance'], threshold)

def buy_ratio_streak(df, threshold=0.5):
    """连续成交偏向计数. 正=连续主动买, 负=连续主动卖."""
    return streak_direction(df['buy_ratio'] - 0.5, threshold - 0.5)

def imbalance_persistence(df, window=5):
    """盘口持续性. imbalance在window期内的符号一致性."""
    signs = np.sign(df['imbalance'])
    return signs.rolling(window).mean()

def depth_buildup_bid(df, window=3):
    """买盘持续堆积. window期内bid_wall连续增加."""
    chg = delta(df['bid_wall_20'], 1)
    return (chg > 0).rolling(window).sum()

def depth_buildup_ask(df, window=3):
    """卖盘持续堆积. window期内ask_wall连续增加."""
    chg = delta(df['ask_wall_20'], 1)
    return (chg > 0).rolling(window).sum()

def vol_trend(df, window=5):
    """成交量趋势. 1h vol的短期趋势."""
    return df['vol_1h'].rolling(window).mean() / (df['vol_1h'].rolling(20).mean() + 1e-10)


# ============================================================
# FEATURE REGISTRY
# ============================================================

FEATURE_REGISTRY = {
    # Category 1: Static
    'imbalance': ('static', imbalance),
    'spread_abs': ('static', spread_abs),
    'spread_bps': ('static', spread_bps),
    'depth_bid': ('static', depth_bid),
    'depth_ask': ('static', depth_ask),
    'depth_total': ('static', depth_total),
    'depth_ratio': ('static', depth_ratio),
    'buy_ratio': ('static', buy_ratio),
    'buy_vol': ('static', buy_vol),
    'sell_vol': ('static', sell_vol),
    'trade_imbalance': ('static', trade_imbalance),
    'funding_rate': ('static', funding_rate),
    'open_interest': ('static', open_interest),
    'price_vs_mid': ('static', price_vs_mid),
    'candle_body_ratio': ('static', candle_body_ratio),
    'candle_range_norm': ('static', candle_range_norm),
    'vol_1h': ('static', vol_1h),

    # Category 2: Delta
    'imb_chg_1': ('delta', imbalance_chg_1),
    'imb_chg_3': ('delta', imbalance_chg_3),
    'imb_ema_3': ('delta', imbalance_ema_3),
    'imb_ema_5': ('delta', imbalance_ema_5),
    'imb_zscore': ('delta', lambda df: imbalance_zscore(df, 20)),
    'spread_chg_1': ('delta', spread_chg_1),
    'spread_zscore': ('delta', lambda df: spread_zscore(df, 20)),
    'dc_bid': ('delta', depth_chg_bid),
    'dc_ask': ('delta', depth_chg_ask),
    'dc_total': ('delta', depth_chg_total),
    'dc_ratio': ('delta', depth_chg_ratio),
    'br_chg_1': ('delta', buy_ratio_chg_1),
    'br_ema_3': ('delta', buy_ratio_ema_3),
    'oi_chg_1': ('delta', oi_chg_1),
    'oi_chg_pct': ('delta', oi_chg_pct),
    'fr_chg_1': ('delta', fr_chg_1),

    # Category 3: Events
    'ev_spread_expand': ('event', spread_expansion_event),
    'ev_spread_squeeze': ('event', spread_squeeze_event),
    'ev_depth_vanish_bid': ('event', depth_vanish_bid),
    'ev_depth_vanish_ask': ('event', depth_vanish_ask),
    'ev_depth_surge_bid': ('event', depth_surge_bid),
    'ev_depth_surge_ask': ('event', depth_surge_ask),
    'ev_imb_flip': ('event', imbalance_flip),
    'ev_extreme_buy': ('event', buy_ratio_extreme_buy),
    'ev_extreme_sell': ('event', buy_ratio_extreme_sell),
    'ev_oi_surge': ('event', oi_surge),
    'ev_oi_drop': ('event', oi_drop),
    'ev_fr_neg': ('event', fr_extreme_neg),
    'ev_fr_pos': ('event', fr_extreme_pos),

    # Category 5: Time/Persistence
    'imb_streak': ('time', lambda df: imbalance_streak(df, 0.1)),
    'br_streak': ('time', lambda df: buy_ratio_streak(df, 0.5)),
    'imb_persist_5': ('time', lambda df: imbalance_persistence(df, 5)),
    'depth_build_bid': ('time', lambda df: depth_buildup_bid(df, 3)),
    'depth_build_ask': ('time', lambda df: depth_buildup_ask(df, 3)),
    'vol_trend': ('time', vol_trend),
}


def compute_single_asset(df_single, features=None):
    """
    Compute all features for a single asset's time series.
    df_single must be sorted by timestamp, single symbol.
    """
    if features is None:
        features = FEATURE_REGISTRY

    result = pd.DataFrame(index=df_single.index)
    for name, (cat, func) in features.items():
        if cat == 'cross':
            continue  # cross features need multi-asset data
        try:
            result[name] = func(df_single)
        except Exception as e:
            result[name] = np.nan
    return result


def compute_cross_asset(df_all, target_symbol, source_symbols=None):
    """
    Compute cross-asset features for target_symbol.
    """
    if source_symbols is None:
        source_symbols = [s for s in df_all['symbol'].unique() if s != target_symbol]

    target = df_all[df_all['symbol'] == target_symbol].copy()
    result = pd.DataFrame(index=target.index)

    for src in source_symbols:
        src_safe = src.split('/')[0]  # 'ETH/USDT:USDT' -> 'ETH'
        try:
            result[f'imb_{src_safe}'] = cross_imbalance(df_all, src, target_symbol).values
        except:
            pass
        try:
            result[f'br_{src_safe}'] = cross_buy_ratio(df_all, src, target_symbol).values
        except:
            pass

    return result


def compute_all(df_all, target_symbol='BTC/USDT:USDT'):
    """
    Compute full feature set for target_symbol.
    Returns DataFrame with all features.
    """
    single = df_all[df_all['symbol'] == target_symbol].copy()
    single = single.sort_values('timestamp').reset_index(drop=True)

    # Single-asset features
    feat_single = compute_single_asset(single)

    # Cross-asset features
    feat_cross = compute_cross_asset(df_all, target_symbol)

    # Combine
    result = pd.concat([single[['timestamp', 'symbol', 'last_price']],
                        feat_single.reset_index(drop=True),
                        feat_cross.reset_index(drop=True)], axis=1)
    return result
