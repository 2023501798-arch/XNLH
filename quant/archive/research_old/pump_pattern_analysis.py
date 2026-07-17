"""
Pump Pattern Analysis
======================
Analyze what happens BEFORE a pump. Find the actual patterns.

Method:
1. Find all big pump winners (trailing_stop exits, ret > 5%)
2. Look at the 3-12 bars BEFORE the pump entry
3. Calculate features of the pre-pump state
4. Compare with random non-pump periods
5. Find which features best distinguish pumps from non-pumps
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np
from datetime import datetime

DB_PATH = '/opt/xnlh/data/full_market.db'


def load_data():
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql("SELECT inst_id, ts, open, high, low, close, vol FROM klines WHERE bar='1H' ORDER BY inst_id, ts", conn)
    conn.close()
    df['ts'] = pd.to_datetime(df['ts'])
    return df


def find_pumps(df):
    """Find all pump events and their outcomes."""
    close = df['close']; ret = close.pct_change()
    vol = df['vol']; high = df['high']; low = df['low']
    vol_ma = vol.rolling(20).mean(); vol_ratio = vol / vol_ma
    N = len(df)

    pumps = []
    for i in range(23, N):
        # Original signal: 3 green bars + 5% gain + volume
        if not all(ret.iloc[i-j] > 0 for j in range(3)):
            continue
        gain = close.iloc[i] / close.iloc[i-3] - 1
        if gain < 0.05:
            continue
        has_vol = any(vol_ratio.iloc[i-j] > 1.3 for j in range(3))
        if not has_vol:
            continue

        # Track outcome
        entry_price = close.iloc[i]
        peak = entry_price
        exit_ret = None
        exit_bars = 0
        for j in range(1, min(72, N - i)):
            fp = close.iloc[i + j]
            fh = high.iloc[i + j]
            peak = max(peak, fh)
            r = fp / entry_price - 1
            dd = fp / peak - 1
            if r <= -0.15:
                exit_ret = r; exit_bars = j; break
            elif r > 0 and dd <= -0.10:
                exit_ret = r; exit_bars = j; break
        if exit_ret is None:
            j_end = min(72, N - i - 1)
            exit_ret = close.iloc[i + j_end] / entry_price - 1
            exit_bars = j_end

        pumps.append({
            'idx': i,
            'entry_time': df['ts'].iloc[i],
            'entry_price': entry_price,
            'exit_ret': exit_ret,
            'peak_ret': peak / entry_price - 1,
            'exit_bars': exit_bars,
            'gain_3bar': gain,
            'vol_ratio': vol_ratio.iloc[i],
        })

    return pd.DataFrame(pumps)


def analyze_pre_pump(df, pumps, lookback=12):
    """Analyze features in the lookback period before each pump."""
    close = df['close']; ret = close.pct_change()
    vol = df['vol']; high = df['high']; low = df['low']
    vol_ma = vol.rolling(20).mean(); vol_ratio = vol / vol_ma
    range_bar = high - low
    range_ma = range_bar.rolling(20).mean()
    ema20 = close.ewm(span=20).mean()
    ema50 = close.ewm(span=50).mean()

    features = []
    for _, pump in pumps.iterrows():
        idx = int(pump['idx'])
        if idx < lookback + 20:
            continue

        # Pre-pump features
        pre_ret = ret.iloc[idx-lookback:idx]
        pre_vol = vol_ratio.iloc[idx-lookback:idx]
        pre_range = range_bar.iloc[idx-lookback:idx] / range_ma.iloc[idx-lookback:idx]

        feat = {
            'idx': idx,
            'exit_ret': pump['exit_ret'],
            'peak_ret': pump['peak_ret'],
            'is_winner': pump['exit_ret'] > 0.05,

            # Price behavior before pump
            'pre_ret_sum': pre_ret.sum(),  # Total return before pump
            'pre_ret_mean': pre_ret.mean(),  # Avg return before pump
            'pre_ret_std': pre_ret.std(),  # Volatility before pump
            'pre_ret_min': pre_ret.min(),  # Max drawdown before pump
            'pre_ret_max': pre_ret.max(),  # Max gain before pump
            'pre_green_ratio': (pre_ret > 0).mean(),  # % green bars

            # Volume behavior before pump
            'pre_vol_mean': pre_vol.mean(),  # Avg volume ratio
            'pre_vol_max': pre_vol.max(),  # Max volume ratio
            'pre_vol_trend': pre_vol.iloc[-3:].mean() - pre_vol.iloc[:3].mean(),  # Volume trend
            'pre_vol_expanding': (pre_vol.iloc[-3:] > pre_vol.iloc[:3].mean()).sum(),  # Expanding vol bars

            # Range behavior before pump
            'pre_range_mean': pre_range.mean(),  # Avg range ratio
            'pre_range_shrink': (pre_range.iloc[-3:] < 0.7).sum(),  # Tight range bars
            'pre_range_trend': pre_range.iloc[-3:].mean() - pre_range.iloc[:3].mean(),

            # Price vs moving averages
            'price_vs_ema20': close.iloc[idx] / ema20.iloc[idx] - 1,
            'price_vs_ema50': close.iloc[idx] / ema50.iloc[idx] - 1,
            'ema20_vs_ema50': ema20.iloc[idx] / ema50.iloc[idx] - 1,

            # Momentum
            'ret_6h': close.iloc[idx] / close.iloc[idx-6] - 1,
            'ret_12h': close.iloc[idx] / close.iloc[idx-12] - 1,
            'ret_24h': close.iloc[idx] / close.iloc[idx-24] if idx >= 24 else 0,

            # Candle patterns
            'upper_wick_ratio': (high.iloc[idx] - max(close.iloc[idx], df['open'].iloc[idx])) / (range_bar.iloc[idx] + 1e-10),
            'lower_wick_ratio': (min(close.iloc[idx], df['open'].iloc[idx]) - low.iloc[idx]) / (range_bar.iloc[idx] + 1e-10),
            'body_ratio': abs(close.iloc[idx] - df['open'].iloc[idx]) / (range_bar.iloc[idx] + 1e-10),
        }
        features.append(feat)

    return pd.DataFrame(features)


def random_baseline(df, n_samples=2000, lookback=12):
    """Generate random non-pump periods for comparison."""
    close = df['close']; ret = close.pct_change()
    vol = df['vol']; high = df['high']; low = df['low']
    vol_ma = vol.rolling(20).mean(); vol_ratio = vol / vol_ma
    range_bar = high - low
    range_ma = range_bar.rolling(20).mean()
    ema20 = close.ewm(span=20).mean()
    ema50 = close.ewm(span=50).mean()

    rng = np.random.default_rng(42)
    valid_indices = list(range(lookback + 50, len(df) - 72))
    if len(valid_indices) < n_samples:
        n_samples = len(valid_indices)
    sampled = rng.choice(valid_indices, size=n_samples, replace=False)

    features = []
    for idx in sampled:
        pre_ret = ret.iloc[idx-lookback:idx]
        pre_vol = vol_ratio.iloc[idx-lookback:idx]
        pre_range = range_bar.iloc[idx-lookback:idx] / range_ma.iloc[idx-lookback:idx]

        feat = {
            'idx': idx,
            'exit_ret': 0, 'peak_ret': 0, 'is_winner': False,

            'pre_ret_sum': pre_ret.sum(),
            'pre_ret_mean': pre_ret.mean(),
            'pre_ret_std': pre_ret.std(),
            'pre_ret_min': pre_ret.min(),
            'pre_ret_max': pre_ret.max(),
            'pre_green_ratio': (pre_ret > 0).mean(),

            'pre_vol_mean': pre_vol.mean(),
            'pre_vol_max': pre_vol.max(),
            'pre_vol_trend': pre_vol.iloc[-3:].mean() - pre_vol.iloc[:3].mean(),
            'pre_vol_expanding': (pre_vol.iloc[-3:] > pre_vol.iloc[:3].mean()).sum(),

            'pre_range_mean': pre_range.mean(),
            'pre_range_shrink': (pre_range.iloc[-3:] < 0.7).sum(),
            'pre_range_trend': pre_range.iloc[-3:].mean() - pre_range.iloc[:3].mean(),

            'price_vs_ema20': close.iloc[idx] / ema20.iloc[idx] - 1,
            'price_vs_ema50': close.iloc[idx] / ema50.iloc[idx] - 1,
            'ema20_vs_ema50': ema20.iloc[idx] / ema50.iloc[idx] - 1,

            'ret_6h': close.iloc[idx] / close.iloc[idx-6] - 1 if idx >= 6 else 0,
            'ret_12h': close.iloc[idx] / close.iloc[idx-12] - 1 if idx >= 12 else 0,
            'ret_24h': close.iloc[idx] / close.iloc[idx-24] - 1 if idx >= 24 else 0,

            'upper_wick_ratio': (high.iloc[idx] - max(close.iloc[idx], df['open'].iloc[idx])) / (range_bar.iloc[idx] + 1e-10),
            'lower_wick_ratio': (min(close.iloc[idx], df['open'].iloc[idx]) - low.iloc[idx]) / (range_bar.iloc[idx] + 1e-10),
            'body_ratio': abs(close.iloc[idx] - df['open'].iloc[idx]) / (range_bar.iloc[idx] + 1e-10),
        }
        features.append(feat)

    return pd.DataFrame(features)


def main():
    print('=' * 80)
    print('  Pump Pattern Analysis — What Happens BEFORE a Pump?')
    print('=' * 80)

    raw = load_data()
    data = {}
    for inst in raw['inst_id'].unique():
        data[inst] = raw[raw['inst_id'] == inst].reset_index(drop=True)
    print(f'\n  {len(data)} coins loaded')

    # Find all pumps across all coins
    all_pumps = []
    for inst, df in data.items():
        pumps = find_pumps(df)
        if len(pumps) > 0:
            pumps['inst'] = inst
            all_pumps.append(pumps)

    pumps_df = pd.concat(all_pumps, ignore_index=True)
    print(f'  {len(pumps_df)} pump events found')

    # Analyze pre-pump features
    print('\n  Analyzing pre-pump patterns...')
    all_features = []
    for inst, df in data.items():
        inst_pumps = pumps_df[pumps_df['inst'] == inst]
        if len(inst_pumps) == 0:
            continue
        feat = analyze_pre_pump(df, inst_pumps, lookback=12)
        if len(feat) > 0:
            feat['inst'] = inst
            all_features.append(feat)

    pump_features = pd.concat(all_features, ignore_index=True)
    print(f'  {len(pump_features)} pump features analyzed')

    # Generate random baseline
    print('  Generating random baseline...')
    # Use one representative coin for random sampling
    representative = data[list(data.keys())[0]]
    random_features = random_baseline(representative, n_samples=5000, lookback=12)
    print(f'  {len(random_features)} random samples')

    # Compare pump vs random
    print('\n  ' + '=' * 70)
    print('  PUMP vs RANDOM: Feature Comparison')
    print('  ' + '=' * 70)

    winners = pump_features[pump_features['is_winner']]
    losers = pump_features[~pump_features['is_winner']]

    feature_cols = [c for c in pump_features.columns if c.startswith('pre_') or c.startswith('price_') or c.startswith('ema_') or c.startswith('ret_') or c.startswith('upper_') or c.startswith('lower_') or c.startswith('body_')]

    print(f'\n  {"Feature":<25} {"Random":>10} {"All Pump":>10} {"Winner":>10} {"Loser":>10} {"Winner-Rand":>12}')
    print(f'  {"-"*80}')
    for col in feature_cols:
        rand_mean = random_features[col].mean()
        pump_mean = pump_features[col].mean()
        win_mean = winners[col].mean() if len(winners) > 0 else 0
        lose_mean = losers[col].mean() if len(losers) > 0 else 0
        diff = win_mean - rand_mean
        print(f'  {col:<25} {rand_mean:>+9.4f} {pump_mean:>+9.4f} {win_mean:>+9.4f} {lose_mean:>+9.4f} {diff:>+11.4f}')

    # Statistical significance: which features best separate winners from random?
    print(f'\n  Feature Importance (Winner vs Random):')
    from scipy import stats
    results = []
    for col in feature_cols:
        if winners[col].std() == 0 or random_features[col].std() == 0:
            continue
        t_stat, p_val = stats.ttest_ind(winners[col].dropna(), random_features[col].dropna())
        effect_size = (winners[col].mean() - random_features[col].mean()) / (random_features[col].std() + 1e-10)
        results.append({
            'feature': col,
            't_stat': t_stat,
            'p_val': p_val,
            'effect_size': effect_size,
            'winner_mean': winners[col].mean(),
            'random_mean': random_features[col].mean(),
        })

    results_df = pd.DataFrame(results).sort_values('effect_size', key=abs, ascending=False)
    print(f'  {"Feature":<25} {"Effect":>8} {"t-stat":>8} {"p-val":>8} {"Winner":>10} {"Random":>10}')
    print(f'  {"-"*72}')
    for _, r in results_df.head(15).iterrows():
        sig = '***' if r['p_val'] < 0.01 else '**' if r['p_val'] < 0.05 else '*' if r['p_val'] < 0.1 else ''
        print(f'  {r["feature"]:<25} {r["effect_size"]:>+7.3f} {r["t_stat"]:>+7.2f} {r["p_val"]:>7.4f} {r["winner_mean"]:>+9.4f} {r["random_mean"]:>+9.4f} {sig}')

    # Winner vs Loser comparison
    print(f'\n  Feature Importance (Winner vs Loser):')
    results2 = []
    for col in feature_cols:
        if winners[col].std() == 0 or losers[col].std() == 0:
            continue
        t_stat, p_val = stats.ttest_ind(winners[col].dropna(), losers[col].dropna())
        effect_size = (winners[col].mean() - losers[col].mean()) / (losers[col].std() + 1e-10)
        results2.append({
            'feature': col,
            't_stat': t_stat,
            'p_val': p_val,
            'effect_size': effect_size,
            'winner_mean': winners[col].mean(),
            'loser_mean': losers[col].mean(),
        })

    results2_df = pd.DataFrame(results2).sort_values('effect_size', key=abs, ascending=False)
    print(f'  {"Feature":<25} {"Effect":>8} {"t-stat":>8} {"p-val":>8} {"Winner":>10} {"Loser":>10}')
    print(f'  {"-"*72}')
    for _, r in results2_df.head(15).iterrows():
        sig = '***' if r['p_val'] < 0.01 else '**' if r['p_val'] < 0.05 else '*' if r['p_val'] < 0.1 else ''
        print(f'  {r["feature"]:<25} {r["effect_size"]:>+7.3f} {r["t_stat"]:>+7.2f} {r["p_val"]:>7.4f} {r["winner_mean"]:>+9.4f} {r["loser_mean"]:>+9.4f} {sig}')

    # Summary
    print('\n  ' + '=' * 70)
    print('  KEY PATTERNS BEFORE WINNING PUMPS:')
    print('  ' + '=' * 70)

    top_features = results_df[results_df['effect_size'].abs() > 0.1].head(10)
    for _, r in top_features.iterrows():
        direction = 'HIGHER' if r['effect_size'] > 0 else 'LOWER'
        print(f'  - {r["feature"]}: winners have {direction} values ({r["winner_mean"]:+.4f} vs {r["random_mean"]:+.4f})')

    print('\n' + '=' * 80)


if __name__ == '__main__':
    main()
