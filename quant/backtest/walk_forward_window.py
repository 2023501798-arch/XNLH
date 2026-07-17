"""Walk-Forward 窗口分析 — 滚动窗口验证参数稳定性"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np

DB_PATH = '/opt/xnlh/data/orderbook.db'
TARGET_COINS = ['SNDK', 'MU', 'SKHYNIX', 'HYPE', 'ZEC', 'SPCX', 'XAU', 'SOXL', 'SOL']

IMB_THRESHOLD = 0.5
TP_PCT = 0.005
SL_PCT = 0.01
MAX_HOLD_HOURS = 4  # 改成1小时
POS_PCT = 0.2
LEVERAGE = 1.0
FEE_MAKER = 0.0002
SLIPPAGE_BPS = 2.0


def load_data():
    conn = sqlite3.connect(DB_PATH)
    syms = [f'{c}/USDT:USDT' for c in TARGET_COINS]
    ph = ','.join(['?'] * len(syms))
    df = pd.read_sql(f'''
        SELECT timestamp, symbol, last_price, imbalance
        FROM snapshots WHERE symbol IN ({ph})
        ORDER BY timestamp
    ''', conn, params=syms)
    conn.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'], format='mixed')
    return df


def run_backtest(df, cfg):
    slip = cfg['slip'] / 10000
    capital = 1000.0
    positions = {}
    trades = []

    for _, row in df.iterrows():
        sym = row['symbol']
        price = row['last_price']
        t = row['timestamp']
        imb = row['imbalance']

        if sym in positions:
            pos = positions[sym]
            ret = (pos['ep'] - price) / pos['ep']
            hours = (t - pos['et']) / np.timedelta64(1, 'h')
            reason = None
            if ret >= cfg['tp']: reason = 'tp'
            elif ret <= -cfg['sl']: reason = 'sl'
            elif hours >= cfg['hold']: reason = 'timeout'

            if reason:
                exit_p = price * (1 + slip)
                actual = (pos['ep'] - exit_p) / pos['ep']
                fee = pos['m'] * cfg['fee']
                pnl = pos['m'] * actual * cfg['lev'] - fee
                capital += pos['m'] + pnl
                trades.append({'pnl': pnl, 'reason': reason, 'sym': sym})
                del positions[sym]

        if sym not in positions and imb > cfg['imb']:
            total_m = sum(p['m'] for p in positions.values())
            avail = capital - total_m
            needed = capital * cfg['pos']
            if avail >= needed and needed > 1.0:
                ep = price * (1 - slip)
                positions[sym] = {'ep': ep, 'et': t, 'm': needed}
                capital -= needed

    for sym in list(positions.keys()):
        pos = positions[sym]
        last = df[df['symbol'] == sym].iloc[-1]
        exit_p = last['last_price'] * (1 + slip)
        actual = (pos['ep'] - exit_p) / pos['ep']
        fee = pos['m'] * cfg['fee']
        pnl = pos['m'] * actual * cfg['lev'] - fee
        capital += pos['m'] + pnl
        trades.append({'pnl': pnl, 'reason': 'end', 'sym': sym})

    wins = [t for t in trades if t['pnl'] > 0]
    losses = [t for t in trades if t['pnl'] <= 0]
    pf = abs(sum(t['pnl'] for t in wins)) / abs(sum(t['pnl'] for t in losses)) if losses and sum(t['pnl'] for t in losses) != 0 else float('inf')
    wr = len(wins) / len(trades) * 100 if trades else 0
    total = sum(t['pnl'] for t in trades)
    return {
        'trades': len(trades), 'wr': wr, 'pf': pf, 'pnl': total,
        'return': (capital / 1000 - 1) * 100,
        'wins': len(wins), 'losses': len(losses),
    }


def main():
    df = load_data()
    total_rows = len(df)
    print(f'Total data: {total_rows} rows')
    print(f'Time: {df["timestamp"].min()} ~ {df["timestamp"].max()}')

    cfg = {
        'imb': IMB_THRESHOLD, 'tp': TP_PCT, 'sl': SL_PCT, 'hold': MAX_HOLD_HOURS,
        'pos': POS_PCT, 'lev': LEVERAGE, 'fee': FEE_MAKER, 'slip': SLIPPAGE_BPS,
    }

    # Walk-forward: 滚动窗口
    # 每次用前N小时训练（不优化参数，只看表现），后M小时测试
    # 窗口大小: 6小时训练 + 3小时测试，步长3小时
    train_hours = 6
    test_hours = 3
    step_hours = 3

    timestamps = sorted(df['timestamp'].unique())
    t_min = timestamps[0]
    t_max = timestamps[-1]
    total_hours = (t_max - t_min) / np.timedelta64(1, 'h')

    print(f'Total hours: {total_hours:.1f}')
    print(f'Window: {train_hours}h train + {test_hours}h test, step {step_hours}h')
    print()

    results = []
    start = t_min
    while True:
        train_end = start + pd.Timedelta(hours=train_hours)
        test_end = train_end + pd.Timedelta(hours=test_hours)

        if test_end > t_max:
            break

        train_df = df[(df['timestamp'] >= start) & (df['timestamp'] < train_end)]
        test_df = df[(df['timestamp'] >= train_end) & (df['timestamp'] < test_end)]

        if len(train_df) < 100 or len(test_df) < 50:
            start += pd.Timedelta(hours=step_hours)
            continue

        train_r = run_backtest(train_df, cfg)
        test_r = run_backtest(test_df, cfg)

        results.append({
            'window': f'{str(start)[:16]} ~ {str(test_end)[:16]}',
            'train_trades': train_r['trades'],
            'train_wr': train_r['wr'],
            'train_pf': train_r['pf'],
            'train_pnl': train_r['pnl'],
            'test_trades': test_r['trades'],
            'test_wr': test_r['wr'],
            'test_pf': test_r['pf'],
            'test_pnl': test_r['pnl'],
            'test_return': test_r['return'],
        })

        start += pd.Timedelta(hours=step_hours)

    # 打印结果
    print(f'{"Window":<40} {"Tr":>3} {"WR":>5} {"PF":>5} {"PnL":>6} | {"Te":>3} {"WR":>5} {"PF":>5} {"PnL":>7} {"Ret":>6}')
    print('-' * 105)

    test_pnls = []
    test_pfs = []
    for r in results:
        pf_str = f'{r["test_pf"]:.2f}' if r['test_pf'] != float('inf') else 'inf'
        print(f'{r["window"]:<40} {r["train_trades"]:>3} {r["train_wr"]:>4.0f}% {r["train_pf"]:>5.2f} {r["train_pnl"]:>+5.1f}'
              f' | {r["test_trades"]:>3} {r["test_wr"]:>4.0f}% {pf_str:>5} {r["test_pnl"]:>+6.1f} {r["test_return"]:>+5.2f}%')
        test_pnls.append(r['test_pnl'])
        test_pfs.append(r['test_pf'])

    # 汇总
    profitable = sum(1 for p in test_pnls if p > 0)
    total_windows = len(results)
    print(f'\n=== Summary ===')
    print(f'Windows: {total_windows}')
    print(f'Profitable: {profitable}/{total_windows} ({profitable/total_windows*100:.0f}%)')
    print(f'Test PnL: mean={np.mean(test_pnls):+.2f}, median={np.median(test_pnls):+.2f}')
    print(f'Test PF: mean={np.mean([p for p in test_pfs if p != float("inf")]):.2f}')
    print(f'Cumulative test PnL: {sum(test_pnls):+.2f}')


if __name__ == '__main__':
    main()
