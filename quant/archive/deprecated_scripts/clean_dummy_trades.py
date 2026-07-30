import sqlite3

def clean_trades():
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    cursor = conn.cursor()

    # 删除要清理的硬编码测试/空测试记录
    target_ids = [
        'RECON_BTC_20260725_071744',
        'RECON_HYPE_20260722_121831',
        'RECON_ZEC_20260722_224237',
        '392ab9f5',  # 15:02 手动开平的废单
    ]

    for t_id in target_ids:
        cursor.execute("DELETE FROM trades WHERE trade_id=?", (t_id,))
        print(f"Deleted test trade_id '{t_id}', rows affected: {cursor.rowcount}")

    # 同时清理 pnl 为 NULL/NaN 的脏数据
    cursor.execute("DELETE FROM trades WHERE pnl IS NULL")
    print(f"Deleted NULL pnl trades, rows affected: {cursor.rowcount}")

    conn.commit()
    conn.close()
    print("Clean up completed successfully!")

if __name__ == '__main__':
    clean_trades()
