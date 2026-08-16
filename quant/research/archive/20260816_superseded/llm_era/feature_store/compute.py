"""
Feature Computation Pipeline
==============================
Reads raw data (OHLCV, orderbook), computes standardized features,
stores them in the Feature Store.

Feature categories:
  1. Price — returns, ranges, gaps, candle structure
  2. Volume — volume ratios, volume trends
  3. Momentum — RSI, ROC, streaks, MACD
  4. Volatility — ATR, Bollinger, range stats
  5. Trend — EMA distances, MA slopes, ADX
  6. Orderbook — imbalance, spread, depth (when available)
  7. Cross — ETH/BTC ratio, correlation

Run: python -m research.feature_store.compute
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
import sqlite3, pandas as pd, numpy as np
from datetime import datetime
from research.feature_store.schema import init_db, get_conn, register_feature, store_features

# Source databases
KLINE_DB = '/opt/xnlh/data/full_market.db'
ORDERBOOK_DB = '/opt/xnlh/data/orderbook.db'


def load_klines():
    """Load all kline data."""
    conn = sqlite3.connect(KLINE_DB)
    df = pd.read_sql("SELECT inst_id, ts, open, high, low, close, vol FROM klines WHERE bar='1H' ORDER BY inst_id, ts", conn)
    conn.close()
    df['ts'] = pd.to_datetime(df['ts'])
    return df


def compute_price_features(df):
    """Price-based features."""
    close = df['close']; open_ = df['open']
    high = df['high']; low = df['low']
    ret = close.pct_change()
    body = close - open_
    range_bar = high - low

    features = {}

    # Returns at multiple horizons
    for w in [1, 3, 6, 12, 24, 48]:
        features[f'ret_{w}h'] = close.pct_change(w)

    # Candle structure
    features['body_ratio'] = body.abs() / (range_bar + 1e-10)
    features['body_dir'] = np.sign(body)
    features['upper_wick'] = (high - close.clip(lower=open_)) / (range_bar + 1e-10)
    features['lower_wick'] = (close.clip(upper=open_) - low) / (range_bar + 1e-10)
    features['gap'] = open_ / close.shift(1) - 1

    # Range
    for w in [6, 12, 24, 48]:
        features[f'range_ratio_{w}h'] = range_bar / range_bar.rolling(w).mean()

    # Price position
    for w in [20, 50]:
        rolling_high = high.rolling(w).max()
        rolling_low = low.rolling(w).min()
        features[f'price_vs_high_{w}'] = close / rolling_high
        features[f'price_vs_low_{w}'] = close / rolling_low
        features[f'range_pos_{w}'] = (close - rolling_low) / (rolling_high - rolling_low + 1e-10)

    return features


def compute_volume_features(df):
    """Volume-based features."""
    vol = df['vol']
    close = df['close']
    ret = close.pct_change()

    features = {}

    # Volume ratios
    for w in [6, 12, 24, 48]:
        features[f'vol_ratio_{w}h'] = vol / vol.rolling(w).mean()

    # Volume Z-score
    features['vol_z_20'] = (vol - vol.rolling(20).mean()) / (vol.rolling(20).std() + 1e-10)

    # Volume trend
    features['vol_accel'] = (vol / vol.rolling(6).mean()) - (vol / vol.rolling(24).mean())

    # Green ratio
    for w in [6, 12, 24, 48]:
        features[f'green_ratio_{w}h'] = (ret > 0).rolling(w).mean()

    return features


def compute_momentum_features(df):
    """Momentum-based features."""
    close = df['close']
    ret = close.pct_change()

    features = {}

    # RSI
    delta = close.diff()
    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / (loss + 1e-10)
    features['rsi_14'] = 100 - (100 / (1 + rs))

    # Rate of change
    for w in [6, 12, 24, 48]:
        features[f'roc_{w}h'] = close.pct_change(w)

    # Streak (consecutive same-direction bars)
    features['streak'] = np.sign(ret).rolling(10).sum()

    # MACD
    ema12 = close.ewm(span=12).mean()
    ema26 = close.ewm(span=26).mean()
    macd = ema12 - ema26
    macd_sig = macd.ewm(span=9).mean()
    features['macd_hist'] = macd - macd_sig
    features['macd_norm'] = (macd - macd_sig) / (close + 1e-10)  # normalized

    return features


def compute_volatility_features(df):
    """Volatility-based features."""
    close = df['close']
    high = df['high']; low = df['low']
    ret = close.pct_change()
    range_bar = high - low

    features = {}

    # Realized volatility
    for w in [6, 12, 24, 48]:
        features[f'volatility_{w}h'] = ret.rolling(w).std()

    # Volatility ratio (short/long)
    features['vol_ratio_6_24'] = ret.rolling(6).std() / (ret.rolling(24).std() + 1e-10)
    features['vol_ratio_12_48'] = ret.rolling(12).std() / (ret.rolling(48).std() + 1e-10)

    # ATR (simplified)
    tr = pd.concat([high - low, (high - close.shift(1)).abs(), (low - close.shift(1)).abs()], axis=1).max(axis=1)
    features['atr_14'] = tr.rolling(14).mean()
    features['atr_ratio'] = range_bar / (features['atr_14'] + 1e-10)

    # Bollinger width
    bb_mid = close.rolling(20).mean()
    bb_std = close.rolling(20).std()
    features['bb_width'] = (2 * bb_std) / (bb_mid + 1e-10)
    features['bb_position'] = (close - bb_mid) / (bb_std + 1e-10)

    return features


def compute_trend_features(df):
    """Trend-based features."""
    close = df['close']

    features = {}

    # EMA distances
    for span in [10, 20, 50]:
        ema = close.ewm(span=span).mean()
        features[f'ema_{span}_dist'] = close / ema - 1

    # EMA cross distances
    ema10 = close.ewm(span=10).mean()
    ema20 = close.ewm(span=20).mean()
    ema50 = close.ewm(span=50).mean()
    features['ema_10_20'] = ema10 / ema20 - 1
    features['ema_20_50'] = ema20 / ema50 - 1
    features['ema_10_50'] = ema10 / ema50 - 1

    # MA slopes
    features['ema20_slope_3'] = ema20.pct_change(3)
    features['ema50_slope_6'] = ema50.pct_change(6)

    # Momentum divergence (short vs long)
    features['mom_3_12'] = close.pct_change(3) - close.pct_change(12)
    features['mom_6_24'] = close.pct_change(6) - close.pct_change(24)
    features['mom_12_48'] = close.pct_change(12) - close.pct_change(48)

    return features


def compute_orderbook_features():
    """Orderbook-based features (when available)."""
    try:
        conn = sqlite3.connect(ORDERBOOK_DB)
        df = pd.read_sql("SELECT * FROM snapshots ORDER BY symbol, timestamp", conn)
        conn.close()
    except:
        return {}

    if df.empty:
        return {}

    df['timestamp'] = pd.to_datetime(df['timestamp'])
    features_by_symbol = {}

    for symbol in df['symbol'].unique():
        coin = df[df['symbol'] == symbol].reset_index(drop=True)
        if len(coin) < 30:
            continue

        feat = {}
        feat['ob_imbalance'] = coin['imbalance']
        feat['ob_spread'] = coin['spread']
        feat['ob_buy_ratio'] = coin['buy_ratio']
        feat['ob_depth_total'] = coin['bid_wall_20'] + coin['ask_wall_20']
        feat['ob_depth_ratio'] = coin['bid_wall_20'] / (coin['ask_wall_20'] + 1e-10)

        # Change features
        feat['ob_imbalance_chg'] = coin['imbalance'].diff(1)
        feat['ob_spread_chg'] = coin['spread'].diff(1)
        feat['ob_depth_chg'] = (coin['bid_wall_20'] + coin['ask_wall_20']).diff(1)

        features_by_symbol[symbol] = (coin['timestamp'], feat)

    return features_by_symbol


def run_computation():
    """Compute all features and store them — batch mode for speed."""
    print('=' * 60)
    print('  Feature Store — Computation Pipeline (Batch Mode)')
    print('=' * 60)

    init_db()
    conn = get_conn()
    conn.execute("PRAGMA journal_mode=OFF")
    conn.execute("PRAGMA synchronous=OFF")
    conn.execute("PRAGMA cache_size=100000")

    # Register feature metadata
    categories = {
        'price': ['ret_1h', 'ret_3h', 'ret_6h', 'ret_12h', 'ret_24h', 'ret_48h',
                   'body_ratio', 'body_dir', 'upper_wick', 'lower_wick', 'gap',
                   'range_ratio_6h', 'range_ratio_12h', 'range_ratio_24h', 'range_ratio_48h',
                   'price_vs_high_20', 'price_vs_low_20', 'range_pos_20',
                   'price_vs_high_50', 'price_vs_low_50', 'range_pos_50'],
        'volume': ['vol_ratio_6h', 'vol_ratio_12h', 'vol_ratio_24h', 'vol_ratio_48h',
                    'vol_z_20', 'vol_accel',
                    'green_ratio_6h', 'green_ratio_12h', 'green_ratio_24h', 'green_ratio_48h'],
        'momentum': ['rsi_14', 'roc_6h', 'roc_12h', 'roc_24h', 'roc_48h',
                      'streak', 'macd_hist', 'macd_norm'],
        'volatility': ['volatility_6h', 'volatility_12h', 'volatility_24h', 'volatility_48h',
                        'vol_ratio_6_24', 'vol_ratio_12_48',
                        'atr_14', 'atr_ratio', 'bb_width', 'bb_position'],
        'trend': ['ema_10_dist', 'ema_20_dist', 'ema_50_dist',
                   'ema_10_20', 'ema_20_50', 'ema_10_50',
                   'ema20_slope_3', 'ema50_slope_6',
                   'mom_3_12', 'mom_6_24', 'mom_12_48'],
    }

    all_features = []
    for cat, feats in categories.items():
        for f in feats:
            register_feature(conn, f, cat, f'{cat}: {f}')
            all_features.append(f)
    conn.commit()
    print(f'  Registered {len(all_features)} features')

    # Load kline data
    print('\n  Loading kline data...')
    klines = load_klines()
    symbols = klines['inst_id'].unique()
    print(f'  {len(symbols)} symbols')

    # Batch buffer
    batch = []
    BATCH_SIZE = 50000
    total_rows = 0

    for idx, symbol in enumerate(symbols):
        coin = klines[klines['inst_id'] == symbol].reset_index(drop=True)
        if len(coin) < 100:
            continue

        # Compute all features at once
        all_feats = {}
        all_feats.update(compute_price_features(coin))
        all_feats.update(compute_volume_features(coin))
        all_feats.update(compute_momentum_features(coin))
        all_feats.update(compute_volatility_features(coin))
        all_feats.update(compute_trend_features(coin))

        ts_list = [str(t) for t in coin['ts']]

        for feat_name, feat_series in all_feats.items():
            registered_name = feat_name
            if feat_name + 'h' in all_features:
                registered_name = feat_name + 'h'

            vals = feat_series.values
            for i in range(len(coin)):
                v = vals[i]
                if not np.isnan(v) and not np.isinf(v):
                    batch.append((ts_list[i], symbol, registered_name, float(v)))

        # Flush batch
        if len(batch) >= BATCH_SIZE:
            conn.executemany("""
                INSERT OR REPLACE INTO features (timestamp, symbol, feature, value)
                VALUES (?, ?, ?, ?)
            """, batch)
            conn.commit()
            total_rows += len(batch)
            print(f'  [{idx+1}/{len(symbols)}] {symbol}: flushed {len(batch)} rows ({total_rows} total)')
            batch = []

        elif (idx + 1) % 50 == 0:
            print(f'  [{idx+1}/{len(symbols)}] {symbol}: buffering...')

    # Final flush
    if batch:
        conn.executemany("""
            INSERT OR REPLACE INTO features (timestamp, symbol, feature, value)
            VALUES (?, ?, ?, ?)
        """, batch)
        conn.commit()
        total_rows += len(batch)

    # Orderbook features
    print('\n  Loading orderbook...')
    ob_features = compute_orderbook_features()
    ob_batch = []
    for symbol, (timestamps, feats) in ob_features.items():
        ts_list = [str(t) for t in timestamps]
        for feat_name, feat_series in feats.items():
            vals = feat_series.values if hasattr(feat_series, 'values') else [feat_series] * len(timestamps)
            for i in range(len(timestamps)):
                v = vals[i]
                if not np.isnan(v) and not np.isinf(v):
                    ob_batch.append((ts_list[i], symbol, f'ob_{feat_name}', float(v)))
    if ob_batch:
        conn.executemany("INSERT OR REPLACE INTO features VALUES (?, ?, ?, ?, datetime('now'))", ob_batch)
        conn.commit()
        total_rows += len(ob_batch)

    # Summary
    print(f'\n  Total: {total_rows} rows')
    n_sym = conn.execute("SELECT COUNT(DISTINCT symbol) FROM features").fetchone()[0]
    n_feat = conn.execute("SELECT COUNT(DISTINCT feature) FROM features").fetchone()[0]
    print(f'  {n_sym} symbols, {n_feat} features')
    conn.close()
    print(f'  Feature Store ready.')
    print('=' * 60)


if __name__ == '__main__':
    run_computation()
