import sqlite3

def fix_and_reset():
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    cursor = conn.cursor()

    # 1. 删除重复拆单交易 6a2bea53
    cursor.execute("DELETE FROM trades WHERE trade_id='6a2bea53'")
    print(f"Deleted duplicate trade 6a2bea53, rows affected: {cursor.rowcount}")

    # 2. 清除/重置熔断挂起状态
    cursor.execute("CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value REAL)")
    cursor.execute("INSERT OR REPLACE INTO shadow_state VALUES ('kill_switch_stopped', 0)")
    cursor.execute("INSERT OR REPLACE INTO shadow_state VALUES ('kill_switch_reason', '')")
    cursor.execute("INSERT OR REPLACE INTO shadow_state VALUES ('consecutive_losses', 0)")
    conn.commit()
    print("Successfully reset circuit breaker kill switch state in trading_log.db!")

    conn.close()

if __name__ == '__main__':
    fix_and_reset()
