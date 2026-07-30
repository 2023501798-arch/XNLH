import sqlite3
import pandas as pd
import numpy as np

def audit_trades():
    conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn_log.row_factory = sqlite3.Row

    # Fetch all trades from trading_log.db
    tables = [t[0] for t in conn_log.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    print(f"数据库表列表: {tables}")

    if 'trades' in tables:
        trades = conn_log.execute("SELECT * FROM trades ORDER BY rowid DESC LIMIT 30").fetchall()
        print(f"找到 {len(trades)} 条实盘成交记录")
        for tr in trades[:10]:
            print(dict(tr))
    else:
        print("未找到 trades 表！")

    if 'orders' in tables:
        orders = conn_log.execute("SELECT * FROM orders ORDER BY rowid DESC LIMIT 30").fetchall()
        print(f"找到 {len(orders)} 条实盘订单记录")
        for o in orders[:10]:
            print(dict(o))

    conn_log.close()

if __name__ == '__main__':
    audit_trades()
