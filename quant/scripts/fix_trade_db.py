"""
修复数据库中 baafee9d 交易�?pnl_pct �?"""
import sqlite3

DB_REMOTE = '/opt/xnlh/data/trading_log.db'

def fix():
    conn = sqlite3.connect(DB_REMOTE)
    c = conn.cursor()
    # 计算实际 pnl_pct: (55.867 / 54.805 - 1) = 0.019377793996898132
    actual_pnl_pct = (55.867 / 54.805) - 1.0
    c.execute("UPDATE trades SET pnl_pct = ? WHERE trade_id = 'baafee9d';", (actual_pnl_pct,))
    print(f"已成功修�?baafee9d pnl_pct �?{actual_pnl_pct:+.6f}")
    conn.commit()
    conn.close()

if __name__ == '__main__':
    fix()

