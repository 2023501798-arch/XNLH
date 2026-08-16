"""
盘口特征 IC 测试

等服务器积累 7 天数据后运行:
  1. 从 DuckDB 读取 orderbook_snapshots
  2. 计算盘口特征
  3. 拉取同期 1h K 线
  4. 测试盘口特征 → 未来价格变化的 IC

用法:
    cd D:/XNLH/quant
    python research/tests/test_orderbook.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
sys.path.insert(0, 'D:/XNLH/quant/data')

import duckdb
import pandas as pd
import numpy as np
from scipy import stats
from research.features.orderbook import compute_all

DB_PATH = 'D:/XNLH/data/market_data.duckdb'

def load_orderbook():
    """加载盘口快照"""
    con = duckdb.connect(DB_PATH, read_only=True)
    try:
        df = con.execute("SELECT * FROM orderbook_snapshots ORDER BY timestamp").fetchdf()
    except:
        print("No orderbook_snapshots table found. Run fetch_orderbook.py first.")
        return None
    con.close()
    if df.empty:
        return None
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    df = df.set_index('timestamp')
    return df


def load_btc_1h():
    """加载 BTC 1h K线"""
    con = duckdb.connect(DB_PATH, read_only=True)
    df = con.execute("SELECT ts, close FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='1H' ORDER BY ts").fetchdf()
    con.close()
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    return df


def main():
    print('=' * 65)
    print('  Order Book Feature IC Test')
    print('=' * 65)

    # 加载盘口数据
    ob = load_orderbook()
    if ob is None or len(ob) < 50:
        print(f'  Not enough data: {len(ob) if ob is not None else 0} snapshots')
        print('  Need at least 50 snapshots (run fetch_orderbook.py for ~4 hours)')
        return

    print(f'  Orderbook: {len(ob)} snapshots, {ob.index[0]} ~ {ob.index[-1]}')

    # 计算盘口特征
    features = compute_all(ob)
    print(f'  Features: {len(features.columns)}')

    # 加载 BTC 1h (用于计算 forward returns)
    btc = load_btc_1h()
    print(f'  BTC 1h: {len(btc)} bars')

    # 对齐: 盘口快照时间 → 最近的 1h close
    # 每个盘口快照对应的 forward return = 下一根 1h bar 的收益
    aligned = features.copy()
    aligned['btc_close'] = btc['close'].reindex(aligned.index, method='ffill')
    aligned['fwd_1h'] = aligned['btc_close'].pct_change(1).shift(-1)
    aligned['fwd_4h'] = aligned['btc_close'].pct_change(4).shift(-4)

    valid = aligned.dropna()
    if len(valid) < 30:
        print(f'  Not enough aligned data: {len(valid)}')
        return

    # IC 测试
    print()
    print(f'  {"Feature":<25} {"Fwd1h":>8} {"Fwd4h":>8} {"N":>6}')
    print(f'  {"-"*50}')

    results = []
    for fname in features.columns:
        feat = valid[fname]
        if feat.std() < 1e-10:
            continue

        for fwd_name in ['fwd_1h', 'fwd_4h']:
            fwd = valid[fwd_name]
            ic, p = stats.spearmanr(feat, fwd)
            if np.isnan(ic):
                continue
            results.append({
                'feature': fname,
                'fwd': fwd_name,
                'ic': ic,
                'p': p,
                'n': len(valid),
            })

    # 按 forward period 分组输出
    for fwd_name in ['fwd_1h', 'fwd_4h']:
        print(f'\n  -> {fwd_name}:')
        fwd_results = [r for r in results if r['fwd'] == fwd_name]
        fwd_results.sort(key=lambda x: abs(x['ic']), reverse=True)
        for r in fwd_results:
            sig = '*' if r['p'] < 0.05 else ''
            print(f'    {r["feature"]:<25} {r["ic"]:>+8.4f} {r["p"]:>8.4f}{sig} {r["n"]:>6}')

    # 条件分析
    print()
    print('  Conditional analysis:')

    # 买压 + 跌后反弹?
    if 'imbalance_chg_3' in valid.columns and 'fwd_1h' in valid.columns:
        high_buy_pressure = valid['imbalance_chg_3'] > valid['imbalance_chg_3'].quantile(0.8)
        subset = valid.loc[high_buy_pressure, 'fwd_1h'].dropna() * 100
        if len(subset) > 5:
            arr = subset.values
            t, p = stats.ttest_1samp(arr, 0)
            sig = '*' if p < 0.05 else ''
            print(f'  High buy pressure -> fwd 1h: E={arr.mean():+.3f}% WR={(arr>0).mean()*100:.0f}% N={len(arr)} p={p:.3f}{sig}')

    print()
    print('=' * 65)
    print('Done.')


if __name__ == '__main__':
    main()
