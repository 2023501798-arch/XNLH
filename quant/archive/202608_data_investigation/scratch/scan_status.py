import sqlite3
import os
import sys

sys.stdout.reconfigure(encoding='utf-8')

QUANT_DIR = os.path.dirname(os.path.dirname(__file__))

print("==========================================================================")
print("=== XNLH 量化交易系统项目全景扫描报告 ===")
print("==========================================================================\n")

# 1. alpha_os.db 扫描
alpha_db = os.path.join(QUANT_DIR, 'data', 'alpha_os.db')
if os.path.exists(alpha_db):
    print("📊 1. alpha_os.db (市场行情与因子数据库):")
    conn = sqlite3.connect(alpha_db)
    tables = [t[0] for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    for t in tables:
        cnt = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        cols = [c[1] for c in conn.execute(f"PRAGMA table_info({t})").fetchall()]
        ts_col = 'ts' if 'ts' in cols else ('settlement_date' if 'settlement_date' in cols else cols[0])
        min_ts = conn.execute(f"SELECT MIN({ts_col}) FROM {t}").fetchone()[0] if cnt > 0 else 'N/A'
        max_ts = conn.execute(f"SELECT MAX({ts_col}) FROM {t}").fetchone()[0] if cnt > 0 else 'N/A'
        print(f"   - {t:<35}: {cnt:>8,} 条 | 范围 ({ts_col}): {min_ts} ~ {max_ts}")
    conn.close()
    print()

# 2. trading_log.db 扫描
log_db = os.path.join(QUANT_DIR, 'data', 'trading_log.db')
if os.path.exists(log_db):
    print("📜 2. trading_log.db (实盘/Shadow 交易日志数据库):")
    conn = sqlite3.connect(log_db)
    tables = [t[0] for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
    for t in tables:
        cnt = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"   - {t:<30}: {cnt:>8,} 条")
    conn.close()
    print()

# 3. 核心代码模块与规则完整性
print("🛠️ 3. 系统核心代码与文件结构完整性:")
core_files = [
    "trading/signal_builder.py",
    "trading/alpha_engine.py",
    "trading/engine.py",
    "trading/exchange.py",
    "trading/risk.py",
    "trading/portfolio.py",
    "trading/strategy_config.py",
    "backtest/portfolio_engine.py",
    "control.py",
    "agent_hub_cli.py",
    "CLAUDE.md",
    "README.md"
]
for f in core_files:
    f_path = os.path.join(QUANT_DIR, f)
    exists = os.path.exists(f_path)
    size = os.path.getsize(f_path) if exists else 0
    status = f"✅ 正常 ({size:,} B)" if exists else "❌ 缺失"
    print(f"   - {f:<35}: {status}")

print("\n==========================================================================")
print("=== 扫描完成 ===")
print("==========================================================================")
