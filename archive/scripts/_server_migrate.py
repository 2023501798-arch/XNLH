"""
服务器端一次性时间戳迁移: T 格式 -> 空格格式 (部署时由 deploy.py 上传并执行)。
先备份 (sqlite backup API), 再删孪生行, 再转换残留。
"""
import sqlite3

SRC = "/opt/xnlh/data/alpha_os.db"
BAK = "/opt/xnlh/data/alpha_os_db_pre_tsfix_server.db"

s = sqlite3.connect(SRC)
d = sqlite3.connect(BAK)
s.backup(d)
d.close()
print("backup ->", BAK)

c = s.cursor()
n_before = c.execute("SELECT COUNT(*) FROM ohlcv_1h WHERE ts LIKE '%T%'").fetchone()[0]
c.execute(
    "DELETE FROM ohlcv_1h WHERE ts LIKE '%T%' AND EXISTS "
    "(SELECT 1 FROM ohlcv_1h o2 WHERE o2.ts = replace(ohlcv_1h.ts,'T',' ') "
    "AND o2.symbol = ohlcv_1h.symbol)")
s.commit()
twins = c.rowcount
c.execute("UPDATE ohlcv_1h SET ts = replace(ts,'T',' ') WHERE ts LIKE '%T%'")
s.commit()
n_after = c.execute("SELECT COUNT(*) FROM ohlcv_1h WHERE ts LIKE '%T%'").fetchone()[0]
dup = c.execute(
    "SELECT COUNT(*) FROM (SELECT ts,symbol,COUNT(*) n FROM ohlcv_1h "
    "GROUP BY ts,symbol HAVING n>1)").fetchone()[0]
print(f"migrated: T_rows_before={n_before} twins_removed={twins} "
      f"T_rows_after={n_after} dup_pairs={dup}")
s.close()
