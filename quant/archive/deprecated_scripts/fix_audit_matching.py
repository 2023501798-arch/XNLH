import sys
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, 'D:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
import os

from backtest.engine import SLTPEngine

def test_fixed_audit():
    log_db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'D:/XNLH/data/trading_log.db'
    os_db_path = '/opt/xnlh/data/alpha_os.db' if os.path.exists('/opt/xnlh/data/alpha_os.db') else 'D:/XNLH/data/alpha_os.db'

    conn_log = sqlite3.connect(log_db_path)
    df_live = pd.read_sql('SELECT trade_id, symbol, direction, entry_price, exit_price, pnl, pnl_pct, reason, ts, entry_time, exit_time, signal_period FROM trades ORDER BY rowid ASC', conn_log)
    conn_log.close()

    conn_os = sqlite3.connect(os_db_path)
    symbols = ['BTC', 'HYPE', 'ZEC']
    data_dict = {}

    for sym in symbols:
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn_os, params=(sym,))
        price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn_os, params=(sym,))
        if len(oi) == 0 or len(price) == 0:
            continue
        oi['ts'] = pd.to_datetime(oi['ts'])
        price['ts'] = pd.to_datetime(price['ts'])
        merged = oi.set_index('ts').join(price.set_index('ts'), how='inner').dropna()
        merged_6h = merged.resample('6h').agg({
            'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'
        }).dropna()
        merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
        data_dict[sym] = merged_6h

    conn_os.close()

    LOOKBACK = 24
    THRESHOLD = 20
    engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, pos_size=0.33, fee=0.0007, max_hold=4)

    bt_trades_list = []
    for sym, data in data_dict.items():
        factor = data['factor'].dropna()
        signals = pd.Series(0, index=factor.index)
        for i in range(LOOKBACK, len(factor)):
            current = factor.iloc[i]
            window = factor.iloc[i-LOOKBACK:i]
            p_high = np.percentile(window, 100 - THRESHOLD)
            p_low = np.percentile(window, THRESHOLD)
            if current >= p_high:
                signals.iloc[i] = 1
            elif current <= p_low:
                signals.iloc[i] = -1

        metrics, t_list, eq = engine.run(data, signals)
        for t in t_list:
            t_dict = dict(t) if isinstance(t, dict) else t.__dict__ if hasattr(t, '__dict__') else {}
            entry_idx = t_dict.get('entry_idx')
            if entry_idx is not None and entry_idx < len(data):
                entry_utc = data.index[entry_idx]
                t_dict['symbol'] = sym
                t_dict['entry_utc'] = entry_utc
                bt_trades_list.append(t_dict)

    df_bt = pd.DataFrame(bt_trades_list)

    print(f"实盘交易数: {len(df_live)} | 回测交易数: {len(df_bt)}\n")
    print(f"{'序号':<4} | {'标的':<5} | {'实盘成交时间(UTC)':<20} | {'实盘方向':<6} | {'回测方向':<6} | {'实盘进场价':<10} | {'回测进场价':<10} | {'真实滑点%':<8} | {'实盘PnL(U)':<10} | {'匹配状态'}")
    print("-" * 135)

    matched = 0
    aligned = 0

    for idx, row in df_live.iterrows():
        sym = row['symbol']
        live_dir = row['direction'].upper()
        live_entry = row['entry_price']
        live_pnl = row['pnl'] if pd.notnull(row['pnl']) else 0.0

        # 解析实盘入场时间，统一转换为 UTC Timestamp
        ts_raw = row['ts'] or row['entry_time']
        ts_dt = pd.to_datetime(ts_raw).tz_localize(None) if pd.to_datetime(ts_raw).tzinfo else pd.to_datetime(ts_raw)
        
        # 如果 entry_time 包含北京时间，按时间跨度规范到 UTC 6H 节点
        if ts_dt.hour in [2, 8, 14, 20]:  # 北京时间点转换为 UTC 点 (18, 00, 06, 12)
            ts_utc = ts_dt - pd.Timedelta(hours=8)
        else:
            ts_utc = ts_dt

        # 匹配 df_bt 中同一 symbol 且入场时间在 ±3 小时以内的回测交易
        bt_sub = df_bt[df_bt['symbol'] == sym].copy()
        bt_sub['time_diff'] = (bt_sub['entry_utc'] - ts_utc).abs()
        match_bt = bt_sub[bt_sub['time_diff'] <= pd.Timedelta(hours=3)]

        if len(match_bt) > 0:
            matched += 1
            bt_row = match_bt.sort_values('time_diff').iloc[0]
            bt_dir_val = bt_row.get('direction', 1)
            bt_dir = 'LONG' if bt_dir_val in [1, 'LONG', 'long'] else 'SHORT'
            bt_entry = bt_row.get('entry_price', live_entry)
            slippage = abs(live_entry - bt_entry) / bt_entry * 100 if bt_entry > 0 else 0.0

            sig_status = "✅ 匹配" if live_dir == bt_dir else "❌ 偏离"
            if live_dir == bt_dir:
                aligned += 1

            print(f"{idx+1:<4} | {sym:<5} | {str(ts_utc)[:19]:<20} | {live_dir:<8} | {bt_dir:<8} | {live_entry:<12.2f} | {bt_entry:<12.2f} | {slippage:<9.3f}% | {live_pnl:<12.4f} | {sig_status}")
        else:
            print(f"{idx+1:<4} | {sym:<5} | {str(ts_utc)[:19]:<20} | {live_dir:<8} | {'N/A':<8} | {live_entry:<12.2f} | {'N/A':<12} | {'N/A':<9} | {live_pnl:<12.4f} | ⚠️ 仅实盘")

    print("-" * 135)
    print(f"匹配交易数: {matched} / {len(df_live)} ({(matched/len(df_live))*100:.1f}%) | 信号对齐数: {aligned} / {matched} ({(aligned/matched)*100:.1f}%)")

if __name__ == '__main__':
    test_fixed_audit()
