"""
删除 07-30 16:49 �?2 笔对账冗余记�?(RECON_HYPE / RECON_BTC)
"""
import sqlite3
import os

DB_LOCAL = 'd:/XNLH/quant/data/trading_log.db'
DB_REMOTE = '/opt/xnlh/data/trading_log.db'

def delete_recon_local():
    if os.path.exists(DB_LOCAL):
        conn = sqlite3.connect(DB_LOCAL)
        c = conn.cursor()
        res = c.execute("DELETE FROM trades WHERE trade_id LIKE 'RECON_%';")
        print(f"本地数据库已删除 {c.rowcount} 条对账冗余记�?)
        conn.commit()
        conn.close()

def delete_recon_remote():
    if os.path.exists(DB_REMOTE):
        conn = sqlite3.connect(DB_REMOTE)
        c = conn.cursor()
        res = c.execute("DELETE FROM trades WHERE trade_id LIKE 'RECON_%';")
        print(f"云端数据库已删除 {c.rowcount} 条对账冗余记�?)
        conn.commit()
        conn.close()

if __name__ == '__main__':
    delete_recon_local()
    delete_recon_remote()

