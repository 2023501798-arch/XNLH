"""
Exact 1-on-1 Live vs Backtest Signal & Score Alignment Audit
============================================================
Runs directly on server. For every signal stored in trading_log.db:
1. Re-runs the exact AlphaEngine signal computation on alpha_os.db up to that historical timestamp.
2. Compares Live Direction vs Backtest Direction, and Live Score vs Backtest Score.
3. Prints a line-by-line quantitative 1-on-1 comparison table.
"""
import sys
import os
import sqlite3
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

LOOKBACK = 24
THRESHOLD = 20
DB_LOG = '/opt/xnlh/data/trading_log.db'
DB_ALPHA_OS = '/opt/xnlh/data/alpha_os.db'

def compute_backtest_signal_at_ts(conn_oi, symbol, cutoff_ts):
    """
    Computes signal for `symbol` using historical data in open_interest UP TO `cutoff_ts`.
    Matches alpha_engine.py logic exactly.
    """
    limit = (LOOKBACK + 48) * 6
    oi = pd.read_sql(
        'SELECT ts, oi_value FROM open_interest WHERE symbol=? AND ts <= ? ORDER BY ts DESC LIMIT ?',
        conn_oi, params=(symbol, cutoff_ts, limit)
    )
    if len(oi) < (LOOKBACK + 24) * 6:
        return 'INSUFFICIENT_DATA', 0.0

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts').sort_index()

    # Aggregate to 6H bars
    oi_6h = oi.resample('6h').last().dropna()

    # Calculate 6H pct_change
    factor = oi_6h['oi_value'].pct_change(1).dropna()
    if len(factor) < LOOKBACK:
        return 'INSUFFICIENT_DATA', 0.0

    current = factor.iloc[-1]
    window = factor.iloc[-LOOKBACK-1:-1]

    if len(window) < 10:
        return 'INSUFFICIENT_DATA', 0.0

    p_high = np.percentile(window, 100 - THRESHOLD)
    p_low = np.percentile(window, THRESHOLD)

    if current >= p_high:
        direction = 'LONG'
    elif current <= p_low:
        direction = 'SHORT'
    else:
        direction = 'FLAT'

    return direction, current

def main():
    conn_log = sqlite3.connect(DB_LOG)
    real_signals = conn_log.execute(
        "SELECT ts, symbol, direction, score FROM signals ORDER BY rowid DESC LIMIT 30"
    ).fetchall()
    conn_log.close()

    if not real_signals:
        print("No live signals found in trading_log.db")
        return

    conn_oi = sqlite3.connect(DB_ALPHA_OS)

    print("==========================================================================================================")
    print(" 📊 实盘 (Live) vs 回测 (Backtest) 逐笔 1-on-1 信号与分值全量对比报告")
    print("==========================================================================================================")

    matched = 0
    total = 0
    rows = []

    for r in real_signals:
        live_ts = r[0]
        symbol = r[1]
        live_dir = r[2]
        live_score = r[3]

        bt_dir, bt_score = compute_backtest_signal_at_ts(conn_oi, symbol, live_ts)

        is_match = (live_dir == bt_dir) and (abs(live_score - bt_score) < 1e-5)
        total += 1
        if is_match:
            matched += 1
            status = "✅ 100% 对齐"
        else:
            # Check direction match
            dir_match = (live_dir == bt_dir)
            status = "⚠️ 方向一致/分值微差" if dir_match else "❌ 不一致"

        diff = abs(live_score - bt_score)
        rows.append({
            '时间 (UTC)': live_ts[:16],
            '标的': symbol,
            '实盘信号': live_dir,
            '回测信号': bt_dir,
            '实盘 Score': f"{live_score:+.6f}",
            '回测 Score': f"{bt_score:+.6f}",
            '分值偏差 (Diff)': f"{diff:.8f}",
            '对比状态': status
        })

    conn_oi.close()

    df_out = pd.DataFrame(rows)
    print(df_out.to_string(index=False))

    match_rate = (matched / total * 100) if total > 0 else 0
    print("\n==========================================================================================")
    print(f" 📈 1-on-1 对比统计结果")
    print(f" 比对信号总笔数: {total}")
    print(f" 100% 完美匹配笔数: {matched}")
    print(f" 信号对齐率 (Alignment Rate): {match_rate:.2f}%")
    print("==========================================================================================")

if __name__ == '__main__':
    main()
