"""
Context Feature Store — 实时市场状态特征存储
================================================
v2.0 冻结不动。这里只记录原始特征值，不做任何加权/Score。
用未来 OOS 验证每个特征是否有预测力，再决定 Context State/Score 的形式。

五层架构:
  1. Eligibility (已有: Quality Score + Lifecycle)
  2. Context (本模块: 记录原始特征)
  3. Ranking (未来: 验证后设计)

DB 表: context_features
  主键: (symbol, eval_date)
  每个标的每个评估日一行，5 个原始特征值
"""
import sqlite3
import numpy as np
import pandas as pd
from datetime import datetime, timezone, timedelta
from typing import Optional
from .config import _DB_PATH, _STOCK_PERP_DB_PATH


# ===== 建表 =====

def init_context_table(db_path: str = None):
    """在 universe.db 中创建 context_features 表"""
    conn = sqlite3.connect(db_path or _DB_PATH)
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS context_features (
            symbol TEXT NOT NULL,
            eval_date TEXT NOT NULL,
            -- 5 个原始特征 (只读存储, 不加权)
            prev_day_ret REAL,      -- 前一日收益率 (close_{t-1}/close_{t-2} - 1)
            ema_dist REAL,          -- close 距 EMA21 的百分比
            vol_surge REAL,         -- 当日成交量 / 前 20 bar 均量
            atr_pct REAL,           -- ATR(14) / close
            trend_strength REAL,   -- (EMA9 - EMA21) / close
            -- 元数据
            close_at_eval REAL,     -- 评估日 close (供验证用)
            computed_at TEXT,       -- 计算时间戳
            PRIMARY KEY (symbol, eval_date)
        );
        CREATE INDEX IF NOT EXISTS idx_ctx_symbol ON context_features(symbol);
        CREATE INDEX IF NOT EXISTS idx_ctx_date ON context_features(eval_date);
    ''')
    conn.commit()
    conn.close()


# ===== 特征计算 =====

def _load_ohlcv(symbol: str, eval_date_ts: int, lookback_days: int = 30) -> pd.DataFrame:
    """从 stock_perp.db 加载评估日之前 lookback_days 天的 1H K线"""
    conn = sqlite3.connect(_STOCK_PERP_DB_PATH)
    start_ts = eval_date_ts - lookback_days * 86400000
    df = pd.read_sql(
        "SELECT ts, open, high, low, close, volume FROM ohlcv "
        "WHERE symbol=? AND interval='1h' AND ts < ? AND ts >= ? "
        "ORDER BY ts",
        conn, params=(symbol, eval_date_ts, start_ts))
    conn.close()
    if df.empty:
        return df
    df['ts'] = df['ts'].astype('int64')
    for col in ['open', 'high', 'low', 'close', 'volume']:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    return df


def compute_context_features(symbol: str, eval_date: str) -> Optional[dict]:
    """计算单个标的在指定日期的 5 个 Context 特征

    所有特征只用 eval_date 之前的数据 (无前视)。

    Args:
        symbol: 标的 (如 SNDKUSDT)
        eval_date: 评估日期 (YYYY-MM-DD, UTC)

    Returns:
        dict with 5 features + close_at_eval, or None if insufficient data
    """
    # eval_date 当天 00:00 UTC 的毫秒时间戳
    ed = datetime.strptime(eval_date, '%Y-%m-%d').replace(tzinfo=timezone.utc)
    eval_ts = int(ed.timestamp() * 1000)

    df = _load_ohlcv(symbol, eval_ts, lookback_days=30)
    if len(df) < 50:
        return None

    # === 1. prev_day_ret: 前一日收益率 ===
    # 用 UTC 日期分组的日 close
    df['date'] = pd.to_datetime(df['ts'], unit='ms', utc=True).dt.date
    daily = df.groupby('date')['close'].agg(['first', 'last'])
    if len(daily) < 3:
        return None
    daily['ret'] = daily['last'].pct_change()
    prev_day_ret = float(daily['ret'].iloc[-1]) if not pd.isna(daily['ret'].iloc[-1]) else 0.0

    # === 2. ema_dist: close 距 EMA21 ===
    last_close = float(df['close'].iloc[-1])
    ema21 = df['close'].ewm(span=21).mean().iloc[-1]
    ema_dist = float(last_close / ema21 - 1.0) if ema21 > 0 else 0.0

    # === 3. vol_surge: 当日成交量 / 前 20 bar 均量 ===
    vol_ma_20 = df['volume'].rolling(20).mean().iloc[-1]
    latest_vol = float(df['volume'].iloc[-1])
    vol_surge = float(latest_vol / (vol_ma_20 + 1e-9)) if vol_ma_20 > 0 else 1.0

    # === 4. atr_pct: ATR(14) / close ===
    df['tr'] = np.maximum(
        df['high'] - df['low'],
        np.maximum(
            (df['high'] - df['close'].shift(1)).abs(),
            (df['low'] - df['close'].shift(1)).abs()
        )
    )
    atr_14 = df['tr'].rolling(14).mean().iloc[-1]
    atr_pct = float(atr_14 / last_close) if last_close > 0 else 0.0

    # === 5. trend_strength: (EMA9 - EMA21) / close ===
    ema9 = df['close'].ewm(span=9).mean().iloc[-1]
    trend_strength = float((ema9 - ema21) / last_close) if last_close > 0 else 0.0

    return {
        'symbol': symbol,
        'eval_date': eval_date,
        'prev_day_ret': round(prev_day_ret, 6),
        'ema_dist': round(ema_dist, 6),
        'vol_surge': round(vol_surge, 6),
        'atr_pct': round(atr_pct, 6),
        'trend_strength': round(trend_strength, 6),
        'close_at_eval': round(last_close, 6),
        'computed_at': datetime.now(timezone.utc).isoformat(),
    }


def save_context_features(features: dict, db_path: str = None):
    """保存特征到 context_features 表"""
    conn = sqlite3.connect(db_path or _DB_PATH)
    conn.execute('''
        INSERT OR REPLACE INTO context_features
            (symbol, eval_date, prev_day_ret, ema_dist, vol_surge,
             atr_pct, trend_strength, close_at_eval, computed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        features['symbol'], features['eval_date'],
        features['prev_day_ret'], features['ema_dist'],
        features['vol_surge'], features['atr_pct'],
        features['trend_strength'], features['close_at_eval'],
        features['computed_at'],
    ))
    conn.commit()
    conn.close()


def get_context_features(symbol: str, eval_date: str, db_path: str = None) -> Optional[dict]:
    """读取单个标的单个日期的特征"""
    conn = sqlite3.connect(db_path or _DB_PATH)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        'SELECT * FROM context_features WHERE symbol=? AND eval_date=?',
        (symbol, eval_date)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_all_context_for_date(eval_date: str, db_path: str = None) -> list:
    """读取某日所有标的的特征"""
    conn = sqlite3.connect(db_path or _DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        'SELECT * FROM context_features WHERE eval_date=? ORDER BY symbol',
        (eval_date,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ===== 批量计算/回填 =====

def compute_and_save_for_date(eval_date: str, symbols: list = None, db_path: str = None):
    """为指定日期的所有标的计算并保存 Context 特征"""
    if symbols is None:
        # 从 symbols 表取所有标的
        conn = sqlite3.connect(db_path or _DB_PATH)
        symbols = [r[0] for r in conn.execute(
            'SELECT symbol FROM symbols ORDER BY symbol').fetchall()]
        conn.close()

    saved = 0
    for sym in symbols:
        features = compute_context_features(sym, eval_date)
        if features:
            save_context_features(features, db_path)
            saved += 1

    return saved


def backfill_context_features(eval_dates: list = None, db_path: str = None):
    """回填历史 Context 特征

    Args:
        eval_dates: 评估日期列表 (YYYY-MM-DD)
                    默认从 asset_scores 表已有的 eval_date 回填
    """
    init_context_table(db_path)

    if eval_dates is None:
        # 从 asset_scores 取已有评估日
        conn = sqlite3.connect(db_path or _DB_PATH)
        eval_dates = [r[0] for r in conn.execute(
            'SELECT DISTINCT eval_date FROM asset_scores ORDER BY eval_date').fetchall()]
        conn.close()

    # P# 修复 (2026-08-22 回炉): asset_scores 无记录时 eval_dates 为空列表,
    #   下面 eval_dates[0] 会 IndexError; 空列表直接提前返回。
    if not eval_dates:
        print("Context Feature Store 回填: asset_scores 无评估日, 跳过")
        return 0

    print(f"Context Feature Store 回填")
    print(f"  评估日: {len(eval_dates)} 个")
    print(f"  日期范围: {eval_dates[0]} ~ {eval_dates[-1]}")

    # 获取所有标的
    conn = sqlite3.connect(db_path or _DB_PATH)
    all_symbols = [r[0] for r in conn.execute(
        'SELECT DISTINCT symbol FROM asset_scores ORDER BY symbol').fetchall()]
    conn.close()
    print(f"  标的数: {len(all_symbols)}")

    total = 0
    for ed in eval_dates:
        saved = compute_and_save_for_date(ed, all_symbols, db_path)
        total += saved
        print(f"  {ed}: {saved}/{len(all_symbols)} 标的")

    print(f"\n  总计: {total} 条特征记录")
    return total


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == 'backfill':
        backfill_context_features()
    elif len(sys.argv) > 1 and sys.argv[1] == 'today':
        # 计算今天的特征
        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        saved = compute_and_save_for_date(today)
        print(f"Today ({today}): {saved} symbols computed")
    else:
        print("Usage:")
        print("  python -m universe.context_features backfill  # 回填历史特征")
        print("  python -m universe.context_features today     # 计算今天的特征")
