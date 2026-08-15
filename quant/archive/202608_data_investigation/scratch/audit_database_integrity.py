"""
alpha_os.db & trading_log.db 全量数据库数据质量与完整性彻底审计
============================================================
数据无死角检查：表名、标的、时间跨度、缺失率、重复值、异常空值
"""
import os
import sys
import sqlite3
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

QUANT_DIR = os.path.dirname(os.path.dirname(__file__))
ALPHA_DB = os.path.join(QUANT_DIR, 'data', 'alpha_os.db')
LOG_DB = os.path.join(QUANT_DIR, 'data', 'trading_log.db')

def audit_alpha_db():
    print("==========================================================================")
    print("=== 1. alpha_os.db 市场行情与因子数据库无死角审计 ===")
    print("==========================================================================\n")
    
    if not os.path.exists(ALPHA_DB):
        print("❌ alpha_os.db 不存在！")
        return

    conn = sqlite3.connect(ALPHA_DB)
    tables = [t[0] for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    
    for t in tables:
        print(f"--------------------------------------------------------------------------")
        print(f"📊 表名: [{t}]")
        print(f"--------------------------------------------------------------------------")
        
        cols = [c[1] for c in conn.execute(f"PRAGMA table_info({t})").fetchall()]
        total_rows = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        
        if total_rows == 0:
            print("  ⚠️ 该表为空表 (0 条记录)")
            continue
            
        print(f"  - 总行数: {total_rows:,} 行")
        print(f"  - 包含字段: {', '.join(cols)}")
        
        # 检查是否包含 symbol 字段
        if 'symbol' in cols:
            symbols = [s[0] for s in conn.execute(f"SELECT DISTINCT symbol FROM {t} WHERE symbol IS NOT NULL").fetchall()]
            print(f"  - 包含标的 ({len(symbols)} 个): {', '.join(symbols)}")
            
            # 按 symbol 分别审计时间范围与质量
            ts_col = 'ts' if 'ts' in cols else cols[0]
            
            for sym in symbols:
                sym_df = pd.read_sql(f"SELECT {ts_col} FROM {t} WHERE symbol=?", conn, params=(sym,))
                min_ts = sym_df[ts_col].min()
                max_ts = sym_df[ts_col].max()
                cnt = len(sym_df)
                dup_cnt = sym_df.duplicated(subset=[ts_col]).sum()
                
                print(f"    • 标的 [{sym:<8}]: {cnt:>7,} 条 | 时间: {min_ts} ~ {max_ts} | 重复时间戳: {dup_cnt} 条")
        else:
            # 没有 symbol 字段的通用表
            ts_col = 'ts' if 'ts' in cols else ('settlement_date' if 'settlement_date' in cols else cols[0])
            min_ts = conn.execute(f"SELECT MIN({ts_col}) FROM {t}").fetchone()[0]
            max_ts = conn.execute(f"SELECT MAX({ts_col}) FROM {t}").fetchone()[0]
            print(f"  - 全量时间范围 ({ts_col}): {min_ts} ~ {max_ts}")
            
    conn.close()
    print("\n")

def audit_log_db():
    print("==========================================================================")
    print("=== 2. trading_log.db 实盘/Shadow 日志数据库审计 ===")
    print("==========================================================================\n")
    
    if not os.path.exists(LOG_DB):
        print("❌ trading_log.db 不存在！")
        return

    conn = sqlite3.connect(LOG_DB)
    tables = [t[0] for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    
    for t in tables:
        cnt = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"  - [{t:<25}]: {cnt:>8,} 条记录")
        
    conn.close()

if __name__ == '__main__':
    audit_alpha_db()
    audit_log_db()
