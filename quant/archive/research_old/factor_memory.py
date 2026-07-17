"""
因子记忆系统
记录每次因子测试结果，避免重复计算。
"""
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional

DB_PATH = Path('D:/XNLH/data/factor_memory.db')

SCHEMA = """
CREATE TABLE IF NOT EXISTS tests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    feature TEXT NOT NULL,
    market TEXT NOT NULL,
    fwd_period INTEGER NOT NULL,
    ic REAL,
    p_value REAL,
    n_samples INTEGER,
    status TEXT DEFAULT 'untested',
    hypothesis TEXT,
    notes TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    UNIQUE(feature, market, fwd_period)
);
CREATE INDEX IF NOT EXISTS idx_tests_feature ON tests(feature);
CREATE INDEX IF NOT EXISTS idx_tests_market ON tests(market);
CREATE INDEX IF NOT EXISTS idx_tests_status ON tests(status);
"""

class FactorMemory:
    def __init__(self, db_path=None):
        self.db_path = Path(db_path) if db_path else DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.executescript(SCHEMA)
        conn.close()

    def _conn(self):
        return sqlite3.connect(str(self.db_path))

    def record(self, feature, market, fwd_period, ic=None, p_value=None,
               n_samples=None, status='untested', hypothesis=None, notes=None):
        conn = self._conn()
        conn.execute(
            "INSERT OR REPLACE INTO tests (feature,market,fwd_period,ic,p_value,n_samples,status,hypothesis,notes) VALUES (?,?,?,?,?,?,?,?,?)",
            (feature, market, fwd_period, ic, p_value, n_samples, status, hypothesis, notes))
        conn.commit()
        conn.close()

    def already_tested(self, feature, market, fwd_period):
        conn = self._conn()
        row = conn.execute("SELECT 1 FROM tests WHERE feature=? AND market=? AND fwd_period=?",
                          (feature, market, fwd_period)).fetchone()
        conn.close()
        return row is not None

    def get_significant(self, min_ic=0.03, max_p=0.05):
        conn = self._conn()
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM tests WHERE ABS(ic)>=? AND p_value<=? ORDER BY ABS(ic) DESC",
                           (min_ic, max_p)).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def summary(self):
        conn = self._conn()
        total = conn.execute("SELECT COUNT(*) FROM tests").fetchone()[0]
        sig = conn.execute("SELECT COUNT(*) FROM tests WHERE p_value<0.05 AND ABS(ic)>=0.03").fetchone()[0]
        passed = conn.execute("SELECT COUNT(*) FROM tests WHERE status='PASS'").fetchone()[0]
        failed = conn.execute("SELECT COUNT(*) FROM tests WHERE status='FAIL'").fetchone()[0]
        markets = [m[0] for m in conn.execute("SELECT DISTINCT market FROM tests").fetchall()]
        conn.close()
        return {'total': total, 'significant': sig, 'passed': passed, 'failed': failed, 'markets': markets}

    def format_summary(self):
        s = self.summary()
        mkts = ', '.join(s['markets'])
        return (
            'Factor Memory Summary:\n'
            f'  Total tests: {s["total"]}\n'
            f'  Significant: {s["significant"]}\n'
            f'  Passed: {s["passed"]}\n'
            f'  Failed: {s["failed"]}\n'
            f'  Markets: {mkts}'
        )
