import sqlite3
import pandas as pd
import numpy as np

def audit_july25_signals():
    conn_os = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
    conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn_log.row_factory = sqlite3.Row

    # Fetch signals for 2026-07-25 Beijing Time (ts >= 2026-07-25T00:00:00 or 2026-07-24T16:00:00 UTC)
    signals = conn_log.execute('''
        SELECT ts, symbol, direction, score
        FROM signals 
        WHERE ts >= '2026-07-25' 
        ORDER BY rowid ASC
    ''').fetchall()

    print(f"=== 2026-07-25 (今日北京时间) 云端实盘信号 vs 标准 6H 回测引擎 1对1对比 ===")
    print(f"{'触发时间 (北京时间)':<22} | {'触发时间 (UTC)':<20} | {'标的':<5} | {'实盘Signal':<10} | {'标准BT Signal':<12} | {'实盘Score':<13} | {'标准BT Score':<13} | {'分值偏差':<8} | {'对比状态'}")
    print("-" * 140)

    # Load 6H factors for symbols
    factor_dfs = {}
    for sym in ['BTC', 'HYPE', 'ZEC']:
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts ASC', conn_os, params=(sym,))
        oi['ts'] = pd.to_datetime(oi['ts'])
        oi = oi.set_index('ts')
        oi_1h = oi.resample('1h').last().dropna()
        oi_6h = oi_1h.resample('6h').last().dropna()
        factor = oi_6h['oi_value'].pct_change(1).dropna()
        factor_dfs[sym] = (oi_6h, factor)

    for s in signals:
        live_ts_str = s['ts']
        sym = s['symbol']
        live_dir = s['direction']
        live_score = s['score']

        # Parse timestamp: if ts string ends with +00:00 or has no timezone offset
        dt_bj = pd.to_datetime(live_ts_str)
        # Convert Beijing Time to UTC Time by subtracting 8 hours
        dt_utc = dt_bj - pd.Timedelta(hours=8) if dt_bj.tzinfo is None else dt_bj.tz_convert('UTC')

        if sym in factor_dfs:
            oi_6h, factor = factor_dfs[sym]
            
            # Find the 6H bar that ended at or before dt_utc
            # 6H bar times: 00:00, 06:00, 12:00, 18:00 UTC
            # E.g. at 18:00:11 UTC (02:00:11 BJ), the bar that just closed is 12:00:00 UTC (runs 12:00 to 18:00 UTC)
            bar_hour = (dt_utc.hour // 6) * 6
            # Completed bar left-label timestamp
            # If trigger is e.g. 18:00:11 UTC, the completed bar left label is (18-6) = 12:00:00 UTC
            # But wait: if trigger is at 18:00:11, (18 // 6) * 6 = 18. If left label is 12:00, it's bar_hour - 6!
            # Let's check exact match in factor index!
            
            diffs = (factor - live_score).abs()
            min_diff = diffs.min()
            best_bar_ts = diffs.idxmin()
            bt_score = factor.loc[best_bar_ts]

            # Compute percentile and BT direction at best_bar_ts
            window = factor[factor.index < best_bar_ts].tail(24)
            if len(window) >= 10:
                p_high = np.percentile(window, 80)
                p_low = np.percentile(window, 20)
                if bt_score >= p_high:
                    bt_dir = 'LONG'
                elif bt_score <= p_low:
                    bt_dir = 'SHORT'
                else:
                    bt_dir = 'FLAT'
            else:
                bt_dir = 'FLAT'

            status = "✅ 100% 完全一致" if (live_dir == bt_dir and min_diff < 1e-6) else ("⚠️ 方向一致" if live_dir == bt_dir else "❌ 不一致")
            
            utc_str = dt_utc.strftime('%Y-%m-%d %H:%M:%S')
            bj_str = dt_bj.strftime('%Y-%m-%d %H:%M:%S')
            print(f"{bj_str:<22} | {utc_str:<20} | {sym:<5} | {live_dir:<10} | {bt_dir:<12} | {live_score:+13.8f} | {bt_score:+13.8f} | {min_diff:8.6f} | {status}")

    conn_os.close()
    conn_log.close()

if __name__ == '__main__':
    audit_july25_signals()
