"""
Alpha Factory v4 — Self-Discovery Engine
==========================================
No pre-set hypotheses. The system:
1. Extracts hundreds of features from rolling windows
2. Automatically detects anomalies (extreme values)
3. Tests each anomaly for predictive power
4. Reports what IT found, not what I told it to find

Data: full_market.db (302 coins, 6 months 1H)
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np
from scipy import stats
from datetime import datetime
from pathlib import Path
import logging

DB_PATH = '/opt/xnlh/data/full_market.db'
REPORT_DIR = Path('/opt/xnlh/quant/reports')
REPORT_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR = Path('/opt/xnlh/quant/logs')
LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / 'alpha_factory.log'),
        logging.StreamHandler(),
    ]
)
logger = logging.getLogger('alpha_factory')


def load_data():
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql("SELECT inst_id, ts, open, high, low, close, vol FROM klines WHERE bar='1H' ORDER BY inst_id, ts", conn)
    conn.close()
    df['ts'] = pd.to_datetime(df['ts'])
    data = {}
    for inst in df['inst_id'].unique():
        coin = df[df['inst_id'] == inst].reset_index(drop=True)
        if len(coin) >= 500:
            data[inst] = coin
    return data


# ============================================================
# Step 1: Auto-extract features from rolling windows
# ============================================================

def extract_auto_features(df):
    """
    Extract hundreds of features automatically.
    No pre-set event types — just raw statistics computed over windows.
    """
    close = df['close']; ret = close.pct_change()
    vol = df['vol']; high = df['high']; low = df['low']
    open_ = df['open']
    vol_ma = vol.rolling(20).mean()
    vol_ratio = vol / vol_ma
    range_bar = high - low
    body = close - open_
    N = len(df)

    features = {}

    # === Price features over multiple windows ===
    for w in [3, 6, 12, 24, 48]:
        # Cumulative return
        features[f'ret_{w}'] = close.pct_change(w)
        # Volatility (std of returns)
        features[f'vol_{w}'] = ret.rolling(w).std()
        # Max drawdown in window
        rolling_max = close.rolling(w).max()
        features[f'dd_{w}'] = close / rolling_max - 1
        # Max gain in window
        rolling_min = close.rolling(w).min()
        features[f'gain_{w}'] = close / rolling_min - 1
        # Volume ratio (current vs window avg)
        features[f'vratio_{w}'] = vol / vol.rolling(w).mean()
        # Range ratio (current vs window avg)
        features[f'rratio_{w}'] = range_bar / range_bar.rolling(w).mean()
        # Green ratio
        features[f'green_{w}'] = (ret > 0).rolling(w).mean()
        # Body ratio (body size vs range)
        features[f'bodyr_{w}'] = body.abs().rolling(w).mean() / (range_bar.rolling(w).mean() + 1e-10)

    # === Cross-window comparisons ===
    # Short vs long momentum
    features['mom_3_12'] = features['ret_3'] - features['ret_12']
    features['mom_6_24'] = features['ret_6'] - features['ret_24']
    features['mom_12_48'] = features['ret_12'] - features['ret_48']

    # Short vs long volatility
    features['vol_3_12'] = features['vol_3'] / (features['vol_12'] + 1e-10)
    features['vol_6_24'] = features['vol_6'] / (features['vol_24'] + 1e-10)

    # Volume acceleration
    features['vol_accel'] = features['vratio_3'] - features['vratio_12']
    features['vol_accel_6'] = features['vratio_6'] - features['vratio_24']

    # === Candle-level features ===
    # Wick ratios
    upper_wick = high - close.clip(lower=open_)
    lower_wick = close.clip(upper=open_) - low
    features['upper_wick'] = upper_wick / (range_bar + 1e-10)
    features['lower_wick'] = lower_wick / (range_bar + 1e-10)
    features['wick_ratio'] = upper_wick / (lower_wick + 1e-10)

    # Body direction and size
    features['body_size'] = body.abs() / (range_bar + 1e-10)
    features['body_dir'] = np.sign(body)

    # Gap
    features['gap'] = open_ / close.shift(1) - 1

    # === Trend features ===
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

    # MA slope
    features['ema20_slope'] = ema20.pct_change(3)
    features['ema50_slope'] = ema50.pct_change(6)

    # === Volume features ===
    features['vol_z'] = (vol - vol_ma) / (vol.rolling(20).std() + 1e-10)
    features['vol_change'] = vol.pct_change(1)
    features['vol_3bar_avg'] = vol.rolling(3).mean() / vol_ma

    # === Price position ===
    features['price_vs_high'] = close / high.rolling(20).max()
    features['price_vs_low'] = close / low.rolling(20).min()
    features['range_pos'] = (close - low.rolling(20).min()) / (high.rolling(20).max() - low.rolling(20).min() + 1e-10)

    # === Momentum indicators ===
    # RSI
    delta = close.diff()
    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / (loss + 1e-10)
    features['rsi'] = 100 - (100 / (1 + rs))

    # Rate of change
    features['roc_6'] = close.pct_change(6)
    features['roc_12'] = close.pct_change(12)
    features['roc_24'] = close.pct_change(24)

    # === Streak features ===
    for i in range(N):
        if i == 0:
            continue
        # Count consecutive same-direction bars
        streak = 0
        for j in range(min(10, i)):
            if ret.iloc[i-j] > 0:
                streak += 1
            else:
                break
        for j in range(min(10, i)):
            if ret.iloc[i-j] < 0:
                streak -= 1
            else:
                break

    # Simpler streak: rolling sum of signs
    features['streak'] = np.sign(ret).rolling(10).sum()

    return features


# ============================================================
# Step 2: Auto-detect anomalies
# ============================================================

def detect_anomalies(features, df, threshold_percentile=5):
    """
    For each feature, find time points where the value is extreme
    (top or bottom percentile). These are 'anomalies' — unusual market states.
    """
    anomalies = {}

    for fname, fseries in features.items():
        if fseries.isna().all() or fseries.std() == 0:
            continue

        # Compute percentiles
        valid = fseries.dropna()
        if len(valid) < 100:
            continue

        p_low = np.percentile(valid, threshold_percentile)
        p_high = np.percentile(valid, 100 - threshold_percentile)

        # Detect extreme values
        low_mask = fseries <= p_low
        high_mask = fseries >= p_high

        if low_mask.sum() >= 10:
            anomalies[f'{fname}_low'] = {
                'series': low_mask.astype(int),
                'count': low_mask.sum(),
                'threshold': p_low,
                'direction': 'low',
            }
        if high_mask.sum() >= 10:
            anomalies[f'{fname}_high'] = {
                'series': high_mask.astype(int),
                'count': high_mask.sum(),
                'threshold': p_high,
                'direction': 'high',
            }

    return anomalies


# ============================================================
# Step 3: Test each anomaly for predictive power
# ============================================================

def test_anomaly_predictive(df, anomaly_series, forward_bars_list=[6, 12, 24, 48]):
    """Test if an anomaly predicts future returns."""
    close = df['close']
    results = {}

    for fwd in forward_bars_list:
        future_ret = close.pct_change(fwd).shift(-fwd)

        aligned = pd.DataFrame({
            'anomaly': anomaly_series,
            'ret': future_ret
        }).dropna()

        if len(aligned) < 20:
            continue

        mask = aligned['anomaly'] == 1
        if mask.sum() < 5:
            continue

        anomalous_rets = aligned.loc[mask, 'ret']
        normal_rets = aligned.loc[~mask, 'ret']

        if len(anomalous_rets) < 5 or len(normal_rets) < 10:
            continue

        # IC: correlation between anomaly and future return
        ic, pval = stats.spearmanr(aligned['anomaly'], aligned['ret'])
        if np.isnan(ic):
            continue

        # Effect size: difference in means
        t_stat, t_pval = stats.ttest_ind(anomalous_rets, normal_rets)

        results[fwd] = {
            'ic': round(ic, 4),
            'pval': round(pval, 4),
            'n_anomaly': len(anomalous_rets),
            'n_normal': len(normal_rets),
            'avg_ret_anomaly': round(anomalous_rets.mean() * 100, 4),
            'avg_ret_normal': round(normal_rets.mean() * 100, 4),
            'diff': round((anomalous_rets.mean() - normal_rets.mean()) * 100, 4),
            'wr_anomaly': round((anomalous_rets > 0).mean() * 100, 1),
            'wr_normal': round((normal_rets > 0).mean() * 100, 1),
            't_pval': round(t_pval, 4),
        }

    return results


# ============================================================
# Step 4: Run the full discovery pipeline
# ============================================================

def run_discovery():
    logger.info('Alpha Factory v4 — Self-Discovery Engine starting...')

    data = load_data()
    logger.info(f'Loaded {len(data)} coins')

    all_findings = []
    total_tests = 0

    for inst_idx, (inst, df) in enumerate(data.items()):
        if (inst_idx + 1) % 50 == 0:
            logger.info(f'Processing {inst_idx + 1}/{len(data)}...')

        # Step 1: Extract features
        features = extract_auto_features(df)

        # Step 2: Detect anomalies
        anomalies = detect_anomalies(features, df, threshold_percentile=5)

        # Step 3: Test each anomaly
        for anomaly_name, anomaly_info in anomalies.items():
            results = test_anomaly_predictive(df, anomaly_info['series'])
            total_tests += len(results)

            for fwd, metrics in results.items():
                all_findings.append({
                    'inst': inst,
                    'anomaly': anomaly_name,
                    'forward': fwd,
                    'ic': metrics['ic'],
                    'pval': metrics['pval'],
                    'n_anomaly': metrics['n_anomaly'],
                    'avg_ret_anomaly': metrics['avg_ret_anomaly'],
                    'avg_ret_normal': metrics['avg_ret_normal'],
                    'diff': metrics['diff'],
                    'wr_anomaly': metrics['wr_anomaly'],
                    'wr_normal': metrics['wr_normal'],
                    't_pval': metrics['t_pval'],
                })

    logger.info(f'Total tests: {total_tests}')

    findings_df = pd.DataFrame(all_findings) if all_findings else pd.DataFrame()

    # Filter significant
    if len(findings_df) > 0:
        sig = findings_df[(findings_df['pval'] < 0.01) & (findings_df['n_anomaly'] >= 10)]
        logger.info(f'Significant (p<0.01, N>=10): {len(sig)}')

        # Aggregate by anomaly type
        agg = sig.groupby(['anomaly', 'forward']).agg(
            coins=('inst', 'count'),
            avg_ic=('ic', 'mean'),
            max_ic=('ic', lambda x: x.abs().max()),
            avg_diff=('diff', 'mean'),
            avg_wr_anomaly=('wr_anomaly', 'mean'),
            avg_wr_normal=('wr_normal', 'mean'),
            min_pval=('pval', 'min'),
        ).reset_index()
        agg = agg.sort_values('max_ic', ascending=False)
    else:
        agg = pd.DataFrame()
        sig = pd.DataFrame()

    # Generate report
    report = generate_report(findings_df, agg, sig, len(data), total_tests)
    report_path = REPORT_DIR / f'alpha_factory_{datetime.now().strftime("%Y-%m-%d")}.md'
    report_path.write_text(report, encoding='utf-8')
    logger.info(f'Report: {report_path}')

    return findings_df, agg


def generate_report(all_findings, agg, sig, n_coins, total_tests):
    now = datetime.now()
    lines = [
        f'# Alpha Factory v4 — Self-Discovery Report',
        f'',
        f'**{now.strftime("%Y-%m-%d %H:%M")}**',
        f'',
        f'## Summary',
        f'- Coins analyzed: {n_coins}',
        f'- Total tests: {total_tests}',
        f'- Significant (p<0.01): {len(sig) if len(sig) > 0 else 0}',
        f'',
        f'## How it works',
        f'The system automatically extracted features from rolling windows,',
        f'detected anomalies (extreme values in bottom/top 5th percentile),',
        f'and tested each anomaly for predictive power.',
        f'No pre-set hypotheses — the system discovered these patterns itself.',
        f'',
    ]

    if len(agg) > 0:
        lines.append('## Top Discoveries')
        lines.append('')
        lines.append('| Anomaly | Fwd | Coins | Avg IC | Max |IC| | Avg Diff% | WR(Anom) | WR(Normal) | Min p-val |')
        lines.append('|---------|-----|-------|--------|---------|----------|----------|------------|-----------|')
        for _, r in agg.head(25).iterrows():
            lines.append(f'| {r["anomaly"]} | {r["forward"]}h | {r["coins"]:.0f} | {r["avg_ic"]:+.3f} | {r["max_ic"]:.3f} | {r["avg_diff"]:+.2f}% | {r["avg_wr_anomaly"]:.0f}% | {r["avg_wr_normal"]:.0f}% | {r["min_pval"]:.4f} |')

        lines.append('')
        lines.append('## Interpretation Guide')
        lines.append('- **IC > 0**: anomaly predicts HIGHER returns')
        lines.append('- **IC < 0**: anomaly predicts LOWER returns (mean reversion)')
        lines.append('- **Avg Diff**: how much anomaly returns differ from normal')
        lines.append('- **WR(Anom)**: win rate when anomaly occurs')
        lines.append('- **WR(Normal)**: win rate in normal conditions')
        lines.append('')

        # Group by base feature
        lines.append('## Pattern Categories')
        base_features = set()
        for _, r in agg.iterrows():
            base = r['anomaly'].rsplit('_', 1)[0]  # remove _low/_high suffix
            base_features.add(base)

        for base in sorted(base_features):
            related = agg[agg['anomaly'].str.startswith(base)]
            if len(related) > 0:
                best = related.iloc[0]
                direction = 'reverts' if best['avg_ic'] < 0 else 'continues'
                lines.append(f'- **{base}**: when extreme, price {direction} (IC={best["avg_ic"]:+.3f}, {best["coins"]:.0f} coins)')
    else:
        lines.append('## No significant discoveries today.')
        lines.append('The market may be in a quiet period, or more data is needed.')

    lines.append(f'')
    lines.append(f'*Auto-generated by Alpha Factory v4 — Self-Discovery Engine*')

    return '\n'.join(lines)


if __name__ == '__main__':
    run_discovery()
