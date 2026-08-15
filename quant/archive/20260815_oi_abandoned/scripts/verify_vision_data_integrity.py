"""
Verify Binance Vision 2021-2025 Data Integrity
===============================================
Performs 7-point physical and chronological sanity check on:
d:/XNLH/data/binance_vision_2021_2025.db
"""
import sys, os, sqlite3
import pandas as pd
from datetime import datetime, timezone

sys.stdout.reconfigure(encoding='utf-8')

DB_PATH = 'd:/XNLH/data/binance_vision_2021_2025.db'

def main():
    if not os.path.exists(DB_PATH):
        print(f"Error: {DB_PATH} does not exist yet.")
        return

    print("=" * 80)
    print("  【币安官方 2021-2025 独立数据库完整性与物理约束审计】")
    print(f"  数据库路径: {DB_PATH} ({os.path.getsize(DB_PATH)/(1024*1024):.2f} MB)")
    print("=" * 80)

    conn = sqlite3.connect(DB_PATH)

    # 1. Row counts and timestamp range
    print("\n1. 标的时序范围与数据量统计:")
    for sym in ['BTC', 'ETH']:
        k_res = conn.execute("SELECT MIN(ts), MAX(ts), COUNT(*) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
        oi_res = conn.execute("SELECT MIN(ts), MAX(ts), COUNT(*) FROM open_interest WHERE symbol=?", (sym,)).fetchone()
        
        # Check gaps in 5 years (2021-01-01 to 2025-12-31)
        df_k = pd.read_sql("SELECT ts FROM ohlcv_1h WHERE symbol=? ORDER BY ts", conn, params=(sym,))
        df_k['dt'] = pd.to_datetime(df_k['ts'])
        diffs = df_k['dt'].diff().dropna()
        gaps = (diffs > pd.Timedelta(hours=1)).sum()
        
        print(f"  • [{sym}]")
        print(f"    - K线: {k_res[0]} ~ {k_res[1]} (共 {k_res[2]:,d} 根) | 断点: {gaps} 处")
        print(f"    - OI : {oi_res[0]} ~ {oi_res[1]} (共 {oi_res[2]:,d} 条)")

    # 2. Invariant integrity
    print("\n2. 物理坏点与反常性扫描:")
    inv_hl = conn.execute("SELECT COUNT(*) FROM ohlcv_1h WHERE high < low").fetchone()[0]
    inv_p = conn.execute("SELECT COUNT(*) FROM ohlcv_1h WHERE close <= 0 OR open <= 0").fetchone()[0]
    inv_oi = conn.execute("SELECT COUNT(*) FROM open_interest WHERE oi <= 0 OR oi_value <= 0").fetchone()[0]
    inv_null = conn.execute("SELECT COUNT(*) FROM ohlcv_1h WHERE ts IS NULL OR close IS NULL").fetchone()[0]
    inv_dup = conn.execute("SELECT COUNT(*) FROM (SELECT ts, symbol, COUNT(*) FROM ohlcv_1h GROUP BY ts, symbol HAVING COUNT(*) > 1)").fetchone()[0]

    print(f"  • 价格倒挂 (High < Low)     : {inv_hl} 处 (正常: 0)")
    print(f"  • 非正价格 (Close <= 0)     : {inv_p} 处 (正常: 0)")
    print(f"  • 非正持仓 (OI <= 0)        : {inv_oi} 处 (正常: 0)")
    print(f"  • 空值 NULL 记录            : {inv_null} 处 (正常: 0)")
    print(f"  • 重复主键记录              : {inv_dup} 处 (正常: 0)")

    ok = (inv_hl == 0 and inv_p == 0 and inv_oi == 0 and inv_null == 0 and inv_dup == 0)
    print(f"\n  --> 数据完整性结论: {'✔ 100% 物理健康无损！' if ok else '❌ 存在异常！'}")
    print("=" * 80)
    conn.close()

if __name__ == '__main__':
    main()
