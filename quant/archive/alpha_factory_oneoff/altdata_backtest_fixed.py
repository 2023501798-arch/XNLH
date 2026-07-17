"""
Alternative Data Backtest — 修复信号构造
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3
import duckdb
import pandas as pd
import numpy as np
from scipy import stats
from backtest.engine import SLTPEngine

ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.03, take_profit=0.08,
    pos_size=0.30, fee=0.0002, slippage=0.0005,
    max_hold=48, bars_per_year=2190, leverage=1.0,
)


def build_funding_signal(funding_z, threshold):
    """持续性funding信号。"""
    n = len(funding_z)
    signal = np.zeros(n)
    pos = 0
    for i in range(168, n):
        val = funding_z[i]
        if not np.isfinite(val):
            continue
        if pos == 0:
            if val > threshold:
                pos = 1
            elif val < -threshold:
                pos = -1
        elif pos == 1:
            if val < 0:
                pos = 0
        elif pos == -1:
            if val > 0:
                pos = 0
        signal[i] = pos
    return signal


def main():
    # Load data
    conn = sqlite3.connect('D:/XNLH/data/funding_binance.db')
    funding = pd.read_sql('SELECT inst_id, ts, rate FROM funding_rate', conn)
    conn.close()
    funding['ts'] = pd.to_datetime(funding['ts'], format='ISO8601')

    con = duckdb.connect('D:/XNLH/data/market_data_server.duckdb', read_only=True)

    all_results = []

    for sym in ['SOL-USDT-SWAP', 'BTC-USDT-SWAP', 'ETH-USDT-SWAP']:
        df = con.execute(
            "SELECT ts, open, high, low, close FROM klines WHERE bar='1H' AND inst_id='" + sym + "' ORDER BY ts"
        ).fetchdf()
        df['ts'] = pd.to_datetime(df['ts'])
        df.set_index('ts', inplace=True)

        sym_fund = funding[funding['inst_id'] == sym].set_index('ts')['rate']
        sym_fund = sym_fund[~sym_fund.index.duplicated(keep='last')]
        df['funding'] = sym_fund.reindex(df.index, method='ffill')

        f = df['funding'].values
        fmean = pd.Series(f).rolling(168).mean().values
        fstd = pd.Series(f).rolling(168).std().values
        df['funding_z'] = (f - fmean) / (fstd + 1e-10)

        bt_df = df[['open', 'high', 'low', 'close']].copy()
        engine = SLTPEngine(**ENGINE_PARAMS)

        for thresh_name, thresh in [('z1.5', 1.5), ('z2.0', 2.0), ('z2.5', 2.5)]:
            sig = build_funding_signal(df['funding_z'].values, thresh)
            sig_series = pd.Series(sig, index=bt_df.index)
            try:
                stats, trades, equity = engine.run(bt_df, sig_series)
            except:
                continue

            in_market = (sig != 0).sum() / len(sig) * 100

            all_results.append({
                'symbol': sym[:5],
                'factor': 'funding_' + thresh_name,
                'type': 'funding',
                'pf': stats['PF'],
                'sharpe': stats['Sharpe'],
                'mdd': stats['MDD%'],
                'ann_ret': stats['AnnRet%'],
                'trades': stats['Trades'],
                'wr': stats['WR%'],
                'in_market': in_market,
            })

    con.close()

    print('=== Alternative Data Backtest (Continuous Signal) ===')
    header = '{:<8} {:<20} {:<12} {:>6} {:>8} {:>8} {:>8} {:>8} {:>6} {:>6}'.format(
        'Symbol', 'Factor', 'Type', 'PF', 'Sharpe', 'MDD', 'AnnRet', 'Trades', 'WR', 'InMkt'
    )
    print(header)
    print('-' * 100)

    all_results.sort(key=lambda x: x['sharpe'], reverse=True)
    for r in all_results:
        line = '{:<8} {:<20} {:<12} {:>6.2f} {:>8.2f} {:>7.1f}% {:>7.1f}% {:>8} {:>5.0f}% {:>5.1f}%'.format(
            r['symbol'], r['factor'], r['type'],
            r['pf'], r['sharpe'], r['mdd'], r['ann_ret'],
            r['trades'], r['wr'], r['in_market']
        )
        print(line)


if __name__ == '__main__':
    main()
