"""
Universe Engine 数据库层
=========================
表结构:
  symbols        — 标的注册 + 当前状态
  rolling_eval   — 滚动回测评估 (30D/60D/90D)
  asset_scores   — 资产质量评分 (0~100) + 各因子明细
  state_log      — 状态转换日志 (可审计)
  daily_reports  — 每日报告
"""
import sqlite3
import json
from datetime import datetime, timezone
from typing import Optional
from .models import SymbolInfo, RollingEval, AssetQualityScore, StateTransition
from .config import _DB_PATH


def get_conn(db_path: str = None) -> sqlite3.Connection:
    if db_path is None:
        db_path = _DB_PATH
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA journal_mode=WAL')
    return conn


def init_db(db_path: str = None):
    conn = get_conn(db_path)

    conn.executescript('''
        CREATE TABLE IF NOT EXISTS symbols (
            symbol TEXT PRIMARY KEY,
            base_asset TEXT,
            stock_code TEXT,
            market TEXT,
            listing_date TEXT,
            delisting_date TEXT,
            status TEXT,
            state TEXT DEFAULT 'UNSEEN',
            state_since TEXT,
            step_size REAL,
            min_qty REAL,
            min_cost REAL,
            price_precision INTEGER,
            updated_at TEXT
        );

        CREATE TABLE IF NOT EXISTS rolling_eval (
            symbol TEXT,
            eval_date TEXT,
            window TEXT,
            trades INTEGER,
            pf REAL,
            expectancy REAL,
            win_rate REAL,
            mdd REAL,
            mae REAL,
            mfe REAL,
            signal_count INTEGER,
            decay_score REAL,
            total_return REAL,
            sharpe REAL,
            PRIMARY KEY (symbol, eval_date, window)
        );

        CREATE TABLE IF NOT EXISTS asset_scores (
            symbol TEXT,
            eval_date TEXT,
            pf_30d REAL,
            pf_60d REAL,
            pf_90d REAL,
            expectancy_30d REAL,
            expectancy_60d REAL,
            expectancy_90d REAL,
            stability REAL,
            mae_30d REAL,
            mfe_30d REAL,
            decay_score REAL,
            correlation REAL,
            pf_norm REAL,
            expectancy_norm REAL,
            stability_norm REAL,
            recent_alpha_norm REAL,
            mfe_mae_norm REAL,
            diversification_norm REAL,
            quality_score REAL,
            quality_trend REAL DEFAULT 0,
            trend_scores TEXT DEFAULT '',
            lifecycle TEXT DEFAULT 'UNKNOWN',
            lifecycle_reason TEXT DEFAULT '',
            confidence REAL DEFAULT 1.0,
            confidence_reason TEXT DEFAULT '',
            final_score REAL DEFAULT 0,
            state TEXT,
            score_breakdown TEXT,
            PRIMARY KEY (symbol, eval_date)
        );

        CREATE TABLE IF NOT EXISTS state_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT,
            from_state TEXT,
            to_state TEXT,
            reason TEXT,
            timestamp TEXT
        );

        CREATE TABLE IF NOT EXISTS daily_reports (
            report_date TEXT PRIMARY KEY,
            content TEXT,
            production_count INTEGER,
            shadow_count INTEGER,
            watch_count INTEGER,
            decay_count INTEGER,
            quarantine_count INTEGER
        );

        CREATE INDEX IF NOT EXISTS idx_rolling_symbol ON rolling_eval(symbol);
        CREATE INDEX IF NOT EXISTS idx_rolling_date ON rolling_eval(eval_date);
        CREATE INDEX IF NOT EXISTS idx_symbols_state ON symbols(state);
        CREATE INDEX IF NOT EXISTS idx_state_log_symbol ON state_log(symbol);
        CREATE INDEX IF NOT EXISTS idx_scores_symbol ON asset_scores(symbol);
        CREATE INDEX IF NOT EXISTS idx_scores_date ON asset_scores(eval_date);
    ''')

    conn.commit()
    conn.close()


# ===== Symbol CRUD =====

def upsert_symbol(info: SymbolInfo, db_path: str = None):
    conn = get_conn(db_path)
    cols = ['symbol', 'base_asset', 'stock_code', 'market', 'listing_date',
            'delisting_date', 'status', 'state', 'state_since', 'step_size',
            'min_qty', 'min_cost', 'price_precision', 'updated_at']
    vals = [info.symbol, info.base_asset, info.stock_code, info.market,
            info.listing_date, info.delisting_date, info.status,
            info.state, info.state_since, info.step_size, info.min_qty,
            info.min_cost, info.price_precision, info.updated_at]
    placeholders = ','.join(['?' for _ in vals])
    col_list = ','.join(cols)
    updates = ','.join([f"{c}=excluded.{c}" for c in cols if c != 'symbol'])
    conn.execute(
        f"INSERT INTO symbols ({col_list}) VALUES ({placeholders}) "
        f"ON CONFLICT(symbol) DO UPDATE SET {updates}",
        vals)
    conn.commit()
    conn.close()


def update_symbol_state(symbol: str, new_state: str, reason: str = '', db_path: str = None):
    update_symbol_states([(symbol, new_state, reason)], db_path)


def update_symbol_states(changes: list, db_path: str = None):
    """Apply (symbol, new_state, reason) changes in one transaction: all of them or none."""
    conn = get_conn(db_path)
    now = datetime.now(timezone.utc).isoformat()
    try:
        with conn:
            for symbol, new_state, reason in changes:
                row = conn.execute('SELECT state FROM symbols WHERE symbol=?', (symbol,)).fetchone()
                old_state = row['state'] if row else 'UNSEEN'
                conn.execute('UPDATE symbols SET state=?, state_since=? WHERE symbol=?',
                             (new_state, now, symbol))
                t = StateTransition(symbol=symbol, from_state=old_state, to_state=new_state,
                                    reason=reason, timestamp=now)
                conn.execute('INSERT INTO state_log (symbol, from_state, to_state, reason, timestamp) VALUES (?,?,?,?,?)',
                             (t.symbol, t.from_state, t.to_state, t.reason, t.timestamp))
    finally:
        conn.close()


def get_all_symbols(db_path: str = None) -> list:
    conn = get_conn(db_path)
    rows = conn.execute('SELECT * FROM symbols ORDER BY symbol').fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_symbols_by_state(state: str, db_path: str = None) -> list:
    conn = get_conn(db_path)
    rows = conn.execute('SELECT * FROM symbols WHERE state=? ORDER BY symbol', (state,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_symbol_info(symbol: str, db_path: str = None) -> Optional[dict]:
    conn = get_conn(db_path)
    clean = symbol.replace('XYZ-', '').replace('USDT', '')
    row = conn.execute(
        'SELECT * FROM symbols WHERE symbol=? OR base_asset=? OR stock_code=? '
        'OR symbol=? OR symbol=? LIMIT 1',
        (symbol, clean, clean, f"XYZ-{clean}", f"{clean}USDT")
    ).fetchone()
    conn.close()
    return dict(row) if row else None


# ===== Rolling Eval =====

def save_rolling_eval(eval: RollingEval, db_path: str = None, *, strategy_id='dual_mode_1h'):
    if strategy_id != 'dual_mode_1h' or getattr(eval, 'strategy_id', strategy_id) != 'dual_mode_1h':
        raise ValueError('Legacy rolling_eval is single-strategy; use a versioned research store for other strategies')
    conn = get_conn(db_path)
    cols = ['symbol', 'eval_date', 'window', 'trades', 'pf', 'expectancy',
            'win_rate', 'mdd', 'mae', 'mfe', 'signal_count', 'decay_score',
            'total_return', 'sharpe']
    vals = [str(eval.symbol), str(eval.eval_date), str(eval.window),
            int(eval.trades), float(eval.pf), float(eval.expectancy),
            float(eval.win_rate), float(eval.mdd), float(eval.mae),
            float(eval.mfe), int(eval.signal_count), float(eval.decay_score),
            float(eval.total_return), float(eval.sharpe)]
    placeholders = ','.join(['?' for _ in vals])
    col_list = ','.join(cols)
    conn.execute(
        f"INSERT OR REPLACE INTO rolling_eval ({col_list}) VALUES ({placeholders})",
        vals)
    conn.commit()
    conn.close()


def get_latest_eval(symbol: str, db_path: str = None) -> list:
    conn = get_conn(db_path)
    rows = conn.execute('''
        SELECT * FROM rolling_eval
        WHERE symbol=? AND eval_date=(
            SELECT MAX(eval_date) FROM rolling_eval WHERE symbol=?
        )
        ORDER BY window
    ''', (symbol, symbol)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_eval_history(symbol: str, limit: int = 10, db_path: str = None) -> list:
    """获取标的的评估历史 (最近 N 次)"""
    conn = get_conn(db_path)
    rows = conn.execute('''
        SELECT * FROM rolling_eval
        WHERE symbol=? AND window='30D'
        ORDER BY eval_date DESC LIMIT ?
    ''', (symbol, limit)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ===== Asset Quality Score =====

def save_quality_score(score: AssetQualityScore, db_path: str = None, *, strategy_id='dual_mode_1h'):
    if strategy_id != 'dual_mode_1h' or getattr(score, 'strategy_id', strategy_id) != 'dual_mode_1h':
        raise ValueError('Legacy asset_scores is single-strategy; use a versioned research store for other strategies')
    conn = get_conn(db_path)
    cols = ['symbol', 'eval_date',
            'pf_30d', 'pf_60d', 'pf_90d',
            'expectancy_30d', 'expectancy_60d', 'expectancy_90d',
            'stability', 'mae_30d', 'mfe_30d',
            'decay_score', 'correlation',
            'pf_norm', 'expectancy_norm', 'stability_norm',
            'recent_alpha_norm', 'mfe_mae_norm', 'diversification_norm',
            'quality_score', 'quality_trend', 'trend_scores',
            'lifecycle', 'lifecycle_reason',
            'confidence', 'confidence_reason', 'final_score',
            'state', 'score_breakdown']
    vals = [str(score.symbol), str(score.eval_date),
            float(score.pf_30d), float(score.pf_60d), float(score.pf_90d),
            float(score.expectancy_30d), float(score.expectancy_60d), float(score.expectancy_90d),
            float(score.stability), float(score.mae_30d), float(score.mfe_30d),
            float(score.decay_score), float(score.correlation),
            float(score.pf_norm), float(score.expectancy_norm), float(score.stability_norm),
            float(score.recent_alpha_norm), float(score.mfe_mae_norm), float(score.diversification_norm),
            float(score.quality_score), float(score.quality_trend), str(score.trend_scores),
            str(score.lifecycle), str(score.lifecycle_reason),
            float(score.confidence), str(score.confidence_reason), float(score.final_score),
            str(score.state), str(score.score_breakdown)]
    placeholders = ','.join(['?' for _ in vals])
    col_list = ','.join(cols)
    conn.execute(
        f"INSERT OR REPLACE INTO asset_scores ({col_list}) VALUES ({placeholders})",
        vals)
    conn.commit()
    conn.close()


def get_latest_scores(db_path: str = None) -> list:
    """获取所有标的的最新评分"""
    conn = get_conn(db_path)
    rows = conn.execute('''
        SELECT * FROM asset_scores
        WHERE (symbol, eval_date) IN (
            SELECT symbol, MAX(eval_date) FROM asset_scores GROUP BY symbol
        )
        ORDER BY quality_score DESC
    ''').fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_latest_score(symbol: str, db_path: str = None) -> Optional[dict]:
    conn = get_conn(db_path)
    row = conn.execute('''
        SELECT * FROM asset_scores
        WHERE symbol=? ORDER BY eval_date DESC LIMIT 1
    ''', (symbol,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_score_history(symbol: str, limit: int = 10, db_path: str = None) -> list:
    """获取标的的评分历史 (用于连续确认)"""
    conn = get_conn(db_path)
    rows = conn.execute('''
        SELECT * FROM asset_scores
        WHERE symbol=? ORDER BY eval_date DESC LIMIT ?
    ''', (symbol, limit)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ===== Daily Report =====

def save_daily_report(date: str, content: str, counts: dict, db_path: str = None):
    conn = get_conn(db_path)
    conn.execute('''
        INSERT OR REPLACE INTO daily_reports
            (report_date, content, production_count, shadow_count,
             watch_count, decay_count, quarantine_count)
        VALUES (?,?,?,?,?,?,?)
    ''', (date, content, counts.get('production', 0), counts.get('shadow', 0),
          counts.get('watch', 0), counts.get('decay', 0), counts.get('quarantine', 0)))
    conn.commit()
    conn.close()


def get_state_history(symbol: str, db_path: str = None) -> list:
    conn = get_conn(db_path)
    rows = conn.execute('''
        SELECT * FROM state_log WHERE symbol=? ORDER BY timestamp
    ''', (symbol,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]
