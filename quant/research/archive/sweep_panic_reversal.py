import os
import sqlite3
import pandas as pd
import numpy as np
from scipy import stats

def load_data():
    db_price = sqlite3.connect('D:/XNLH/data/binance_klines.db')
    p = pd.read_sql('SELECT ts, open, high, low, close, volume FROM ohlc_1h WHERE symbol="BTC-BINANCE" ORDER BY ts', db_price)
    db_price.close()
    p['ts'] = pd.to_datetime(p['ts'], format='mixed')
    p.set_index('ts', inplace=True)

    db_oi = sqlite3.connect('D:/XNLH/data/binance_metrics.db')
    oi = pd.read_sql('SELECT ts, open_interest FROM metrics_5m WHERE symbol="BTCUSDT" ORDER BY ts', db_oi)
    db_oi.close()
    oi['ts'] = pd.to_datetime(oi['ts'], format='mixed')
    oi.set_index('ts', inplace=True)
    oi_h = oi.resample('1h').last().ffill()

    db_funding = sqlite3.connect('D:/XNLH/data/funding_binance.db')
    f = pd.read_sql('SELECT ts, rate FROM funding_rate WHERE inst_id="BTC-USDT-SWAP" ORDER BY ts', db_funding)
    db_funding.close()
    f['ts'] = pd.to_datetime(f['ts'], format='mixed')
    f.set_index('ts', inplace=True)
    f_h = f.resample('1h').ffill()

    df = p.join(oi_h, how='inner').join(f_h, how='inner')
    return df.sort_index()

def main():
    df = load_data()
    df['ret_6h'] = df['close'].pct_change(6)
    df['oi_chg_24h'] = df['open_interest'].pct_change(24)
    
    # We will test holding period of 72h
    holding_hours = 72
    df['fwd_ret'] = df['close'].shift(-holding_hours) / df['close'] - 1
    
    # Sweep parameters
    drop_thresholds = [-0.04, -0.05, -0.06, -0.07, -0.08]
    oi_filters = [None, 0.0, -0.02, -0.05, -0.08, -0.10]
    funding_filters = [None, 0.0002, 0.0001, 0.0000, -0.0001]
    
    results = []
    
    for drop in drop_thresholds:
        for oi_f in oi_filters:
            for fund_f in funding_filters:
                # Trigger
                trigger = (df['ret_6h'] < drop)
                
                if oi_f is not None:
                    trigger = trigger & (df['oi_chg_24h'] < oi_f)
                if fund_f is not None:
                    trigger = trigger & (df['rate'] < fund_f)
                    
                events = df[trigger].dropna(subset=['fwd_ret'])
                n_trades = len(events)
                
                if n_trades >= 25: # minimum 25 trades for statistical significance
                    avg_ret = events['fwd_ret'].mean()
                    wr = (events['fwd_ret'] > 0).sum() / n_trades
                    t_stat, p_val = stats.ttest_1samp(events['fwd_ret'], 0)
                    
                    # Calculate yearly win rate stability (how many years have positive return)
                    yearly_positive = 0
                    years_tested = 0
                    for yr in sorted(events.index.year.unique()):
                        yy = events[events.index.year == yr]
                        if len(yy) >= 2:
                            years_tested += 1
                            if yy['fwd_ret'].mean() > 0:
                                yearly_positive += 1
                                
                    stability = yearly_positive / years_tested if years_tested > 0 else 0.0
                    
                    results.append({
                        'drop': drop,
                        'oi_filter': oi_f,
                        'funding_filter': fund_f,
                        'trades': n_trades,
                        'return': avg_ret,
                        'wr': wr,
                        't_stat': t_stat,
                        'p_val': p_val,
                        'stability': stability
                    })
                    
    # Convert to DataFrame and sort by t_stat descending
    res_df = pd.DataFrame(results)
    res_df = res_df.sort_values(by='t_stat', ascending=False)
    
    print("\n" + "="*80)
    print("TOP 15 PARAMETER COMBINATIONS FOR PANIC REVERSAL ENHANCEMENT (Holding = 72h)")
    print("="*80)
    print(res_df.head(15).to_markdown(index=False))

if __name__ == '__main__':
    main()
