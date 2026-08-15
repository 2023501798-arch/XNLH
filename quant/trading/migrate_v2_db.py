"""
Database Schema Migration for LLM Engine V2
"""
import sqlite3, os

DATABASES = [
    'd:/XNLH/data/trading_log.db',
    'd:/XNLH/quant/data/trading_log.db'
]

CREATE_GUARDIAN_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS llm_guardian_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    symbol TEXT NOT NULL,
    position_side TEXT NOT NULL,        -- LONG / SHORT
    entry_price REAL,
    current_price REAL,
    unrealized_pnl_pct REAL,
    action TEXT NOT NULL,               -- HEALTHY / WARNING / DANGER
    confidence REAL,
    diagnosis TEXT,                     -- 模型的微观诊断文本
    suggested_action TEXT,              -- NONE / TIGHTEN_STOP / EXIT
    executed_action TEXT NOT NULL,      -- NONE / STOP_TIGHTENED / EXIT_SUBMITTED / EXIT_REJECTED_BY_RISK
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    latency_s REAL,
    model_version TEXT,
    prompt_hash TEXT,
    raw_response TEXT,
    created_at TEXT NOT NULL
);
"""

CREATE_LLM_DECISIONS_SQL = """
CREATE TABLE IF NOT EXISTS llm_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    symbol TEXT NOT NULL,
    action TEXT NOT NULL,
    confidence REAL NOT NULL,
    reasoning TEXT NOT NULL,
    stop_loss_pct REAL,
    take_profit_pct REAL,
    market_regime TEXT,
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    latency_s REAL,
    model_version TEXT,
    prompt_hash TEXT,
    raw_response TEXT,
    created_at TEXT NOT NULL
);
"""

def migrate_db(db_path):
    if not os.path.exists(os.path.dirname(db_path)):
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    
    # 1. Create guardian table
    cur.execute(CREATE_GUARDIAN_TABLE_SQL)
    cur.execute(CREATE_LLM_DECISIONS_SQL)
    
    # 2. Check existing columns in llm_decisions
    cur.execute("PRAGMA table_info(llm_decisions)")
    cols = [r[1] for r in cur.fetchall()]
    
    for col_name, col_type in [("latency_s", "REAL"), ("model_version", "TEXT"), ("prompt_hash", "TEXT")]:
        if col_name not in cols:
            print(f"  Adding column {col_name} ({col_type}) to {db_path}::llm_decisions")
            cur.execute(f"ALTER TABLE llm_decisions ADD COLUMN {col_name} {col_type}")
            
    conn.commit()
    conn.close()
    print(f"Migration completed for {db_path}")

if __name__ == '__main__':
    for db in DATABASES:
        migrate_db(db)
