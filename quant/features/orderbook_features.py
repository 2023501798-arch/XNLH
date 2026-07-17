"""
Orderbook Feature Engineering + IC Test
========================================
从盘口快照提取微观结构特征，测试IC。

数据源: 服务器 orderbook.db (10秒间隔)
目标: 找到能预测未来价格的盘口特征

用法:
    python features/orderbook_features.py --scan       # 全量IC扫描
    python features/orderbook_features.py --feature imbalance  # 单特征详情
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np
from scipy import stats
from datetime import datetime
from pathlib import Path

DB_SERVER = '/opt/xnlh/data/orderbook.db'  # via SSH
DB_LOCAL = 'D:/XNLH/data/market_data_server.duckdb'
REPORT_PATH = Path('D:/XNLH/quant/features/ORDERBOOK_IC_REPORT.md')


def load_data(symbol='BTC/USDT:USDT', db_path=None):
    """Load orderbook snapshots."""
    if db_path is None:
        db_path = DB_LOCAL
    import duckdb
    con = duckdb.connect(db_path, read_only=True)
    df = con.execute(
        f"SELECT * FROM ob_snapshots WHERE symbol='{symbol}' ORDER BY timestamp"
    ).fetchdf()
    con.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    return df


def compute_orderbook_features(df):
    """Compute microstructure features from orderbook snapshots."""
    feat = pd.DataFrame(index=df.index)

    # === Static features ===
    feat['imbalance'] = df['imbalance']
    feat['spread'] = df['spread']
    feat['buy_ratio'] = df['buy_ratio']
    feat['depth_bid'] = df['bid_wall_20']
    feat['depth_ask'] = df['ask_wall_20']
    feat['depth_ratio'] = df['bid_wall_20'] / (df['ask_wall_20'] + 1e-10)
    feat['depth_total'] = df['bid_wall_20'] + df['ask_wall_20']
    feat['mid_price'] = (df['bid'] + df['ask']) / 2
    feat['spread_bps'] = df['spread'] / (feat['mid_price'] + 1e-10) * 10000

    # === Delta features (change speed) ===
    for w in [1, 3, 6, 12]:
        feat['imb_chg_' + str(w)] = df['imbalance'].diff(w)
        feat['depth_chg_' + str(w)] = feat['depth_total'].diff(w)
        feat['buy_chg_' + str(w)] = df['buy_ratio'].diff(w)

    feat['imb_ema3'] = df['imbalance'].ewm(span=3).mean()
    feat['imb_ema6'] = df['imbalance'].ewm(span=6).mean()
    feat['imb_z'] = (df['imbalance'] - df['imbalance'].rolling(30).mean()) / (df['imbalance'].rolling(30).std() + 1e-10)

    feat['spread_chg'] = df['spread'].diff(1)
    feat['depth_chg_ratio'] = feat['depth_bid'].diff(1) / (feat['depth_ask'].diff(1) + 1e-10)

    # === Event features ===
    feat['spread_expand'] = (df['spread'] / df['spread'].rolling(30).mean() > 2.0).astype(int)
    feat['spread_squeeze'] = (df['spread'] / df['spread'].rolling(30).mean() < 0.5).astype(int)
    feat['depth_vanish_bid'] = (feat['depth_bid'] / feat['depth_bid'].rolling(30).mean() < 0.5).astype(int)
    feat['depth_vanish_ask'] = (feat['depth_ask'] / feat['depth_ask'].rolling(30).mean() < 0.5).astype(int)
    feat['depth_surge_bid'] = (feat['depth_bid'] / feat['depth_bid'].rolling(30).mean() > 2.0).astype(int)
    feat['depth_surge_ask'] = (feat['depth_ask'] / feat['depth_ask'].rolling(30).mean() > 2.0).astype(int)
    feat['imb_flip'] = ((df['imbalance'] > 0.3) & (df['imbalance'].shift(1) < -0.3) |
                        (df['imbalance'] < -0.3) & (df['imbalance'].shift(1) > 0.3)).astype(int)
    feat['extreme_buy'] = (df['buy_ratio'] > 0.7).astype(int)
    feat['extreme_sell'] = (df['buy_ratio'] < 0.3).astype(int)

    # === Persistence features ===
    feat['imb_streak'] = np.sign(df['imbalance']).rolling(10).sum()
    feat['imb_persist5'] = np.sign(df['imbalance']).rolling(5).mean()

    # === Cross-window ===
    feat['imb_ema_diff'] = feat['imb_ema3'] - feat['imb_ema6']
    feat['depth_build_bid'] = (feat['depth_bid'].diff(1) > 0).rolling(5).sum()
    feat['depth_build_ask'] = (feat['depth_ask'].diff(1) > 0).rolling(5).sum()

    return feat


def calc_ic(features, forward_returns):
    """Calculate IC for all features against forward returns."""
    results = []
    aligned = pd.DataFrame({'fwd': forward_returns}).join(features)
    aligned = aligned.dropna()

    for col in features.columns:
        if aligned[col].std() == 0:
            continue
        valid = aligned[[col, 'fwd']].dropna()
        if len(valid) < 20:
            continue
        ic, pval = stats.spearmanr(valid[col], valid['fwd'])
        if np.isnan(ic):
            continue

        # Directional spread
        median = valid[col].median()
        high_ret = valid.loc[valid[col] > median, 'fwd'].mean()
        low_ret = valid.loc[valid[col] <= median, 'fwd'].mean()
        spread = high_ret - low_ret

        results.append({
            'feature': col,
            'ic': round(ic, 4),
            'pval': round(pval, 4),
            'spread': round(spread * 100, 4),
            'n': len(valid),
        })

    return pd.DataFrame(results).sort_values('ic', key=abs, ascending=False)


def run_scan(symbol='BTC/USDT:USDT', db_path=None):
    """Full IC scan for orderbook features."""
    print('=' * 60)
    print('  Orderbook Feature IC Scan')
    print(f'  Symbol: {symbol}')
    print('=' * 60)

    df = load_data(symbol, db_path)
    print(f'  Rows: {len(df)}, Range: {df["timestamp"].min()} -> {df["timestamp"].max()}')

    # Compute features
    feat = compute_orderbook_features(df)
    print(f'  Features: {len(feat.columns)}')

    # Forward returns (10s, 30s, 1min, 5min, 15min)
    # 10s = 1 row, 30s = 3 rows, 1min = 6 rows, 5min = 30 rows, 15min = 90 rows
    horizons = {
        '10s': 1, '30s': 3, '1min': 6, '5min': 30, '15min': 90,
    }

    for label, fwd_rows in horizons.items():
        fwd_ret = df['last_price'].pct_change(fwd_rows).shift(-fwd_rows)

        print(f'\n  --- Horizon: {label} ({fwd_rows} rows ahead) ---')
        ic_df = calc_ic(feat, fwd_ret)

        if len(ic_df) == 0:
            print('  No valid features')
            continue

        print(f'  {"Feature":<25} {"IC":>8} {"pval":>8} {"Spread%":>8} {"N":>6}')
        print(f'  {"-"*58}')
        for _, r in ic_df.head(15).iterrows():
            sig = '***' if r['pval'] < 0.01 else '**' if r['pval'] < 0.05 else '*' if r['pval'] < 0.1 else ''
            print(f'  {r["feature"]:<25} {r["ic"]:>+7.4f} {r["pval"]:>7.4f} {r["spread"]:>+7.3f}% {r["n"]:>6} {sig}')

    # Generate report
    generate_report(feat, df, symbol, horizons)
    print(f'\n  Report: {REPORT_PATH}')


def generate_report(feat, df, symbol, horizons):
    now = datetime.now()
    lines = [
        '# Orderbook Feature IC Report',
        '',
        f'**{now.strftime("%Y-%m-%d %H:%M")}**',
        f'Symbol: {symbol} | Rows: {len(df)}',
        '',
    ]

    for label, fwd_rows in horizons.items():
        fwd_ret = df['last_price'].pct_change(fwd_rows).shift(-fwd_rows)
        ic_df = calc_ic(feat, fwd_ret)

        lines.append(f'## Horizon: {label}')
        lines.append('')
        lines.append('| Feature | IC | p-value | Spread% | N |')
        lines.append('|---------|-----|---------|---------|---|')
        for _, r in ic_df.head(15).iterrows():
            sig = '***' if r['pval'] < 0.01 else '**' if r['pval'] < 0.05 else ''
            lines.append(f'| {r["feature"]} | {r["ic"]:+.4f} | {r["pval"]:.4f} {sig} | {r["spread"]:+.3f}% | {r["n"]} |')
        lines.append('')

    lines.append('*Auto-generated by Orderbook Feature IC Scanner*')
    REPORT_PATH.write_text('\n'.join(lines), encoding='utf-8')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--scan', action='store_true')
    parser.add_argument('--symbol', default='BTC/USDT:USDT')
    parser.add_argument('--db', default=None, help='Database path')
    args = parser.parse_args()

    if args.scan:
        run_scan(args.symbol, args.db)
    else:
        parser.print_help()
