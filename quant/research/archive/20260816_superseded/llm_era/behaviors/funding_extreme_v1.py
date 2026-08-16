"""
Funding Extreme v1 — Funding Rate极端事件深度研究
==================================================
问题: Funding极端高时，未来价格怎么走？

发现: Funding z>2时，未来24h平均涨+1.39% (t=6.28)
机制: 清算级联 — 多头杠杆过大 → 价格微跌 → 清算瀑布 → 超卖反弹
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import duckdb, sqlite3, pandas as pd, numpy as np
from scipy import stats

DB = 'D:/XNLH/data/market_data_server.duckdb'
UNIVERSE = ['BTC-USDT-SWAP','ETH-USDT-SWAP','SOL-USDT-SWAP','HYPE-USDT-SWAP','ZEC-USDT-SWAP',
            'MU-USDT-SWAP','SKHYNIX-USDT-SWAP','SNDK-USDT-SWAP','SOXL-USDT-SWAP','SPCX-USDT-SWAP','XAU-USDT-SWAP']


def load_data():
    # OHLCV
    con = duckdb.connect(DB, read_only=True)
    placeholders = ','.join([f"'{s}'" for s in UNIVERSE])
    ohlcv = con.execute(f"SELECT inst_id, ts, close, high, low, vol FROM klines WHERE bar='1H' AND inst_id IN ({placeholders}) ORDER BY inst_id, ts").fetchdf()
    ohlcv['ts'] = pd.to_datetime(ohlcv['ts'])
    con.close()

    # Funding
    conn = sqlite3.connect('D:/XNLH/data/altcoin_history.db')
    funding = pd.read_sql('SELECT inst_id, ts, rate as funding_rate FROM funding_rate', conn)
    funding['ts'] = pd.to_datetime(funding['ts'])
    oi = pd.read_sql('SELECT inst_id, ts, oi_ccy FROM open_interest', conn)
    oi['ts'] = pd.to_datetime(oi['ts'])
    conn.close()

    # 合并
    all_data = []
    for sym in UNIVERSE:
        sym_o = ohlcv[ohlcv['inst_id'] == sym].copy().sort_values('ts').reset_index(drop=True)
        if len(sym_o) < 100:
            continue
        sym_f = funding[funding['inst_id'] == sym][['ts', 'funding_rate']].copy()
        sym_i = oi[oi['inst_id'] == sym][['ts', 'oi_ccy']].copy()

        sym_data = sym_o.merge(sym_f, on='ts', how='left').merge(sym_i, on='ts', how='left')
        sym_data['funding_rate'] = sym_data['funding_rate'].ffill()
        sym_data['oi'] = sym_data['oi_ccy'].ffill()

        c = sym_data['close']
        for h in [3, 6, 12, 24, 48, 72]:
            sym_data[f'fwd_{h}h'] = c.shift(-h) / c - 1

        sym_data['funding_z'] = (sym_data['funding_rate'] - sym_data['funding_rate'].rolling(168).mean()) / (sym_data['funding_rate'].rolling(168).std() + 1e-10)
        sym_data['oi_change'] = sym_data['oi'].pct_change(24, fill_method=None)
        sym_data['vol_24h'] = c.pct_change(fill_method=None).rolling(24).std()
        sym_data['ret_6h'] = c.pct_change(6, fill_method=None)
        sym_data['ret_24h'] = c.pct_change(24, fill_method=None)

        all_data.append(sym_data)

    return pd.concat(all_data, ignore_index=True)


def main():
    print("=" * 80)
    print("FUNDING EXTREME v1 — DEEP DIVE")
    print("=" * 80)

    data = load_data()
    print(f"Data: {len(data)} rows, {data['inst_id'].nunique()} symbols")

    # Q1: 最佳阈值
    print("\n=== Q1: FUNDING Z-SCORE THRESHOLD ===")
    print(f"{'Threshold':<12} {'Fwd':>6} {'Mean':>8} {'WR':>6} {'t':>6} {'p':>8} {'N':>6}")
    print("-" * 55)
    for thresh in [1.0, 1.5, 2.0, 2.5, 3.0]:
        for fwd_col in ['fwd_6h', 'fwd_24h', 'fwd_48h']:
            extreme = data[data['funding_z'] > thresh].dropna(subset=[fwd_col])
            if len(extreme) < 20:
                continue
            mean_ret = extreme[fwd_col].mean()
            wr = (extreme[fwd_col] > 0).mean()
            t, p = stats.ttest_1samp(extreme[fwd_col], 0)
            sig = '***' if p < 0.001 else '**' if p < 0.01 else '*' if p < 0.05 else ''
            print(f"z>{thresh:<10} {fwd_col:>6} {mean_ret:>7.2%} {wr:>5.1%} {t:>6.2f} {p:>8.4f} {len(extreme):>6} {sig}")

    # Q2: 最佳持有期
    print("\n=== Q2: OPTIMAL HOLDING PERIOD (z>2) ===")
    extreme = data[data['funding_z'] > 2]
    print(f"{'Hold':>6} {'Mean':>8} {'WR':>6} {'t':>6} {'p':>8} {'N':>6}")
    print("-" * 45)
    for h in [3, 6, 12, 24, 48, 72]:
        fwd_col = f'fwd_{h}h'
        valid = extreme.dropna(subset=[fwd_col])
        if len(valid) < 20:
            continue
        mean_ret = valid[fwd_col].mean()
        wr = (valid[fwd_col] > 0).mean()
        t, p = stats.ttest_1samp(valid[fwd_col], 0)
        sig = '***' if p < 0.001 else '**' if p < 0.01 else '*' if p < 0.05 else ''
        print(f"{h:>5}h {mean_ret:>7.2%} {wr:>5.1%} {t:>6.2f} {p:>8.4f} {len(valid):>6} {sig}")

    # Q3: 每个币
    print("\n=== Q3: PER-ASSET (z>2, 24h hold) ===")
    extreme = data[data['funding_z'] > 2].dropna(subset=['fwd_24h'])
    print(f"{'Asset':<15} {'Mean':>8} {'WR':>6} {'t':>6} {'p':>8} {'N':>6}")
    print("-" * 55)
    for sym in UNIVERSE:
        sym_ext = extreme[extreme['inst_id'] == sym]
        if len(sym_ext) < 10:
            continue
        mean_ret = sym_ext['fwd_24h'].mean()
        wr = (sym_ext['fwd_24h'] > 0).mean()
        t, p = stats.ttest_1samp(sym_ext['fwd_24h'], 0)
        sig = '***' if p < 0.001 else '**' if p < 0.01 else '*' if p < 0.05 else ''
        print(f"{sym.replace('-USDT-SWAP',''):<15} {mean_ret:>7.2%} {wr:>5.1%} {t:>6.2f} {p:>8.4f} {len(sym_ext):>6} {sig}")

    # Q4: 年度稳定性
    print("\n=== Q4: YEARLY STABILITY (z>2, 24h hold) ===")
    extreme = data[data['funding_z'] > 2].dropna(subset=['fwd_24h', 'ts'])
    extreme['year'] = extreme['ts'].dt.year
    print(f"{'Year':<6} {'Mean':>8} {'WR':>6} {'t':>6} {'p':>8} {'N':>6}")
    print("-" * 45)
    for yr in sorted(extreme['year'].unique()):
        yr_data = extreme[extreme['year'] == yr]
        if len(yr_data) < 10:
            continue
        mean_ret = yr_data['fwd_24h'].mean()
        wr = (yr_data['fwd_24h'] > 0).mean()
        t, p = stats.ttest_1samp(yr_data['fwd_24h'], 0)
        sig = '***' if p < 0.001 else '**' if p < 0.01 else '*' if p < 0.05 else ''
        print(f"{yr:<6} {mean_ret:>7.2%} {wr:>5.1%} {t:>6.2f} {p:>8.4f} {len(yr_data):>6} {sig}")

    # Q5: 成本
    print("\n=== Q5: COST SENSITIVITY (z>2, 24h hold) ===")
    extreme = data[data['funding_z'] > 2].dropna(subset=['fwd_24h'])
    mean_ret = extreme['fwd_24h'].mean()
    for cost_bps in [5, 7, 10, 15, 20]:
        cost = cost_bps / 10000 * 2
        net = mean_ret - cost
        print(f"{cost_bps}bps: Gross={mean_ret:.2%} Cost={cost:.2%} Net={net:.2%} {'OK' if net > 0 else 'FAIL'}")

    # Q6: Funding极端 + OI变化
    print("\n=== Q6: FUNDING EXTREME + OI CHANGE ===")
    cond1 = data[(data['funding_z'] > 2) & (data['oi_change'] < -0.05)]
    cond2 = data[(data['funding_z'] > 2) & (data['oi_change'] >= -0.05)]
    for label, cond in [('Funding极端+OI减>5%', cond1), ('Funding极端+OI不减', cond2)]:
        valid = cond.dropna(subset=['fwd_24h'])
        if len(valid) < 10:
            continue
        mean_ret = valid['fwd_24h'].mean()
        wr = (valid['fwd_24h'] > 0).mean()
        t, p = stats.ttest_1samp(valid['fwd_24h'], 0)
        sig = '***' if p < 0.001 else '**' if p < 0.01 else '*' if p < 0.05 else ''
        print(f"{label:<25} Mean={mean_ret:>7.2%} WR={wr:>5.1%} t={t:>6.2f} p={p:>8.4f} N={len(valid):>6} {sig}")

    # Q7: 负Funding极端 (空头拥挤)
    print("\n=== Q7: NEGATIVE FUNDING EXTREME (z<-2) ===")
    neg_extreme = data[data['funding_z'] < -2].dropna(subset=['fwd_24h'])
    if len(neg_extreme) > 20:
        mean_ret = neg_extreme['fwd_24h'].mean()
        wr = (neg_extreme['fwd_24h'] > 0).mean()
        t, p = stats.ttest_1samp(neg_extreme['fwd_24h'], 0)
        sig = '***' if p < 0.001 else '**' if p < 0.01 else '*' if p < 0.05 else ''
        print(f"z<-2: Mean={mean_ret:>7.2%} WR={wr:>5.1%} t={t:>6.2f} p={p:>8.4f} N={len(neg_extreme):>6} {sig}")

    print("\n" + "=" * 80)
    print("DONE")


if __name__ == '__main__':
    main()
