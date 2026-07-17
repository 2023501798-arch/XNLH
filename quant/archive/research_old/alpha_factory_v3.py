"""
Alpha Factory v3 — 自动发现 + 自动生成假设 + 自动验证
======================================================
不再是预设假设，而是：
1. 观察市场数据，发现异常模式
2. 自动生成假设（"这个模式能预测价格吗？"）
3. 自动验证（IC + 回测）
4. 报告发现

数据源: full_market.db (309个币, 6个月1H数据)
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
# Step 1: 观察 — 从数据中提取"事件"
# ============================================================

def detect_events(df):
    """
    从单个币的K线中检测各种市场事件。
    返回: {event_name: Series of timestamps when event occurred}
    """
    close = df['close']; ret = close.pct_change()
    vol = df['vol']; high = df['high']; low = df['low']
    vol_ma = vol.rolling(20).mean(); vol_ratio = vol / vol_ma
    range_bar = high - low; range_ma = range_bar.rolling(20).mean()
    ema20 = close.ewm(span=20).mean()
    ema50 = close.ewm(span=50).mean()
    N = len(df)

    events = {}

    # 1. Volume spike (>2x avg) without big price move (<1%)
    # Hypothesis: smart money accumulating before move
    e = pd.Series(0, index=df.index, dtype=int)
    for i in range(21, N):
        if vol_ratio.iloc[i] > 2.0 and abs(ret.iloc[i]) < 0.01:
            e.iloc[i] = 1
    events['vol_spike_flat'] = e

    # 2. N consecutive same-direction bars (streak)
    for streak_len in [4, 5, 6]:
        e = pd.Series(0, index=df.index, dtype=int)
        for i in range(streak_len, N):
            if all(ret.iloc[i-j] > 0 for j in range(streak_len)):
                e.iloc[i] = 1
            elif all(ret.iloc[i-j] < 0 for j in range(streak_len)):
                e.iloc[i] = -1
        events[f'streak_{streak_len}'] = e

    # 3. Range contraction (tight bars)
    e = pd.Series(0, index=df.index, dtype=int)
    for i in range(21, N):
        tight = sum(1 for j in range(3) if range_bar.iloc[i-j] < range_ma.iloc[i-j] * 0.6)
        if tight >= 3:
            e.iloc[i] = 1
    events['range_contraction'] = e

    # 4. Gap up/down (open vs prev close)
    e = pd.Series(0, index=df.index, dtype=int)
    for i in range(1, N):
        gap = df['open'].iloc[i] / close.iloc[i-1] - 1
        if gap > 0.02:
            e.iloc[i] = 1
        elif gap < -0.02:
            e.iloc[i] = -1
    events['gap'] = e

    # 5. Volume trend (increasing over 6 bars)
    e = pd.Series(0, index=df.index, dtype=int)
    for i in range(7, N):
        vol_trend = vol_ratio.iloc[i] - vol_ratio.iloc[i-6]
        if vol_trend > 1.0:
            e.iloc[i] = 1
    events['vol_increasing'] = e

    # 6. Price vs EMA extremes
    e = pd.Series(0, index=df.index, dtype=int)
    for i in range(51, N):
        gap20 = close.iloc[i] / ema20.iloc[i] - 1
        gap50 = close.iloc[i] / ema50.iloc[i] - 1
        if gap20 > 0.08:
            e.iloc[i] = 1  # far above EMA20
        elif gap20 < -0.08:
            e.iloc[i] = -1  # far below EMA20
    events['ema_extreme'] = e

    # 7. RSI extreme
    delta = close.diff()
    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / (loss + 1e-10)
    rsi = 100 - (100 / (1 + rs))
    e = pd.Series(0, index=df.index, dtype=int)
    for i in range(15, N):
        if rsi.iloc[i] > 80:
            e.iloc[i] = 1
        elif rsi.iloc[i] < 20:
            e.iloc[i] = -1
    events['rsi_extreme'] = e

    # 8. Big candle (body > 3% of price)
    e = pd.Series(0, index=df.index, dtype=int)
    for i in range(1, N):
        body = abs(close.iloc[i] - df['open'].iloc[i]) / close.iloc[i]
        if body > 0.03:
            e.iloc[i] = 1 if close.iloc[i] > df['open'].iloc[i] else -1
    events['big_candle'] = e

    # 9. Volume climax (>3x avg + big move)
    e = pd.Series(0, index=df.index, dtype=int)
    for i in range(21, N):
        if vol_ratio.iloc[i] > 3.0 and abs(ret.iloc[i]) > 0.03:
            e.iloc[i] = 1 if ret.iloc[i] > 0 else -1
    events['vol_climax'] = e

    # 10. Reversal bar (long wick against trend)
    e = pd.Series(0, index=df.index, dtype=int)
    for i in range(2, N):
        body = abs(close.iloc[i] - df['open'].iloc[i])
        upper = high.iloc[i] - max(close.iloc[i], df['open'].iloc[i])
        lower = min(close.iloc[i], df['open'].iloc[i]) - low.iloc[i]
        if body > 0 and ret.iloc[i-1] < -0.02:
            if lower > body * 2 and close.iloc[i] > df['open'].iloc[i]:
                e.iloc[i] = 1  # hammer after drop
        elif body > 0 and ret.iloc[i-1] > 0.02:
            if upper > body * 2 and close.iloc[i] < df['open'].iloc[i]:
                e.iloc[i] = -1  # shooting star after rally
    events['reversal_bar'] = e

    # 11. Correlation break (price diverges from moving average trend)
    e = pd.Series(0, index=df.index, dtype=int)
    for i in range(25, N):
        ma_slope = (ema20.iloc[i] - ema20.iloc[i-5]) / ema20.iloc[i-5]
        price_slope = (close.iloc[i] - close.iloc[i-5]) / close.iloc[i-5]
        divergence = price_slope - ma_slope
        if divergence > 0.05:
            e.iloc[i] = 1  # price running ahead of MA
        elif divergence < -0.05:
            e.iloc[i] = -1  # price falling faster than MA
    events['ma_divergence'] = e

    return events


# ============================================================
# Step 2: 生成假设 — 对每个事件，测试它能否预测未来收益
# ============================================================

def test_hypothesis(df, event_series, forward_bars_list=[6, 12, 24, 48]):
    """
    测试一个事件是否能预测未来收益。
    返回: {fwd: {ic, pval, n, avg_ret, wr}}
    """
    close = df['close']
    results = {}

    for fwd in forward_bars_list:
        future_ret = close.pct_change(fwd).shift(-fwd)

        # Align both series and drop NaN
        aligned = pd.DataFrame({'event': event_series, 'ret': future_ret}).dropna()
        if len(aligned) < 10:
            continue

        event_mask = aligned['event'] != 0
        if event_mask.sum() < 5:
            continue

        pos_mask = aligned['event'] > 0
        neg_mask = aligned['event'] < 0

        if pos_mask.sum() >= 5:
            subset = aligned[pos_mask]
            ic, pval = stats.spearmanr(subset['event'], subset['ret'])
            if np.isnan(ic):
                ic, pval = 0, 1
            results[f'{fwd}_pos'] = {
                'ic': round(ic, 4), 'pval': round(pval, 4),
                'n': len(subset),
                'avg_ret': round(subset['ret'].mean() * 100, 4),
                'wr': round((subset['ret'] > 0).mean() * 100, 1),
            }

        if neg_mask.sum() >= 5:
            subset = aligned[neg_mask]
            ic, pval = stats.spearmanr(subset['event'], subset['ret'])
            if np.isnan(ic):
                ic, pval = 0, 1
            results[f'{fwd}_neg'] = {
                'ic': round(ic, 4), 'pval': round(pval, 4),
                'n': len(subset),
                'avg_ret': round(subset['ret'].mean() * 100, 4),
                'wr': round((subset['ret'] > 0).mean() * 100, 1),
            }

        subset = aligned[event_mask]
        if len(subset) >= 5:
            ic, pval = stats.spearmanr(subset['event'], subset['ret'])
            if np.isnan(ic):
                ic, pval = 0, 1
            results[f'{fwd}_all'] = {
                'ic': round(ic, 4), 'pval': round(pval, 4),
                'n': len(subset),
                'avg_ret': round(subset['ret'].mean() * 100, 4),
                'wr': round((subset['ret'] > 0).mean() * 100, 1),
            }

    return results


# ============================================================
# Step 3: 运行全量扫描
# ============================================================

def run_factory():
    logger.info('Alpha Factory v3 starting...')

    data = load_data()
    logger.info(f'Loaded {len(data)} coins')

    # Collect all findings
    findings = []

    for inst, df in data.items():
        events = detect_events(df)

        for event_name, event_series in events.items():
            if event_series.abs().sum() == 0:
                continue

            results = test_hypothesis(df, event_series)

            for test_name, metrics in results.items():
                fwd, direction = test_name.split('_')
                findings.append({
                    'inst': inst,
                    'event': event_name,
                    'direction': direction,
                    'forward': int(fwd),
                    'ic': metrics['ic'],
                    'pval': metrics['pval'],
                    'n': metrics['n'],
                    'avg_ret': metrics['avg_ret'],
                    'wr': metrics['wr'],
                })

    df_findings = pd.DataFrame(findings)
    logger.info(f'Total tests: {len(df_findings)}')

    # Filter significant findings
    sig = df_findings[(df_findings['pval'] < 0.05) & (df_findings['n'] >= 10)]
    logger.info(f'Significant (p<0.05, N>=10): {len(sig)}')

    # Group by event+direction+forward, aggregate across coins
    if len(sig) > 0:
        agg = sig.groupby(['event', 'direction', 'forward']).agg(
            coins=('inst', 'count'),
            avg_ic=('ic', 'mean'),
            max_ic=('ic', lambda x: x.abs().max()),
            avg_ret=('avg_ret', 'mean'),
            avg_wr=('wr', 'mean'),
            min_pval=('pval', 'min'),
        ).reset_index()
        agg = agg.sort_values('max_ic', ascending=False)
    else:
        agg = pd.DataFrame()

    # Generate report
    report = generate_report(df_findings, agg, len(data))
    report_path = REPORT_DIR / f'alpha_factory_{datetime.now().strftime("%Y-%m-%d")}.md'
    report_path.write_text(report, encoding='utf-8')
    logger.info(f'Report: {report_path}')

    return df_findings, agg


def generate_report(all_findings, agg, n_coins):
    now = datetime.now()
    lines = [
        f'# Alpha Factory Report — {now.strftime("%Y-%m-%d %H:%M")}',
        f'',
        f'## Summary',
        f'- Coins analyzed: {n_coins}',
        f'- Total tests: {len(all_findings)}',
        f'- Significant (p<0.05): {len(all_findings[all_findings["pval"] < 0.05]) if len(all_findings) > 0 else 0}',
        f'',
    ]

    if len(agg) > 0:
        lines.append('## Top Discoveries (aggregated across coins)')
        lines.append('')
        lines.append('| Event | Dir | Fwd | Coins | Avg IC | Max |IC| | Avg Ret% | Avg WR% | Min p-val |')
        lines.append('|-------|-----|-----|-------|--------|---------|---------|---------|-----------|')
        for _, r in agg.head(20).iterrows():
            lines.append(f'| {r["event"]} | {r["direction"]} | {r["forward"]}h | {r["coins"]:.0f} | {r["avg_ic"]:+.3f} | {r["max_ic"]:.3f} | {r["avg_ret"]:+.2f}% | {r["avg_wr"]:.0f}% | {r["min_pval"]:.4f} |')

        lines.append('')
        lines.append('## Per-Event Detail')
        for event_name in agg['event'].unique()[:10]:
            event_data = agg[agg['event'] == event_name]
            lines.append(f'')
            lines.append(f'### {event_name}')
            for _, r in event_data.iterrows():
                lines.append(f'- {r["direction"]} {r["forward"]}h: IC={r["avg_ic"]:+.3f}, {r["coins"]:.0f} coins, avg_ret={r["avg_ret"]:+.2f}%, WR={r["avg_wr"]:.0f}%')
    else:
        lines.append('## No significant discoveries today.')
        lines.append('')
        lines.append('Market may be quiet, or patterns need more data to confirm.')

    lines.append(f'')
    lines.append(f'*Generated: {now.strftime("%Y-%m-%d %H:%M")}*')

    return '\n'.join(lines)


if __name__ == '__main__':
    run_factory()
