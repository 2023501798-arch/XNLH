import duckdb
db = duckdb.connect(r'D:\XNLH\_archive_2026_03_04\data_hub\market_data.duckdb', read_only=True)
r = db.execute("SELECT inst_id, bar, COUNT(*) as cnt, MAX(ts) as latest FROM klines WHERE inst_id LIKE '%BTC%' GROUP BY inst_id, bar ORDER BY inst_id, bar").fetchdf()
print(r)
db.close()
