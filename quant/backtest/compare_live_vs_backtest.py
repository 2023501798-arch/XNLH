"""
================================================================================
  实盘 vs 回测 1对1 自动化全量对比与对账审计模块 (Backtest System Live Audit Module)
================================================================================
用法:
  python backtest/compare_live_vs_backtest.py
  或在回测脚本中 import:
  from backtest.compare_live_vs_backtest import run_live_vs_backtest_audit
"""

import sys
import os
import sqlite3
import pandas as pd
import numpy as np

current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.abspath(os.path.join(current_dir, '..'))
if parent_dir not in sys.path:
    sys.path.insert(0, parent_dir)
if '/opt/xnlh' not in sys.path:
    sys.path.insert(0, '/opt/xnlh')

from backtest.engine import SLTPEngine

def run_live_vs_backtest_audit():
    print("========================================================================================================================")
    print("                      【XNLH 实盘 vs 回测 1对1 自动化全量对比审计报告】")
    print("========================================================================================================================")

    candidates_log = [
        '/opt/xnlh/data/trading_log.db',
        'd:/XNLH/data/trading_log.db',
        os.path.join(parent_dir, 'data', 'trading_log.db'),
        os.path.join(os.path.dirname(parent_dir), 'data', 'trading_log.db')
    ]
    log_db_path = None
    for p in candidates_log:
        if os.path.exists(p):
            try:
                c = sqlite3.connect(p)
                res = c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='trades'").fetchone()
                c.close()
                if res:
                    log_db_path = p
                    break
            except:
                pass
    if not log_db_path:
        log_db_path = 'd:/XNLH/data/trading_log.db'

    candidates_os = [
        '/opt/xnlh/data/alpha_os.db',
        'd:/XNLH/data/alpha_os.db',
        os.path.join(parent_dir, 'data', 'alpha_os.db'),
        os.path.join(os.path.dirname(parent_dir), 'data', 'alpha_os.db')
    ]
    os_db_path = None
    for p in candidates_os:
        if os.path.exists(p):
            try:
                c = sqlite3.connect(p)
                res = c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='open_interest'").fetchone()
                c.close()
                if res:
                    os_db_path = p
                    break
            except:
                pass
    if not os_db_path:
        os_db_path = 'd:/XNLH/data/alpha_os.db'

    if not os.path.exists(log_db_path) or not os.path.exists(os_db_path):
        print(f"[ERROR] 数据库文件不存在，请检查路径: {log_db_path}, {os_db_path}")
        return

    # 1. 读取实盘交易
    conn_log = sqlite3.connect(log_db_path)
    df_live = pd.read_sql('SELECT trade_id, symbol, direction, entry_price, exit_price, pnl, pnl_pct, reason, ts, entry_time, exit_time, signal_period FROM trades ORDER BY rowid ASC', conn_log)
    conn_log.close()

    if len(df_live) == 0:
        print("实盘数据库 `trades` 表中暂无已结交易记录。")
        return

    # 2. 读取回测基础数据并运行 SLTPEngine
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
    engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, pos_size=0.33, fee=0.0005, slippage=0.0001, max_hold=4)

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
            exit_idx = t_dict.get('exit_idx')
            if entry_idx is not None and entry_idx < len(data):
                entry_utc = data.index[entry_idx]
                exit_utc = data.index[exit_idx] if (exit_idx is not None and exit_idx < len(data)) else entry_utc
                t_dict['symbol'] = sym
                t_dict['entry_utc'] = entry_utc
                t_dict['exit_utc'] = exit_utc
                bt_trades_list.append(t_dict)

    df_bt = pd.DataFrame(bt_trades_list)

    # 3. 逐笔对局匹配
    print(f"实盘已结交易: {len(df_live)} 笔  |  回测对应交易: {len(df_bt)} 笔\n")
    print(f"{'序号':<4} | {'标的':<5} | {'实盘平仓时间(UTC)':<19} | {'实盘方向':<6} | {'回测方向':<6} | {'实盘进场价':<10} | {'回测进场价':<10} | {'真实滑点%':<8} | {'实盘PnL(U)':<10} | {'平仓原因对比':<26} | {'匹配状态'}")
    print("-" * 150)

    matched_count = 0
    signal_matched_count = 0
    total_slippage = []
    live_total_pnl = 0

    for idx, row in df_live.iterrows():
        sym = row['symbol']
        live_dir = row['direction'].upper()
        live_entry = row['entry_price']
        live_pnl = row['pnl'] if pd.notnull(row['pnl']) else 0.0
        live_reason = row['reason'] or ''

        live_total_pnl += live_pnl

        # 解析平仓时间 (UTC)
        ts_utc = pd.to_datetime(row['ts']).tz_localize(None) if pd.to_datetime(row['ts']).tzinfo else pd.to_datetime(row['ts'])

        # 匹配回测中平仓时间在 ±6 小时内的同一标的交易
        bt_sub = df_bt[df_bt['symbol'] == sym].copy()
        if len(bt_sub) > 0:
            bt_sub['time_diff'] = (bt_sub['exit_utc'] - ts_utc).abs()
            match_bt = bt_sub[bt_sub['time_diff'] <= pd.Timedelta(hours=6)]
        else:
            match_bt = pd.DataFrame()

        if len(match_bt) > 0:
            matched_count += 1
            bt_row = match_bt.sort_values('time_diff').iloc[0]
            bt_dir_val = bt_row.get('direction', 1)
            bt_dir = 'LONG' if bt_dir_val in [1, 'LONG', 'long'] else 'SHORT'
            bt_entry = bt_row.get('entry_price', live_entry)
            bt_reason = str(bt_row.get('exit_type', ''))

            # 计算滑点 (百分比)
            slippage = abs(live_entry - bt_entry) / bt_entry * 100 if bt_entry > 0 else 0.0
            total_slippage.append(slippage)

            sig_status = "✅ 匹配" if live_dir == bt_dir else "❌ 偏离"
            sig_status = "[MATCHED]" if live_dir == bt_dir else "[MISMATCH]"
            if live_dir == bt_dir:
                signal_matched_count += 1

            reason_str = f"{live_reason[:12]} vs {bt_reason[:12]}"
            print(f"{idx+1:<4} | {sym:<5} | {str(ts_utc)[:19]:<19} | {live_dir:<8} | {bt_dir:<8} | {live_entry:<12.2f} | {bt_entry:<12.2f} | {slippage:<9.3f}% | {live_pnl:<12.4f} | {reason_str:<28} | {sig_status}")
        else:
            print(f"{idx+1:<4} | {sym:<5} | {str(ts_utc)[:19]:<19} | {live_dir:<8} | {'N/A':<8} | {live_entry:<12.2f} | {'N/A':<12} | {'N/A':<9} | {live_pnl:<12.4f} | {live_reason[:26]:<28} | [UNMATCHED]")

    print("-" * 150)
    print("\n>>> 【审计结论与统计分析】:")
    print(f"  1. 交易匹配率 (Trade Matching Rate)  : {matched_count} / {len(df_live)} ({(matched_count/len(df_live))*100:.1f}%)")
    print(f"  2. 信号方向对齐率 (Signal Accuracy)  : {signal_matched_count} / {matched_count} ({(signal_matched_count/matched_count)*100:.1f}%)" if matched_count > 0 else "")
    if total_slippage:
        print(f"  3. 真实平均开仓滑点 (True Mean Slippage)  : {np.mean(total_slippage):.4f}%")
        print(f"  4. 真实最大开仓滑点 (True Max Slippage)   : {np.max(total_slippage):.4f}%")
    print(f"  5. 实盘累计净收益 (Live Total PnL)        : {live_total_pnl:+.4f} USDT")
    print("========================================================================================================\n")

if __name__ == '__main__':
    run_live_vs_backtest_audit()
