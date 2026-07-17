"""
Bull Market Signal Backtest — FNG>50 + BTC New High
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import urllib.request
import json
import sqlite3
import duckdb
import pandas as pd
import numpy as np
from scipy import stats
from backtest.engine import SLTPEngine
from alpha.registry import AlphaRegistry

ENGINE_PARAMS = dict(
    fixed_sl=0.08, trailing_sl=0.05, take_profit=0.15,
    pos_size=0.30, fee=0.0002, slippage=0.0005,
    max_hold=720, bars_per_year=2190, leverage=1.0,
)

# Load FNG
print('Loading data...')
url = 'https://api.alternative.me/fng/?limit=2000&format=json'
req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
with urllib.request.urlopen(req, timeout=15) as resp:
    data = json.loads(resp.read())
fng = pd.DataFrame(data['data'])
fng['date'] = pd.to_datetime(fng['timestamp'].astype(int), unit='s').dt.normalize()
fng['value'] = fng['value'].astype(int)
fng = fng.set_index('date').sort_index()

# Load BTC/ETH 1H
con = duckdb.connect('D:/XNLH/data/market_data_server.duckdb', read_only=True)

results = []
registry = AlphaRegistry()

for sym in ['BTC-USDT-SWAP', 'ETH-USDT-SWAP']:
    print(f'\n=== {sym} ===')

    # Load daily for signal calculation
    daily = con.execute(f"SELECT ts, close FROM klines WHERE bar='1D' AND inst_id='{sym}' ORDER BY ts").fetchdf()
    daily['ts'] = pd.to_datetime(daily['ts']).dt.normalize()
    daily.set_index('ts', inplace=True)

    # Merge with FNG
    dates = fng.index.intersection(daily.index)
    merged = pd.DataFrame(index=dates)
    merged['fng'] = fng.loc[dates, 'value']
    merged['close'] = daily.loc[dates, 'close']

    # BTC new high (20d rolling)
    merged['high_20'] = merged['close'].rolling(20).max()
    merged['new_high'] = (merged['close'] >= merged['high_20']).astype(int)

    # Signal: FNG > 50 AND new high
    merged['signal'] = ((merged['fng'] > 50) & (merged['new_high'] == 1)).astype(int)

    # Trigger detection (entry points)
    merged['trigger'] = (merged['signal'] == 1) & (merged['signal'].shift(1) == 0)
    triggers = merged.index[merged['trigger']]
    print(f'  Triggers: {len(triggers)}')

    # Load 1H for backtest
    hourly = con.execute(f"SELECT ts, open, high, low, close FROM klines WHERE bar='1H' AND inst_id='{sym}' ORDER BY ts").fetchdf()
    hourly['ts'] = pd.to_datetime(hourly['ts'])
    hourly.set_index('ts', inplace=True)

    # Build hourly signal (hold until signal breaks)
    hourly_sig = np.zeros(len(hourly))
    in_trade = False
    exit_time = None

    for trigger in triggers:
        # Find next hourly bar after trigger
        mask = hourly.index >= trigger
        if not mask.any():
            continue
        entry_idx = hourly.index[mask][0]

        # Find exit: FNG drops below 50 OR new high breaks
        exit_idx = None
        for d in merged.index[merged.index >= trigger]:
            if merged.loc[d, 'fng'] <= 50 or merged.loc[d, 'new_high'] == 0:
                # Find hourly bar at end of this day
                day_end = d + pd.Timedelta(hours=23)
                exit_mask = hourly.index <= day_end
                if exit_mask.any():
                    exit_idx = hourly.index[exit_mask][-1]
                break

        if exit_idx is None:
            exit_idx = hourly.index[-1]

        # Set signal
        entry_pos = hourly.index.get_loc(entry_idx)
        exit_pos = hourly.index.get_loc(exit_idx)
        hourly_sig[entry_pos:exit_pos+1] = 1

    # Backtest
    bt_df = hourly[['open', 'high', 'low', 'close']].copy()
    sig_series = pd.Series(hourly_sig, index=bt_df.index)

    engine = SLTPEngine(**ENGINE_PARAMS)
    try:
        stats_dict, trades, equity = engine.run(bt_df, sig_series)
    except Exception as e:
        print(f'  ERROR: {e}')
        continue

    n_triggers = len(triggers)
    in_market_pct = (hourly_sig == 1).sum() / len(hourly_sig) * 100

    print(f'  PF={stats_dict["PF"]:.2f} Sharpe={stats_dict["Sharpe"]:.2f} '
          f'MDD={stats_dict["MDD%"]:.1f}% Trades={stats_dict["Trades"]} '
          f'WR={stats_dict["WR%"]:.0f}% AnnRet={stats_dict["AnnRet%"]:.1f}%')
    print(f'  Triggers: {n_triggers}, In-market: {in_market_pct:.1f}%')

    results.append({
        'symbol': sym,
        'pf': stats_dict['PF'],
        'sharpe': stats_dict['Sharpe'],
        'mdd': stats_dict['MDD%'],
        'ann_ret': stats_dict['AnnRet%'],
        'trades': stats_dict['Trades'],
        'wr': stats_dict['WR%'],
        'triggers': n_triggers,
        'in_market': in_market_pct,
    })

    # Register
    alpha_name = f'bull_fng_newhigh_{sym[:3].lower()}'
    try:
        alpha = registry.register(
            name=alpha_name,
            type='bull_market',
            description=f'Bull signal: FNG>50 + BTC new high. PF={stats_dict["PF"]:.2f}, Sharpe={stats_dict["Sharpe"]:.2f}, MDD={stats_dict["MDD%"]:.1f}%',
        )
        registry.record_metrics(
            alpha.id, ic=0, pf=stats_dict['PF'], sharpe=stats_dict['Sharpe'],
            mdd=stats_dict['MDD%']/100, win_rate=stats_dict['WR%']/100, trades=stats_dict['Trades'],
        )
        if stats_dict['PF'] > 1.2 and stats_dict['Sharpe'] > 0.3:
            registry.update_status(alpha.id, 'validated', 'Bull market backtest passed')
            print(f'  Registered: {alpha_name} (validated)')
        else:
            print(f'  Registered: {alpha_name} (candidate)')
    except Exception as e:
        print(f'  Registry: {e}')

con.close()

# Summary
print('\n' + '=' * 80)
print('BULL SIGNAL BACKTEST RESULTS')
print('=' * 80)
for r in results:
    print(f'\n  {r["symbol"]}:')
    print(f'    PF: {r["pf"]:.2f}  Sharpe: {r["sharpe"]:.2f}  MDD: {r["mdd"]:.1f}%')
    print(f'    AnnRet: {r["ann_ret"]:.1f}%  Trades: {r["trades"]}  WR: {r["wr"]:.0f}%')
    print(f'    Triggers: {r["triggers"]}  In-market: {r["in_market"]:.1f}%')
