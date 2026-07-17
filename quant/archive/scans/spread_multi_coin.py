"""
Spread Signal — Multi-Coin Protocol Validation
================================================
Test spread > median as long signal on BTC/ETH/SOL/AAVE.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np
from scipy import stats

OB_DB = '/opt/xnlh/data/orderbook.db'
KL_DB = '/opt/xnlh/data/full_market.db'
SYMBOLS = ['BTC-USDT-USDT', 'ETH-USDT-USDT', 'SOL-USDT-USDT', 'AAVE-USDT-USDT']


def run():
    print('=' * 65)
    print('  Spread Signal — Multi-Coin Protocol Validation')
    print('=' * 65)

    all_trades = []

    for sym in SYMBOLS:
        short = sym.replace('-USDT-USDT', '')

        # Load orderbook
        conn = sqlite3.connect(OB_DB)
        ob = pd.read_sql(
            "SELECT timestamp, last_price, spread FROM snapshots WHERE symbol='" + sym + "' ORDER BY timestamp",
            conn
        )
        conn.close()
        ob['timestamp'] = pd.to_datetime(ob['timestamp'], format='ISO8601')
        ob['hour'] = ob['timestamp'].dt.floor('h')
        ob_h = ob.groupby('hour').agg({'last_price': 'last', 'spread': 'last'}).reset_index()
        ob_h = ob_h.rename(columns={'hour': 'ts'})

        # Load klines
        conn2 = sqlite3.connect(KL_DB)
        kl = pd.read_sql(
            "SELECT ts, close FROM klines WHERE inst_id='" + sym + "' AND bar='1H' ORDER BY ts",
            conn2
        )
        conn2.close()
        kl['ts'] = pd.to_datetime(kl['ts'], format='ISO8601')

        # Normalize timestamps to same format before merge
        ob_h['ts'] = pd.to_datetime(ob_h['ts']).dt.strftime('%Y-%m-%d %H:%M:%S')
        kl['ts'] = pd.to_datetime(kl['ts']).dt.strftime('%Y-%m-%d %H:%M:%S')

        # Merge
        df = kl.merge(ob_h, on='ts', how='left')
        df['fwd_ret'] = df['close'].pct_change(1).shift(-1)
        df['spread_bps'] = df['spread'] / (df['last_price'] + 1e-10) * 10000
        valid = df.dropna(subset=['spread_bps', 'fwd_ret'])

        if len(valid) < 20:
            print('  ' + short + ': not enough data (' + str(len(valid)) + ' rows)')
            continue

        # IC
        ic, p = stats.spearmanr(valid['spread_bps'], valid['fwd_ret'])

        # Signal: spread > median
        median_sp = valid['spread_bps'].median()
        mask = valid['spread_bps'] > median_sp
        sig_ret = valid.loc[mask, 'fwd_ret']
        non_ret = valid.loc[~mask, 'fwd_ret']

        # Bootstrap
        rng = np.random.default_rng(42)
        boot = []
        for _ in range(1000):
            s1 = rng.choice(sig_ret.values, size=len(sig_ret), replace=True)
            s2 = rng.choice(non_ret.values, size=len(non_ret), replace=True)
            boot.append(s1.mean() - s2.mean())
        boot = np.array(boot)
        boot_p = (boot < 0).mean()

        # Backtest on orderbook data
        cap = 1.0
        fee = 0.001
        trades = []
        pos = None

        for i in range(len(ob)):
            row = ob.iloc[i]
            t = row['timestamp']
            price = row['last_price']

            if pos:
                ret = price / pos['e'] - 1
                hrs = (t - pos['t']).total_seconds() / 3600
                ex = None
                if ret <= -0.05:
                    ex = 'SL'
                elif hrs >= 4:
                    ex = 'TIME'
                if ex:
                    cap *= (1 + ret - fee)
                    trades.append({'sym': sym, 'ret': ret, 'reason': ex})
                    pos = None

            if not pos:
                sp_bps = row['spread'] / (price + 1e-10) * 10000
                if sp_bps > median_sp:
                    pos = {'e': price, 't': t}

        if pos:
            ret = ob.iloc[-1]['last_price'] / pos['e'] - 1
            cap *= (1 + ret - fee)
            trades.append({'sym': sym, 'ret': ret, 'reason': 'end'})

        wins = sum(1 for t in trades if t['ret'] > 0)
        wr = wins / len(trades) * 100 if trades else 0
        avg = np.mean([t['ret'] for t in trades]) * 100 if trades else 0
        all_trades.extend(trades)

        sig_mark = '***' if p < 0.01 else '**' if p < 0.05 else '*' if p < 0.1 else ''
        print('  {:<6} IC={:+.4f}{} p={:.4f} | {:>3} trades WR={:.0f}% avg={:+.2f}% ret={:+.1f}% | boot_p={:.4f}'.format(
            short, ic, sig_mark, p, len(trades), wr, avg, (cap - 1) * 100, boot_p))

    # Combined
    print()
    if all_trades:
        total_wr = sum(1 for t in all_trades if t['ret'] > 0) / len(all_trades) * 100
        total_avg = np.mean([t['ret'] for t in all_trades]) * 100
        total_cap = 1.0
        for t in all_trades:
            total_cap *= (1 + t['ret'] - 0.001)

        print('  Combined: {} trades, WR={:.1f}%, avg={:+.2f}%, ret={:+.1f}%'.format(
            len(all_trades), total_wr, total_avg, (total_cap - 1) * 100))

        # Estimate days to 50 trades
        # Data spans ~32 days for orderbook
        trades_per_day = len(all_trades) / 32
        if trades_per_day > 0:
            days_needed = 50 / trades_per_day
            print('  Trades/day: {:.2f}'.format(trades_per_day))
            print('  Days to 50 trades: {:.0f} ({:.1f} months)'.format(days_needed, days_needed / 30))

    print('\n' + '=' * 65)


if __name__ == '__main__':
    run()
