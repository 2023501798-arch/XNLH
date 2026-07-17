"""
数据库管理模块

使用 DuckDB 存储交易数据
"""

import duckdb
import pandas as pd
from pathlib import Path
from datetime import datetime
from typing import List, Dict, Optional, Tuple
from contextlib import contextmanager


class Database:
    """DuckDB 数据库管理"""

    def __init__(self, db_path: str = None):
        if db_path is None:
            db_path = str(Path(__file__).parent / "quant.db")
        self.db_path = db_path
        self._init_db()

    @contextmanager
    def _get_conn(self):
        """获取数据库连接（上下文管理器，带重试）"""
        import time
        max_retries = 3
        for attempt in range(max_retries):
            try:
                conn = duckdb.connect(self.db_path)
                try:
                    yield conn
                finally:
                    conn.close()
                return
            except Exception as e:
                if attempt < max_retries - 1:
                    time.sleep(0.5)
                else:
                    raise

    def _init_db(self):
        """初始化数据库表"""
        with self._get_conn() as conn:
            # K线数据
            conn.execute("""
                CREATE TABLE IF NOT EXISTS klines (
                    inst_id VARCHAR,
                    bar VARCHAR,
                    ts TIMESTAMP,
                    open DOUBLE,
                    high DOUBLE,
                    low DOUBLE,
                    close DOUBLE,
                    vol DOUBLE,
                    PRIMARY KEY (inst_id, bar, ts)
                )
            """)

            # 信号数据
            conn.execute("""
                CREATE TABLE IF NOT EXISTS signals (
                    id INTEGER PRIMARY KEY,
                    ts TIMESTAMP,
                    inst_id VARCHAR,
                    direction INTEGER,
                    reason VARCHAR,
                    confidence DOUBLE,
                    entry_price DOUBLE,
                    stop_loss DOUBLE,
                    take_profit DOUBLE
                )
            """)

            # 交易数据
            conn.execute("""
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY,
                    ts TIMESTAMP,
                    inst_id VARCHAR,
                    side VARCHAR,
                    entry_price DOUBLE,
                    exit_price DOUBLE,
                    size DOUBLE,
                    pnl DOUBLE,
                    pnl_pct DOUBLE,
                    exit_type VARCHAR,
                    bars_held INTEGER
                )
            """)

            # 权益数据
            conn.execute("""
                CREATE TABLE IF NOT EXISTS equity (
                    ts TIMESTAMP PRIMARY KEY,
                    equity DOUBLE,
                    drawdown DOUBLE
                )
            """)

            # 状态数据
            conn.execute("""
                CREATE TABLE IF NOT EXISTS state (
                    key VARCHAR PRIMARY KEY,
                    value VARCHAR,
                    updated_at TIMESTAMP
                )
            """)

    def insert_kline(self, inst_id: str, bar: str, ts: datetime,
                     open_p: float, high: float, low: float, close: float, vol: float):
        """插入K线数据"""
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO klines (inst_id, bar, ts, open, high, low, close, vol)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, [inst_id, bar, ts, open_p, high, low, close, vol])

    def insert_signal(self, ts: datetime, inst_id: str, direction: int,
                      reason: str, confidence: float, entry_price: float,
                      stop_loss: float, take_profit: float):
        """插入信号数据"""
        import uuid
        with self._get_conn() as conn:
            # 生成唯一 ID
            signal_id = int(uuid.uuid4().int % 1_000_000_000)
            conn.execute("""
                INSERT INTO signals (id, ts, inst_id, direction, reason, confidence, entry_price, stop_loss, take_profit)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [signal_id, ts, inst_id, direction, reason, confidence, entry_price, stop_loss, take_profit])

    def insert_trade(self, ts: datetime, inst_id: str, side: str,
                     entry_price: float, exit_price: float, size: float,
                     pnl: float, pnl_pct: float, exit_type: str, bars_held: int):
        """插入交易数据"""
        with self._get_conn() as conn:
            conn.execute("""
                INSERT INTO trades (ts, inst_id, side, entry_price, exit_price, size, pnl, pnl_pct, exit_type, bars_held)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, [ts, inst_id, side, entry_price, exit_price, size, pnl, pnl_pct, exit_type, bars_held])

    def insert_equity(self, ts: datetime, equity: float, drawdown: float):
        """插入权益数据"""
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO equity (ts, equity, drawdown)
                VALUES (?, ?, ?)
            """, [ts, equity, drawdown])

    def get_klines(self, inst_id: str, bar: str, limit: int = 1000) -> pd.DataFrame:
        """获取K线数据"""
        with self._get_conn() as conn:
            df = conn.execute("""
                SELECT ts, open, high, low, close, vol
                FROM klines
                WHERE inst_id = ? AND bar = ?
                ORDER BY ts DESC
                LIMIT ?
            """, [inst_id, bar, limit]).fetchdf()
        return df.sort_values('ts').reset_index(drop=True)

    def get_signals(self, limit: int = 100) -> List[Dict]:
        """获取信号数据"""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM signals ORDER BY ts DESC LIMIT ?
            """, [limit]).fetchall()
        return rows

    def get_trades(self, limit: int = 100) -> List[Dict]:
        """获取交易数据"""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM trades ORDER BY ts DESC LIMIT ?
            """, [limit]).fetchall()
        return rows

    def get_equity(self, limit: int = 1000) -> List[Tuple]:
        """获取权益数据"""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT ts, equity, drawdown FROM equity ORDER BY ts DESC LIMIT ?
            """, [limit]).fetchall()
        return rows

    def get_state(self, key: str) -> Optional[str]:
        """获取状态值"""
        with self._get_conn() as conn:
            row = conn.execute("""
                SELECT value FROM state WHERE key = ?
            """, [key]).fetchone()
        return row[0] if row else None

    def set_state(self, key: str, value: str):
        """设置状态值"""
        with self._get_conn() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO state (key, value, updated_at)
                VALUES (?, ?, ?)
            """, [key, value, datetime.now()])

    def get_trade_stats(self) -> Dict:
        """获取交易统计"""
        with self._get_conn() as conn:
            total = conn.execute("SELECT COUNT(*) FROM trades").fetchone()[0]
            wins = conn.execute("SELECT COUNT(*) FROM trades WHERE pnl > 0").fetchone()[0]
            losses = conn.execute("SELECT COUNT(*) FROM trades WHERE pnl <= 0").fetchone()[0]
            avg_win = conn.execute("SELECT AVG(pnl_pct) FROM trades WHERE pnl > 0").fetchone()[0] or 0
            avg_loss = conn.execute("SELECT AVG(pnl_pct) FROM trades WHERE pnl <= 0").fetchone()[0] or 0
            max_dd = conn.execute("SELECT MIN(drawdown) FROM equity").fetchone()[0] or 0

        return {
            'total_trades': total,
            'wins': wins,
            'losses': losses,
            'win_rate': wins / total * 100 if total > 0 else 0,
            'avg_win': avg_win * 100,
            'avg_loss': avg_loss * 100,
            'profit_factor': abs(avg_win / avg_loss) if avg_loss != 0 else 0,
            'max_drawdown': max_dd * 100,
        }
