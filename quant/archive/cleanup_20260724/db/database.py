"""
交易数据库 — SQLite

存储: 交易记录、信号历史、回测运行、权益快照
替代 JSON 文件，支持查询/分析/导出

用法:
    from db import TradeDB
    db = TradeDB()  # 默认 D:/XNLH/data/trading.db
    db.record_trade(...)
    trades = db.get_trades(strategy='BTC_Trend_v1')
"""

import sqlite3
import json
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional
from contextlib import contextmanager

DEFAULT_DB_PATH = Path('D:/XNLH/data/trading.db')

SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'backtest',
    symbol TEXT NOT NULL DEFAULT 'BTC-USDT-SWAP',
    direction TEXT NOT NULL,
    entry_price REAL NOT NULL,
    exit_price REAL,
    entry_time TEXT NOT NULL,
    exit_time TEXT,
    return_pct REAL,
    exit_type TEXT,
    bars_held INTEGER DEFAULT 0,
    pos_size REAL DEFAULT 0.4,
    stop_loss REAL,
    take_profit REAL,
    reason TEXT,
    params TEXT,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'shadow',
    symbol TEXT NOT NULL DEFAULT 'BTC-USDT-SWAP',
    time TEXT NOT NULL,
    direction TEXT NOT NULL,
    confidence REAL DEFAULT 0.0,
    stop_loss REAL,
    take_profit REAL,
    reason TEXT,
    price_at_signal REAL,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS backtest_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy TEXT NOT NULL,
    symbol TEXT NOT NULL DEFAULT 'BTC-USDT-SWAP',
    timeframe TEXT NOT NULL DEFAULT '4H',
    params TEXT,
    start_date TEXT,
    end_date TEXT,
    total_bars INTEGER,
    total_return_pct REAL,
    annual_return_pct REAL,
    max_drawdown_pct REAL,
    sharpe REAL,
    calmar REAL,
    trades_count INTEGER,
    win_rate_pct REAL,
    profit_factor REAL,
    exit_types TEXT,
    discrepancy_pct REAL,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS equity_daily (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    strategy TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'backtest',
    date TEXT NOT NULL,
    equity REAL NOT NULL,
    drawdown_pct REAL DEFAULT 0.0,
    position INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_trades_strategy ON trades(strategy);
CREATE INDEX IF NOT EXISTS idx_trades_source ON trades(source);
CREATE INDEX IF NOT EXISTS idx_trades_entry_time ON trades(entry_time);
CREATE INDEX IF NOT EXISTS idx_signals_strategy ON signals(strategy);
CREATE INDEX IF NOT EXISTS idx_signals_time ON signals(time);
CREATE INDEX IF NOT EXISTS idx_equity_strategy ON equity_daily(strategy);
CREATE INDEX IF NOT EXISTS idx_equity_date ON equity_daily(date);
"""


class TradeDB:
    """交易数据库"""

    def __init__(self, db_path: str = None):
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        """初始化数据库表"""
        with self._conn() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        """数据库连接上下文管理器"""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ============================================================
    # 写入
    # ============================================================

    def record_trade(
        self,
        strategy: str,
        direction: str,
        entry_price: float,
        entry_time: str,
        exit_price: float = None,
        exit_time: str = None,
        return_pct: float = None,
        exit_type: str = None,
        bars_held: int = 0,
        pos_size: float = 0.4,
        stop_loss: float = None,
        take_profit: float = None,
        reason: str = None,
        source: str = 'backtest',
        symbol: str = 'BTC-USDT-SWAP',
        params: dict = None,
    ) -> int:
        """记录一笔交易"""
        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO trades
                   (strategy, source, symbol, direction, entry_price, exit_price,
                    entry_time, exit_time, return_pct, exit_type, bars_held,
                    pos_size, stop_loss, take_profit, reason, params)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (strategy, source, symbol, direction, entry_price, exit_price,
                 entry_time, exit_time, return_pct, exit_type, bars_held,
                 pos_size, stop_loss, take_profit, reason,
                 json.dumps(params) if params else None),
            )
            return cur.lastrowid

    def record_signal(
        self,
        strategy: str,
        time: str,
        direction: str,
        price_at_signal: float = None,
        confidence: float = 0.0,
        stop_loss: float = None,
        take_profit: float = None,
        reason: str = None,
        source: str = 'shadow',
        symbol: str = 'BTC-USDT-SWAP',
    ) -> int:
        """记录一个信号"""
        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO signals
                   (strategy, source, symbol, time, direction, confidence,
                    stop_loss, take_profit, reason, price_at_signal)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (strategy, source, symbol, time, direction, confidence,
                 stop_loss, take_profit, reason, price_at_signal),
            )
            return cur.lastrowid

    def record_backtest_run(
        self,
        strategy: str,
        params: dict,
        stats: dict,
        start_date: str = None,
        end_date: str = None,
        timeframe: str = '4H',
        symbol: str = 'BTC-USDT-SWAP',
    ) -> int:
        """记录一次回测运行"""
        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO backtest_runs
                   (strategy, symbol, timeframe, params, start_date, end_date,
                    total_bars, total_return_pct, annual_return_pct,
                    max_drawdown_pct, sharpe, calmar, trades_count,
                    win_rate_pct, profit_factor, exit_types, discrepancy_pct)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (strategy, symbol, timeframe,
                 json.dumps(params), start_date, end_date,
                 stats.get('Bars', 0),
                 stats.get('TotalRet%', 0),
                 stats.get('AnnRet%', 0),
                 stats.get('MDD%', 0),
                 stats.get('Sharpe', 0),
                 stats.get('Calmar', 0),
                 stats.get('Trades', 0),
                 stats.get('WR%', 0),
                 stats.get('PF', 0),
                 json.dumps(stats.get('ExitTypes', {})),
                 stats.get('discrepancy', 0)),
            )
            return cur.lastrowid

    def record_equity(
        self,
        strategy: str,
        date: str,
        equity: float,
        drawdown_pct: float = 0.0,
        position: int = 0,
        source: str = 'backtest',
    ) -> int:
        """记录权益快照"""
        with self._conn() as conn:
            cur = conn.execute(
                """INSERT INTO equity_daily
                   (strategy, source, date, equity, drawdown_pct, position)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (strategy, source, date, equity, drawdown_pct, position),
            )
            return cur.lastrowid

    # ============================================================
    # 批量写入
    # ============================================================

    def record_trades_from_engine(
        self,
        strategy: str,
        trades: list,
        params: dict = None,
        source: str = 'backtest',
        symbol: str = 'BTC-USDT-SWAP',
        df_index=None,
    ) -> int:
        """从引擎交易记录批量写入"""
        count = 0
        for t in trades:
            entry_idx = t.get('entry_idx', 0)
            exit_idx = t.get('exit_idx', 0)
            entry_time = str(df_index[entry_idx]) if df_index is not None and entry_idx < len(df_index) else str(entry_idx)
            exit_time = str(df_index[exit_idx]) if df_index is not None and exit_idx < len(df_index) else str(exit_idx)

            self.record_trade(
                strategy=strategy,
                direction='LONG' if t.get('direction') == 1 else 'SHORT',
                entry_price=t.get('entry_price', 0),
                entry_time=entry_time,
                exit_price=t.get('exit_price'),
                exit_time=exit_time,
                return_pct=round(t.get('return', 0) * 100, 4),
                exit_type=t.get('exit_type'),
                bars_held=t.get('bars_held', 0),
                source=source,
                symbol=symbol,
                params=params,
            )
            count += 1
        return count

    def record_equity_from_engine(
        self,
        strategy: str,
        equity_series,
        position_series=None,
        source: str = 'backtest',
    ) -> int:
        """从引擎权益曲线批量写入"""
        count = 0
        peak = 1.0
        for i, (ts, eq) in enumerate(equity_series.items()):
            peak = max(peak, eq)
            dd = (eq - peak) / peak if peak > 0 else 0
            pos = int(position_series.iloc[i]) if position_series is not None else 0
            self.record_equity(
                strategy=strategy,
                date=str(ts),
                equity=round(eq, 6),
                drawdown_pct=round(dd * 100, 4),
                position=pos,
                source=source,
            )
            count += 1
        return count

    # ============================================================
    # 查询
    # ============================================================

    def get_trades(
        self,
        strategy: str = None,
        source: str = None,
        direction: str = None,
        limit: int = 100,
    ) -> List[Dict]:
        """查询交易记录"""
        conditions = []
        params = []
        if strategy:
            conditions.append("strategy = ?")
            params.append(strategy)
        if source:
            conditions.append("source = ?")
            params.append(source)
        if direction:
            conditions.append("direction = ?")
            params.append(direction)

        where = "WHERE " + " AND ".join(conditions) if conditions else ""
        query = f"SELECT * FROM trades {where} ORDER BY entry_time DESC LIMIT ?"
        params.append(limit)

        with self._conn() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def get_signals(
        self,
        strategy: str = None,
        limit: int = 100,
    ) -> List[Dict]:
        """查询信号历史"""
        if strategy:
            query = "SELECT * FROM signals WHERE strategy = ? ORDER BY time DESC LIMIT ?"
            with self._conn() as conn:
                rows = conn.execute(query, (strategy, limit)).fetchall()
        else:
            query = "SELECT * FROM signals ORDER BY time DESC LIMIT ?"
            with self._conn() as conn:
                rows = conn.execute(query, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def get_backtest_runs(self, strategy: str = None, limit: int = 20) -> List[Dict]:
        """查询回测运行记录"""
        if strategy:
            query = "SELECT * FROM backtest_runs WHERE strategy = ? ORDER BY created_at DESC LIMIT ?"
            with self._conn() as conn:
                rows = conn.execute(query, (strategy, limit)).fetchall()
        else:
            query = "SELECT * FROM backtest_runs ORDER BY created_at DESC LIMIT ?"
            with self._conn() as conn:
                rows = conn.execute(query, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def get_trade_stats(self, strategy: str = None) -> Dict:
        """交易统计汇总"""
        where = "WHERE strategy = ?" if strategy else ""
        params = (strategy,) if strategy else ()

        with self._conn() as conn:
            row = conn.execute(f"""
                SELECT
                    COUNT(*) as total_trades,
                    SUM(CASE WHEN return_pct > 0 THEN 1 ELSE 0 END) as wins,
                    SUM(CASE WHEN return_pct <= 0 THEN 1 ELSE 0 END) as losses,
                    AVG(return_pct) as avg_return,
                    SUM(CASE WHEN return_pct > 0 THEN return_pct ELSE 0 END) as total_win_pct,
                    SUM(CASE WHEN return_pct <= 0 THEN return_pct ELSE 0 END) as total_loss_pct,
                    MAX(return_pct) as best_trade,
                    MIN(return_pct) as worst_trade,
                    AVG(bars_held) as avg_hold
                FROM trades {where}
            """, params).fetchone()

            if row is None or row['total_trades'] == 0:
                return {'total_trades': 0}

            total = row['total_trades']
            wins = row['wins'] or 0
            return {
                'total_trades': total,
                'wins': wins,
                'losses': row['losses'] or 0,
                'win_rate': round(wins / total * 100, 1) if total > 0 else 0,
                'avg_return_pct': round(row['avg_return'] or 0, 4),
                'total_win_pct': round(row['total_win_pct'] or 0, 2),
                'total_loss_pct': round(row['total_loss_pct'] or 0, 2),
                'profit_factor': round(
                    abs((row['total_win_pct'] or 0) / (row['total_loss_pct'] or 1)), 2
                ),
                'best_trade_pct': round(row['best_trade'] or 0, 2),
                'worst_trade_pct': round(row['worst_trade'] or 0, 2),
                'avg_hold_bars': round(row['avg_hold'] or 0, 1),
            }

    # ============================================================
    # 维护
    # ============================================================

    def count(self, table: str = 'trades') -> int:
        """统计记录数"""
        with self._conn() as conn:
            row = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
            return row[0]

    def clear(self, table: str = 'trades', strategy: str = None):
        """清空表数据"""
        with self._conn() as conn:
            if strategy:
                conn.execute(f"DELETE FROM {table} WHERE strategy = ?", (strategy,))
            else:
                conn.execute(f"DELETE FROM {table}")

    def tables(self) -> List[str]:
        """列出所有表"""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
            return [r['name'] for r in rows]
