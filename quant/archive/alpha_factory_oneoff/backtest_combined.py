"""
Backtest Combined Signal
========================
回测去相关因子组合策略。

规则:
- 每24小时调仓一次
- 做多信号最强的前N个币
- 做空信号最弱的前N个币
- 交易成本 7 bps
- 杠杆 1x

用法:
    python research/alpha_factory/backtest_combined.py
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import duckdb, pandas as pd, numpy as np
from scipy import stats

DB = 'D:/XNLH/data/market_data_server.duckdb'
UNIVERSE = ['BTC-USDT-SWAP','ETH-USDT-SWAP','SOL-USDT-SWAP','HYPE-USDT-SWAP','ZEC-USDT-SWAP',
            'MU-USDT-SWAP','SKHYNIX-USDT-SWAP','SNDK-USDT-SWAP','SOXL-USDT-SWAP','SPCX-USDT-SWAP','XAU-USDT-SWAP']

# 去相关因子
FACTORS = {
    'vol_48': (lambda g: g['vol_48'], +0.0432),
    'ema50_dist': (lambda g: g['ema50_dist'], +0.0337),
    'green_48': (lambda g: g['green_48'], +0.0321),
    'ret_24': (lambda g: g['ret_24'], -0.0302),
    'vratio_12': (lambda g: g['vratio_12'], +0.0274),
    'range_pos_50': (lambda g: g['range_pos_50'], -0.0204),
    'vol_z': (lambda g: g['vol_z'], +0.0204),
}


def load_data():
    con = duckdb.connect(DB, read_only=True)
    placeholders = ','.join([f"'{s}'" for s in UNIVERSE])
    df = con.execute(f"""
        SELECT inst_id, ts, open, high, low, close, vol FROM klines
        WHERE bar='1H' AND inst_id IN ({placeholders}) ORDER BY inst_id, ts
    """).fetchdf()
    con.close()
    df['ts'] = pd.to_datetime(df['ts'])
    counts = df.groupby('inst_id').size()
    valid = counts[counts >= 500].index
    df = df[df['inst_id'].isin(valid)].copy()
    symbols = [s for s in UNIVERSE if s in valid]
    return df, symbols


def compute_features(df, symbols):
    parts = []
    for sym in symbols:
        g = df[df['inst_id'] == sym].sort_values('ts').reset_index(drop=True)
        c = g['close']; h = g['high']; lo = g['low']; v = g['vol']; o = g['open']
        ret = c.pct_change(fill_method=None)
        tr = pd.concat([h-lo, (h-c.shift(1)).abs(), (lo-c.shift(1)).abs()], axis=1).max(axis=1)
        for w in [3,6,12,24,48]:
            g[f'vol_{w}'] = ret.rolling(w).std()
            g[f'vratio_{w}'] = v/(v.rolling(w).mean()+1e-10)
            g[f'green_{w}'] = (ret>0).rolling(w).mean()
            g[f'range_ratio_{w}'] = tr/(tr.rolling(w).mean()+1e-10)
        g['ema50_dist'] = c/c.ewm(span=50).mean()-1
        g['vol_z'] = (v-v.rolling(48).mean())/(v.rolling(48).std()+1e-10)
        g['range_pos_50'] = (c-lo.rolling(50).min())/(h.rolling(50).max()-lo.rolling(50).min()+1e-10)
        g['ret_24'] = c.pct_change(24, fill_method=None)
        g['fwd_1'] = c.shift(-1)/c-1  # 1小时forward return (用于回测)
        parts.append(g)
    return pd.concat(parts, ignore_index=True)


def compute_signal(data, symbols):
    """计算组合信号。"""
    all_data = []
    for sym in symbols:
        g = data[data['inst_id'] == sym].copy()

        combined = pd.Series(0.0, index=g.index)
        total_weight = 0
        for fname, (fn, ic) in FACTORS.items():
            try:
                vals = fn(g)
                mean = vals.rolling(48).mean()
                std = vals.rolling(48).std()
                z = (vals - mean) / (std + 1e-10)
                weight = abs(ic)
                sign = 1 if ic > 0 else -1
                combined += z.fillna(0) * weight * sign
                total_weight += weight
            except:
                pass

        if total_weight > 0:
            combined /= total_weight

        g['signal'] = combined
        all_data.append(g)

    return pd.concat(all_data, ignore_index=True)


def backtest(data, symbols, cost_bps=7, top_n=3, hold_hours=24):
    """
    回测策略。

    规则:
    - 每 hold_hours 小时调仓
    - 做多 signal 最强的 top_n 个币
    - 等权分配
    - 交易成本 cost_bps
    """
    cost = cost_bps / 10000  # 单边

    # 获取所有时间戳
    timestamps = sorted(data['ts'].unique())

    # 每 hold_hours 小时调仓
    rebal_ts = timestamps[::hold_hours]

    portfolio_returns = []
    positions_log = []

    for i, ts in enumerate(rebal_ts[:-1]):  # 最后一个不调仓
        # 当前时刻的信号
        current = data[data['ts'] == ts][['inst_id', 'signal', 'close']].copy()
        if len(current) < top_n * 2:
            continue

        # 排名
        current = current.sort_values('signal', ascending=False)

        # 做多前 top_n 个
        long_coins = current.head(top_n)['inst_id'].tolist()

        # 计算持有期收益
        next_ts = rebal_ts[i + 1] if i + 1 < len(rebal_ts) else timestamps[-1]
        next_data = data[data['ts'] == next_ts][['inst_id', 'close']].copy()

        for coin in long_coins:
            curr_price = current[current['inst_id'] == coin]['close'].values
            next_price = next_data[next_data['inst_id'] == coin]['close'].values

            if len(curr_price) > 0 and len(next_price) > 0:
                ret = (next_price[0] / curr_price[0]) - 1
                # 扣除交易成本（开仓+平仓）
                net_ret = ret - cost * 2
                portfolio_returns.append({
                    'ts': ts,
                    'coin': coin,
                    'ret': ret,
                    'net_ret': net_ret,
                    'signal': current[current['inst_id'] == coin]['signal'].values[0],
                })

    return pd.DataFrame(portfolio_returns)


def analyze_results(trades_df, label):
    """分析回测结果。"""
    if len(trades_df) == 0:
        print(f"  {label}: No trades")
        return

    # 按时间聚合（等权组合）
    portfolio = trades_df.groupby('ts')['net_ret'].mean()

    # 基本统计
    total_ret = (1 + portfolio).prod() - 1
    n_periods = len(portfolio)
    n_hours = n_periods * 24  # 每个period是24小时
    n_years = n_hours / (365.25 * 24)
    annual_ret = (1 + total_ret) ** (1 / max(n_years, 0.01)) - 1 if n_years > 0 else 0

    # 夏普率
    if portfolio.std() > 0:
        sharpe = portfolio.mean() / portfolio.std() * np.sqrt(365.25)  # 年化
    else:
        sharpe = 0

    # 最大回撤
    cum = (1 + portfolio).cumprod()
    peak = cum.cummax()
    dd = (cum - peak) / peak
    mdd = dd.min()

    # 胜率
    win_rate = (portfolio > 0).mean()

    # t检验
    t, p = stats.ttest_1samp(portfolio, 0)

    print(f"\n  === {label} ===")
    print(f"  Trades: {len(trades_df)}")
    print(f"  Periods: {n_periods}")
    print(f"  Total Return: {total_ret:+.2%}")
    print(f"  Annual Return: {annual_ret:+.2%}")
    print(f"  Sharpe: {sharpe:.2f}")
    print(f"  Max Drawdown: {mdd:.2%}")
    print(f"  Win Rate: {win_rate:.1%}")
    print(f"  t-stat: {t:.2f} p={p:.4f}")

    # 年度分析
    print(f"\n  Yearly:")
    yearly = portfolio.groupby(portfolio.index.year)
    for yr, yr_ret in yearly:
        if len(yr_ret) < 5:
            continue
        yr_total = (1 + yr_ret).prod() - 1
        yr_sharpe = yr_ret.mean() / (yr_ret.std() + 1e-10) * np.sqrt(365.25)
        yr_wr = (yr_ret > 0).mean()
        print(f"    {yr}: Return={yr_total:+.2%} Sharpe={yr_sharpe:.2f} WR={yr_wr:.1%}")

    # 月度分析
    print(f"\n  Monthly Returns:")
    monthly = portfolio.groupby(portfolio.index.to_period('M'))
    for period, m_ret in monthly:
        m_total = (1 + m_ret).prod() - 1
        print(f"    {period}: {m_total:+.2%}")

    return {
        'total_return': total_ret,
        'annual_return': annual_ret,
        'sharpe': sharpe,
        'mdd': mdd,
        'win_rate': win_rate,
    }


def main():
    print("=" * 80)
    print("BACKTEST — Combined Signal Strategy")
    print("=" * 80)

    # 加载数据
    print("\n[1] Loading data...", flush=True)
    df, symbols = load_data()
    print(f"    {len(df)} rows, {len(symbols)} symbols", flush=True)

    # 计算特征
    print("\n[2] Computing features...", flush=True)
    data = compute_features(df, symbols)

    # 计算信号
    print("\n[3] Computing combined signal...", flush=True)
    data = compute_signal(data, symbols)

    # 回测
    print("\n[4] Backtesting...", flush=True)

    # 策略1: Long-only top 3
    trades_3 = backtest(data, symbols, cost_bps=7, top_n=3, hold_hours=24)
    analyze_results(trades_3, "Long Top 3, 24h hold, 7bps cost")

    # 策略2: Long-only top 5
    trades_5 = backtest(data, symbols, cost_bps=7, top_n=5, hold_hours=24)
    analyze_results(trades_5, "Long Top 5, 24h hold, 7bps cost")

    # 策略3: Long top 3, 48h hold
    trades_48h = backtest(data, symbols, cost_bps=7, top_n=3, hold_hours=48)
    analyze_results(trades_48h, "Long Top 3, 48h hold, 7bps cost")

    # 策略4: Long top 3, no cost (benchmark)
    trades_free = backtest(data, symbols, cost_bps=0, top_n=3, hold_hours=24)
    analyze_results(trades_free, "Long Top 3, 24h hold, NO COST (benchmark)")

    print("\n" + "=" * 80)
    print("DONE")


if __name__ == '__main__':
    main()
