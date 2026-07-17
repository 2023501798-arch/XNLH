"""
频率敏感度测试
============
将 2 秒数据分别降采样到 5s/10s/15s/30s/60s，
观察 ask_pressure 信号的 PF/WR/PnL 变化。
如果 PF 随频率下降而大幅衰减，说明信号依赖高频数据，实盘会更差。
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant/backtest')
import ob_signals
ob_signals.DB_PATH = 'D:/XNLH/data/orderbook.db'

from ob_signals import load_orderbook, split_by_symbol, SignalFactory
import pandas as pd
import numpy as np

df = load_orderbook()
coins = split_by_symbol(df)

freqs = {
    '2s (raw)': 1,
    '5s': 2,
    '10s': 5,
    '15s': 7,
    '30s': 15,
    '60s': 30,
}

def run_backtest_at_freq(df_all, skip_rows, cfg):
    """用标准引擎逻辑跑回测，但按 skip_rows 降采样。"""
    tp = cfg['tp_pct']
    sl = cfg['sl_pct']
    max_hold = cfg['max_hold_hours']
    slip = cfg['slippage_bps'] / 10000
    positions = {}
    trades = []

    for _, row in df_all.iloc[::skip_rows].iterrows():
        sym = row['symbol']
        price = float(row['last_price'])
        t = row['timestamp']
        imb = float(row['imbalance'])
        sig = 1 if imb < -0.3 else 0

        # Exit
        if sym in positions:
            pos = positions[sym]
            ret = (pos['ep'] - price) / pos['ep']
            hours = (t - pos['et']) / pd.Timedelta(hours=1)
            reason = None
            if ret >= tp: reason = 'tp'
            elif ret <= -sl: reason = 'sl'
            elif hours >= max_hold: reason = 'timeout'
            if reason:
                exit_p = price * (1 + slip)
                actual = (pos['ep'] - exit_p) / pos['ep']
                trades.append(actual * 100)
                del positions[sym]

        # Entry
        if sym not in positions and sig == 1:
            hour = t.hour + t.minute / 60.0
            if not (hour >= 22.0 or hour < 4.0):
                continue
            positions[sym] = {'ep': price * (1 - slip), 'et': t}

    # Close remaining
    for sym, pos in positions.items():
        last = df_all[df_all['symbol'] == sym].iloc[-1]['last_price']
        exit_p = float(last) * (1 + slip)
        actual = (pos['ep'] - exit_p) / pos['ep']
        trades.append(actual * 100)

    return trades

cfg = {
    'tp_pct': 0.005,
    'sl_pct': 0.01,
    'max_hold_hours': 4,
    'slippage_bps': 2.0,
}

# Build merged data with regime
def build_merged():
    factory = SignalFactory()
    rows = []
    for sym, df_sym in coins.items():
        df_sym = df_sym.copy()
        # Compute regime
        prices = df_sym['last_price'].astype(float).values
        if len(prices) < 450:
            continue
        high_arr = pd.Series(prices).rolling(450, min_periods=50).max().values
        low_arr = pd.Series(prices).rolling(450, min_periods=50).min().values
        range_15m = (high_arr - low_arr) / (prices + 1e-10)
        vol_median = np.nanmedian(range_15m)
        df_sym['vol_regime'] = np.where(range_15m > vol_median * 2, 'high_vol', 'normal')
        df_sym['total_depth'] = df_sym['bid_wall_20'].astype(float) + df_sym['ask_wall_20'].astype(float)
        rows.append(df_sym)
    return pd.concat(rows).sort_values('timestamp').reset_index(drop=True)

print('Building merged data...')
merged = build_merged()
print(f'Merged: {len(merged)} rows\n')

print('=' * 65)
print('  频率敏感度测试: ask_pressure<-0.3 SHORT')
print('  TP=0.5%, SL=1%, Hold=4h, US hours')
print('=' * 65)
print(f'\n{"Freq":>10s} {"Trades":>7s} {"WR%":>7s} {"PF":>7s} {"PnL%":>8s} {"PF Drop":>8s}')
print('-' * 55)

base_pf = None
for label, skip in freqs.items():
    trades = run_backtest_at_freq(merged, skip, cfg)
    if not trades:
        print(f'  {label:>10s} {"0":>7s}')
        continue
    w = sum(1 for t in trades if t > 0)
    l = len(trades) - w
    wr = w / len(trades) * 100
    w_sum = sum(t for t in trades if t > 0)
    l_sum = abs(sum(t for t in trades if t <= 0))
    pf = w_sum / l_sum if l_sum > 0 else 999
    pnl = sum(trades)

    if base_pf is None:
        base_pf = pf
        drop = '-'
    else:
        drop = f'{(pf - base_pf) / base_pf * 100:+.1f}%'

    print(f'  {label:>10s} {len(trades):>7d} {wr:>6.1f}% {pf:>6.2f} {pnl:>+7.2f}% {drop:>8s}')
