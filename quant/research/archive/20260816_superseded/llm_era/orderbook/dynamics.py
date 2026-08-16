"""
Orderbook Dynamics Features
============================
Time-series features that capture HOW the orderbook changes,
not just its current state.

Categories:
  1. Speed — how fast imbalance/depth changes
  2. Acceleration — is change speeding up or slowing down
  3. Duration — how long in current state
  4. Recovery — how fast imbalance returns to neutral
  5. Momentum — is the orderbook trend continuing
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import duckdb, pandas as pd, numpy as np
from scipy import stats

DB = 'D:/XNLH/data/market_data_server.duckdb'


def load_data(symbol='BTC/USDT:USDT'):
    con = duckdb.connect(DB, read_only=True)
    df = con.execute(
        "SELECT timestamp, last_price, imbalance, spread, bid_wall_20, ask_wall_20, buy_ratio "
        "FROM ob_snapshots WHERE symbol='" + symbol + "' ORDER BY timestamp"
    ).fetchdf()
    con.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    df['gap'] = df['timestamp'].diff().dt.total_seconds()
    return df[df['gap'] < 10].copy().reset_index(drop=True)


def compute_dynamics(df):
    """Compute orderbook dynamics features."""
    N = len(df)
    feat = pd.DataFrame(index=df.index)

    imb = df['imbalance']
    depth = df['bid_wall_20'] + df['ask_wall_20']
    spread = df['spread']
    price = df['last_price']

    # === 1. SPEED — rate of change ===

    # Imbalance speed (change per snapshot)
    feat['imb_speed_1'] = imb.diff(1)
    feat['imb_speed_3'] = imb.diff(3) / 3  # per-bar rate
    feat['imb_speed_6'] = imb.diff(6) / 6

    # Depth speed
    feat['depth_speed_1'] = depth.diff(1)
    feat['depth_speed_3'] = depth.diff(3) / 3

    # Spread speed
    feat['spread_speed_1'] = spread.diff(1)

    # Price speed (return per snapshot)
    feat['price_speed_1'] = price.pct_change(1)
    feat['price_speed_3'] = price.pct_change(3) / 3

    # === 2. ACCELERATION — is change speeding up? ===

    # Imbalance acceleration (speed change)
    feat['imb_accel'] = feat['imb_speed_1'].diff(1)

    # Depth acceleration
    feat['depth_accel'] = feat['depth_speed_1'].diff(1)

    # Price acceleration
    feat['price_accel'] = feat['price_speed_1'].diff(1)

    # Volume acceleration
    vol_ratio = df.get('buy_ratio', pd.Series(0.5, index=df.index))
    feat['vol_accel'] = vol_ratio.diff(3)

    # === 3. DURATION — how long in current state ===

    # Consecutive positive imbalance bars
    imb_pos = (imb > 0).astype(int)
    streak = pd.Series(0, index=df.index, dtype=int)
    for i in range(1, N):
        if imb_pos.iloc[i] == 1:
            streak.iloc[i] = streak.iloc[i-1] + 1
        else:
            streak.iloc[i] = 0
    feat['imb_pos_duration'] = streak

    # Consecutive negative imbalance bars
    imb_neg = (imb < 0).astype(int)
    streak_neg = pd.Series(0, index=df.index, dtype=int)
    for i in range(1, N):
        if imb_neg.iloc[i] == 1:
            streak_neg.iloc[i] = streak_neg.iloc[i-1] + 1
        else:
            streak_neg.iloc[i] = 0
    feat['imb_neg_duration'] = streak_neg

    # Current direction (positive = buy pressure building)
    feat['imb_direction'] = feat['imb_pos_duration'] - feat['imb_neg_duration']

    # === 4. RECOVERY — how fast does imbalance return to neutral ===

    # Time since imbalance crossed zero
    imb_sign = np.sign(imb)
    sign_change = (imb_sign != imb_sign.shift(1)).astype(int)
    bars_since_cross = pd.Series(0, index=df.index, dtype=int)
    for i in range(1, N):
        if sign_change.iloc[i] == 1:
            bars_since_cross.iloc[i] = 0
        else:
            bars_since_cross.iloc[i] = bars_since_cross.iloc[i-1] + 1
    feat['bars_since_cross'] = bars_since_cross

    # Imbalance distance from zero (how far from neutral)
    feat['imb_distance'] = imb.abs()

    # Recovery speed: how fast imbalance moves toward zero
    imb_prev = imb.shift(1)
    moving_to_zero = ((imb > 0) & (imb < imb_prev)) | ((imb < 0) & (imb > imb_prev))
    feat['recovery_speed'] = moving_to_zero.astype(int) * imb.abs()

    # === 5. MOMENTUM — is the orderbook trend continuing ===

    # Imbalance EMA crossover
    imb_ema3 = imb.ewm(span=3).mean()
    imb_ema6 = imb.ewm(span=6).mean()
    feat['imb_momentum'] = imb_ema3 - imb_ema6

    # Depth momentum (is depth building or thinning)
    depth_ema3 = depth.ewm(span=3).mean()
    depth_ema6 = depth.ewm(span=6).mean()
    feat['depth_momentum'] = depth_ema3 - depth_ema6

    # Buy ratio momentum
    br = df['buy_ratio']
    feat['br_momentum'] = br.ewm(span=3).mean() - br.ewm(span=6).mean()

    # === 6. VOLATILITY — orderbook instability ===

    # Imbalance volatility (rolling std)
    feat['imb_vol_6'] = imb.rolling(6).std()
    feat['imb_vol_12'] = imb.rolling(12).std()

    # Depth volatility
    feat['depth_vol_6'] = depth.rolling(6).std()

    # Spread volatility
    feat['spread_vol_6'] = spread.rolling(6).std()

    # === 7. COMPOSITE — combined dynamics ===

    # Imbalance velocity × distance (momentum × how far from neutral)
    feat['imb_impulse'] = feat['imb_speed_3'] * feat['imb_distance']

    # Depth build rate × imbalance (building walls in direction of pressure)
    feat['depth_pressure'] = feat['depth_speed_3'] * np.sign(imb)

    # Spread squeeze + imbalance (tight spread + directional pressure)
    spread_z = (spread - spread.rolling(30).mean()) / (spread.rolling(30).std() + 1e-10)
    feat['squeeze_imbalance'] = (-spread_z) * imb.abs()  # tight spread + strong imbalance

    return feat


def run_analysis():
    print('=' * 70)
    print('  Orderbook Dynamics Features — IC Analysis')
    print('=' * 70)

    for coin, sym in [('BTC', 'BTC/USDT:USDT'), ('ETH', 'ETH/USDT:USDT')]:
        df = load_data(sym)
        feat = compute_dynamics(df)

        # Forward returns
        fwd_30s = df['last_price'].pct_change(3).shift(-3)
        fwd_1min = df['last_price'].pct_change(6).shift(-6)
        fwd_5min = df['last_price'].pct_change(30).shift(-30)

        print(f'\n  --- {coin} ({len(df)} rows) ---')
        print(f'  {"Feature":<25} {"30s IC":>8} {"1min IC":>8} {"5min IC":>8} {"Pass?":>6}')
        print(f'  {"-"*60}')

        results = []
        for col in feat.columns:
            ics = []
            for fwd in [fwd_30s, fwd_1min, fwd_5min]:
                valid = pd.DataFrame({'f': feat[col], 'r': fwd}).dropna()
                if len(valid) < 50:
                    ics.append((0, 1))
                    continue
                ic, p = stats.spearmanr(valid['f'], valid['r'])
                ics.append((ic if not np.isnan(ic) else 0, p))

            passed = any(abs(ic) > 0.05 and p < 0.01 for ic, p in ics)
            results.append((col, ics, passed))

        # Sort by max |IC|
        results.sort(key=lambda x: -max(abs(ic) for ic, _ in x[1]))

        for col, ics, passed in results[:20]:
            row = f'  {col:<25}'
            for ic, p in ics:
                sig = '***' if p < 0.01 else '**' if p < 0.05 else '*' if p < 0.1 else ''
                row += f' {ic:>+6.3f}{sig}'
            row += f'   {"PASS" if passed else "":>5}'
            print(row)

    print('\n' + '=' * 70)


if __name__ == '__main__':
    run_analysis()
