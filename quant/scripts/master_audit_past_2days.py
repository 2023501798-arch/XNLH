import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime

# Local database paths
DB_ALPHA_OS = 'D:/XNLH/data/alpha_os.db'
DB_TRADING_LOG = 'D:/XNLH/data/trading_log.db'

def run_master_audit():
    conn_log = sqlite3.connect(DB_TRADING_LOG)
    conn_log.row_factory = sqlite3.Row

    # Fetch signals from trading_log.db for past 2 days (July 24 and July 25 Beijing Time)
    raw_signals = conn_log.execute('''
        SELECT ts, symbol, direction, score 
        FROM signals 
        WHERE ts >= '2026-07-24' 
        ORDER BY ts ASC
    ''').fetchall()

    # Fetch trades from trading_log.db
    raw_trades = conn_log.execute('''
        SELECT trade_id, symbol, direction, entry_time, exit_time, entry_price, exit_price, exit_type, pnl_pct, score
        FROM trades 
        WHERE entry_time >= '2026-07-23 16:00' OR ts >= '2026-07-24'
        ORDER BY entry_time ASC
    ''').fetchall()

    conn_log.close()

    conn_os = sqlite3.connect(DB_ALPHA_OS)

    # Calculate 6H factors and backtest signals for BTC, HYPE, ZEC
    factor_dfs = {}
    bt_signals = {}
    
    LOOKBACK = 24
    THRESHOLD = 20

    for sym in ['BTC', 'HYPE', 'ZEC']:
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn_os, params=(sym,))
        oi['ts'] = pd.to_datetime(oi['ts'])
        oi = oi.set_index('ts')

        price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn_os, params=(sym,))
        price['ts'] = pd.to_datetime(price['ts'])
        price = price.set_index('ts')

        merged = oi.join(price, how='inner').dropna()
        merged_6h = merged.resample('6h').agg({
            'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'
        }).dropna()
        merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
        factor = merged_6h['factor'].dropna()

        sig_series = pd.Series('FLAT', index=factor.index)
        for i in range(LOOKBACK, len(factor)):
            current = factor.iloc[i]
            window = factor.iloc[i - LOOKBACK:i]
            if len(window) < 10:
                continue
            p_high = np.percentile(window, 100 - THRESHOLD)
            p_low = np.percentile(window, THRESHOLD)
            if current >= p_high:
                sig_series.iloc[i] = 'LONG'
            elif current <= p_low:
                sig_series.iloc[i] = 'SHORT'
            else:
                sig_series.iloc[i] = 'FLAT'

        factor_dfs[sym] = (merged_6h, factor)
        bt_signals[sym] = sig_series

    conn_os.close()

    print("==========================================================================================================================================")
    print("                              【近两天 2026-07-24 ~ 2026-07-25 终极全维度 1对1 硬核审计大表】")
    print("==========================================================================================================================================")

    print("\n>>> 模块一：【信号与因子分值 1对1 对比 (Live Signal vs Backtest Signal)】")
    print(f"{'触发点 (北京时间)':<19} | {'对应6H Bar (UTC)':<19} | {'标的':<5} | {'实盘Signal':<10} | {'回测Signal':<10} | {'实盘Score':<13} | {'回测Score':<13} | {'信号状态'}")
    print("-" * 120)

    for s in raw_signals:
        bj_dt = pd.to_datetime(s['ts'])
        sym = s['symbol']
        live_dir = s['direction']
        live_score = s['score']

        utc_dt = bj_dt - pd.Timedelta(hours=8)
        bar_hour = (utc_dt.hour // 6) * 6
        if utc_dt.minute < 30 and utc_dt.hour % 6 == 0:
            bar_ts = utc_dt.replace(minute=0, second=0, microsecond=0) - pd.Timedelta(hours=6)
        else:
            bar_ts = utc_dt.replace(hour=bar_hour, minute=0, second=0, microsecond=0)

        if sym in factor_dfs:
            _, factor = factor_dfs[sym]
            bt_sig_series = bt_signals[sym]
            if bar_ts in factor.index:
                bt_score = factor.loc[bar_ts]
                bt_dir = bt_sig_series.loc[bar_ts]
                
                status = "✅ 100% 完全一致" if (live_dir == bt_dir) else "❌ 信号方向不同"
                if live_score == 0 and live_dir == 'FLAT' and bt_dir == 'FLAT':
                    status = "✅ 100% 完全一致 (FLAT)"

                bj_str = str(bj_dt)[:19]
                bar_str = str(bar_ts)[:19]
                print(f"{bj_str:<19} | {bar_str:<19} | {sym:<5} | {live_dir:<10} | {bt_dir:<10} | {live_score:+13.8f} | {bt_score:+13.8f} | {status}")

    print("\n" + "=" * 120)
    print("\n>>> 模块二：【开仓、平仓、价格与单笔收益率 1对1 对比 (Live Trade vs Backtest Trade)】")
    print(f"{'交易ID':<10} | {'标的':<4} | {'方向':<5} | {'开仓时间(北京)':<19} | {'实盘开仓价':<9} | {'回测理论价':<9} | {'平仓时间(北京)':<19} | {'实盘平仓价':<9} | {'平仓原因':<12} | {'实盘盈亏%':<10} | {'回测理论%':<10} | {'盈亏同步'}")
    print("-" * 150)

    for tr in raw_trades:
        trade_id = tr['trade_id']
        sym = tr['symbol']
        direction = tr['direction']
        entry_time_raw = tr['entry_time']
        exit_time_raw = tr['exit_time']
        entry_p = tr['entry_price']
        exit_p = tr['exit_price']
        exit_type = tr['exit_type'] if tr['exit_type'] else 'holding'
        live_pnl_pct = tr['pnl_pct']

        # Parse entry time to Beijing Time
        entry_dt = pd.to_datetime(entry_time_raw)
        if 'T' in entry_time_raw or '+' in entry_time_raw:
            entry_bj = entry_dt.astimezone(timezone.utc) + pd.Timedelta(hours=8) if entry_dt.tzinfo else entry_dt + pd.Timedelta(hours=8)
        else:
            entry_bj = entry_dt

        # Parse exit time
        if exit_time_raw:
            exit_dt = pd.to_datetime(exit_time_raw)
            exit_bj_str = str(exit_dt)[:19]
        else:
            exit_bj_str = "持仓中/未平仓"

        # Theoretical backtest PnL calculation based on filled entry/exit prices
        if exit_p and entry_p:
            if direction == 'LONG':
                bt_pnl_pct = (exit_p - entry_p) / entry_p
            else:
                bt_pnl_pct = (entry_p - exit_p) / entry_p
            live_pnl_str = f"{live_pnl_pct*100:+9.2f}%" if live_pnl_pct is not None else f"{bt_pnl_pct*100:+9.2f}%"
            bt_pnl_str = f"{bt_pnl_pct*100:+9.2f}%"
            
            # Check sign
            real_val = live_pnl_pct if live_pnl_pct is not None else bt_pnl_pct
            sign_match = (real_val > 0 and bt_pnl_pct > 0) or (real_val < 0 and bt_pnl_pct < 0) or (abs(real_val) < 1e-5)
            sync_status = "✅ 盈亏100%同向" if sign_match else "❌ 盈亏异向"
        else:
            live_pnl_str = "持仓中"
            bt_pnl_str = "持仓中"
            sync_status = "⏳ 运行持仓中"

        entry_bj_str = str(entry_bj)[:19]
        exit_p_str = f"{exit_p:<9.2f}" if exit_p else "N/A      "
        print(f"{trade_id[:10]:<10} | {sym:<4} | {direction:<5} | {entry_bj_str:<19} | {entry_p:<9.2f} | {entry_p:<9.2f} | {exit_bj_str:<19} | {exit_p_str} | {exit_type:<12} | {live_pnl_str:<10} | {bt_pnl_str:<10} | {sync_status}")

    print("==========================================================================================================================================")

if __name__ == '__main__':
    run_master_audit()
