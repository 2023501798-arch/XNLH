import os
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime
from scipy import stats

def load_data():
    print("Loading datasets...")
    # 1. Load price K-lines (1h) from binance_klines.db (starts from 2022)
    db_price = sqlite3.connect('D:/XNLH/data/binance_klines.db')
    p = pd.read_sql('SELECT ts, open, high, low, close, volume FROM ohlc_1h WHERE symbol="BTC-BINANCE" ORDER BY ts', db_price)
    db_price.close()
    p['ts'] = pd.to_datetime(p['ts'], format='mixed')
    p.set_index('ts', inplace=True)

    # 2. Load Open Interest (5m, resample to 1h)
    db_oi = sqlite3.connect('D:/XNLH/data/binance_metrics.db')
    oi = pd.read_sql('SELECT ts, open_interest FROM metrics_5m WHERE symbol="BTCUSDT" ORDER BY ts', db_oi)
    db_oi.close()
    oi['ts'] = pd.to_datetime(oi['ts'], format='mixed')
    oi.set_index('ts', inplace=True)
    oi_h = oi.resample('1h').last().ffill()

    # 3. Load Funding Rate (resample to 1h with ffill)
    db_funding = sqlite3.connect('D:/XNLH/data/funding_binance.db')
    f = pd.read_sql('SELECT ts, rate FROM funding_rate WHERE inst_id="BTC-USDT-SWAP" ORDER BY ts', db_funding)
    db_funding.close()
    f['ts'] = pd.to_datetime(f['ts'], format='mixed')
    f.set_index('ts', inplace=True)
    f_h = f.resample('1h').ffill()

    # Join datasets
    df = p.join(oi_h, how='inner').join(f_h, how='inner')
    return df.sort_index()

def analyze_strategy(df, holding_hours=72, oi_threshold=-0.08, funding_threshold=0.0001, test_oi=True, test_funding=True):
    # Calculate price change features
    df['ret_6h'] = df['close'].pct_change(6)
    df['oi_chg_24h'] = df['open_interest'].pct_change(24)
    
    # Target: Forward return over holding period
    df['fwd_ret'] = df['close'].shift(-holding_hours) / df['close'] - 1
    
    # Baseline trigger: price drops more than 5% in 6 hours
    trigger = (df['ret_6h'] < -0.05)
    
    filter_desc = "Baseline (No Filter)"
    if test_oi:
        # Filter: 24h OI dropped significantly during the dump (liquidation cascade)
        trigger = trigger & (df['oi_chg_24h'] < oi_threshold)
        filter_desc = f"OI Chg 24h < {oi_threshold:+.1%}"
    if test_funding:
        # Filter: Funding rate is low or negative (shorts dominate / panic)
        trigger = trigger & (df['rate'] < funding_threshold)
        if test_oi:
            filter_desc = f"OI < {oi_threshold:+.1%} & Funding < {funding_threshold:+.4f}"
        else:
            filter_desc = f"Funding < {funding_threshold:+.4f}"
            
    events = df[trigger].dropna(subset=['fwd_ret']).copy()
    
    # Calculate performance by year
    yearly_results = []
    all_rets = events['fwd_ret'].values
    
    for yr in sorted(events.index.year.unique()):
        yy = events[events.index.year == yr]
        n_trades = len(yy)
        if n_trades > 0:
            avg_ret = yy['fwd_ret'].mean()
            wr = (yy['fwd_ret'] > 0).sum() / n_trades
            t_stat, p_val = stats.ttest_1samp(yy['fwd_ret'], 0) if n_trades > 1 else (0, 1)
            yearly_results.append({
                'Year': yr,
                'Return': avg_ret,
                'WR': wr,
                't-stat': t_stat,
                'Trades': n_trades
            })
            
    # Overall performance
    total_trades = len(events)
    if total_trades > 0:
        overall_ret = events['fwd_ret'].mean()
        overall_wr = (events['fwd_ret'] > 0).sum() / total_trades
        t_stat, p_val = stats.ttest_1samp(events['fwd_ret'], 0) if total_trades > 1 else (0, 1)
    else:
        overall_ret, overall_wr, t_stat = 0.0, 0.0, 0.0
        
    return filter_desc, yearly_results, {'Return': overall_ret, 'WR': overall_wr, 't-stat': t_stat, 'Trades': total_trades}

def print_markdown_comparison(results_list):
    print("\n" + "#" * 60)
    print("### COMPARISON REPORT: PANIC REVERSAL ENHANCEMENT")
    print("#" * 60)
    
    for filter_desc, yearly, overall in results_list:
        print(f"\n#### Filter: {filter_desc}")
        print("| Year | Return | WR | t-stat | Trades |")
        print("|------|--------|-----|--------|--------|")
        for y in yearly:
            print(f"| {y['Year']} | {y['Return']:+.2%} | {y['WR']:.1%} | {y['t-stat']:+.2f} | {y['Trades']} |")
        print(f"| **Overall** | **{overall['Return']:+.2%}** | **{overall['WR']:.1%}** | **{overall['t-stat']:+.2f}** | **{overall['Trades']}** |")

def main():
    df = load_data()
    print(f"Data range: {df.index.min()} to {df.index.max()} ({len(df)} hours)")
    
    # Run tests with different holding periods (72h is baseline)
    holding_hours = 72
    
    # We will test 4 configurations:
    # 1. Baseline
    # 2. OI Filter only (24h OI change < -5% / -10%)
    # 3. Funding Filter only (rate < 0.0001 / 0.0000)
    # 4. Dual Filter (OI change < -8% & Funding < 0.0001)
    
    configs = [
        (False, False, 0.0, 0.0),
        (True, False, -0.05, 0.0),
        (True, False, -0.10, 0.0),
        (False, True, 0.0, 0.0001),
        (False, True, 0.0, 0.0000),
        (True, True, -0.05, 0.0001),
        (True, True, -0.10, 0.0000)
    ]
    
    results = []
    for test_oi, test_funding, oi_thresh, funding_thresh in configs:
        desc, yearly, overall = analyze_strategy(
            df, 
            holding_hours=holding_hours, 
            oi_threshold=oi_thresh, 
            funding_threshold=funding_thresh,
            test_oi=test_oi, 
            test_funding=test_funding
        )
        results.append((desc, yearly, overall))
        
    print_markdown_comparison(results)

if __name__ == '__main__':
    main()
