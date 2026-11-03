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
import os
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
            -- 新增只读特征: 方向效率 (Efficiency Ratio)
            er_24 REAL,             -- 方向效率 |C_t - C_{t-24}| / sum(|C_j - C_{j-1}|)
            er_valid INTEGER,       -- 数据有效性: 1 为有效, 0 为无效 (缺口/分母为0/样本不足)
            er_window INTEGER,      -- 窗口长度 (默认 24)
            er_version TEXT,        -- 特征算法版本 (如 'v1.0')
            -- 元数据
            close_at_eval REAL,     -- 评估日 close (供验证用)
            computed_at TEXT,       -- 计算时间戳
            PRIMARY KEY (symbol, eval_date)
        );
        CREATE INDEX IF NOT EXISTS idx_ctx_symbol ON context_features(symbol);
        CREATE INDEX IF NOT EXISTS idx_ctx_date ON context_features(eval_date);
    ''')
    # 动态平滑迁移已有表结构
    cols = [r[1] for r in conn.execute("PRAGMA table_info(context_features)").fetchall()]
    if 'er_24' not in cols:
        conn.execute("ALTER TABLE context_features ADD COLUMN er_24 REAL")
    if 'er_valid' not in cols:
        conn.execute("ALTER TABLE context_features ADD COLUMN er_valid INTEGER DEFAULT 0")
    if 'er_window' not in cols:
        conn.execute("ALTER TABLE context_features ADD COLUMN er_window INTEGER DEFAULT 24")
    if 'er_version' not in cols:
        conn.execute("ALTER TABLE context_features ADD COLUMN er_version TEXT DEFAULT 'v1.0'")
    conn.commit()
    conn.close()


# ===== 特征计算 =====

def _load_ohlcv(symbol: str, eval_date_ts: int, lookback_days: int = 30) -> pd.DataFrame:
    """从 hyperliquid_1h.db / stock_perp.db 加载评估日之前 lookback_days 天的 1H K线"""
    if not os.path.exists(_STOCK_PERP_DB_PATH):
        return pd.DataFrame()

    from quant.hl.symbols import get_symbol_resolver
    resolver = get_symbol_resolver()
    hl_sym = resolver.to_hl_symbol(symbol)
    clean_sym = resolver.from_hl_symbol(symbol)

    ed_dt = datetime.fromtimestamp(eval_date_ts / 1000, tz=timezone.utc)
    st_dt = ed_dt - timedelta(days=lookback_days)
    ed_str = ed_dt.strftime('%Y-%m-%d %H:%M:%S')
    st_str = st_dt.strftime('%Y-%m-%d %H:%M:%S')
    start_ts = eval_date_ts - lookback_days * 86400000

    conn = sqlite3.connect(_STOCK_PERP_DB_PATH)
    cursor = conn.cursor()
    tables = [r[0] for r in cursor.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]

    df = pd.DataFrame()
    if 'ohlcv_1h' in tables:
        candidates = list(dict.fromkeys([hl_sym, symbol, clean_sym, f"{clean_sym}USDT"]))
        placeholders = ','.join(['?' for _ in candidates])
        df = pd.read_sql(
            f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
            f"WHERE symbol IN ({placeholders}) AND ts < ? AND ts >= ? ORDER BY ts",
            conn, params=(*candidates, ed_str, st_str)
        )
    elif 'ohlcv' in tables:
        candidates = list(dict.fromkeys([symbol, f"{clean_sym}USDT", clean_sym]))
        placeholders = ','.join(['?' for _ in candidates])
        df = pd.read_sql(
            f"SELECT ts, open, high, low, close, volume FROM ohlcv "
            f"WHERE symbol IN ({placeholders}) AND interval='1h' AND ts < ? AND ts >= ? ORDER BY ts",
            conn, params=(*candidates, eval_date_ts, start_ts)
        )
    conn.close()

    if df.empty:
        return df

    if pd.api.types.is_numeric_dtype(df['ts']):
        df['ts'] = df['ts'].astype('int64')
    else:
        df['ts'] = pd.to_datetime(df['ts'], utc=True).values.astype('int64') // 10**6
    for col in ['open', 'high', 'low', 'close', 'volume']:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    return df


def compute_context_features(symbol: str, eval_date: str, *, ohlcv=None) -> Optional[dict]:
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

    if ohlcv is None:
        df = _load_ohlcv(symbol, eval_ts, lookback_days=30)
    else:
        df = ohlcv.copy()
        ts = pd.to_datetime(df['ts'], utc=True)
        df = df[(ts >= pd.Timestamp(ed) - pd.Timedelta(days=30)) & (ts < pd.Timestamp(ed))].copy()
        df['ts'] = pd.to_datetime(df['ts'], utc=True).astype('int64') // 10**6
        df = df.sort_values('ts').reset_index(drop=True)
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

    # === 6. er_24: 方向效率 (24 根有效已收盘 1H bar) ===
    # ER_24 = |C_t - C_{t-24}| / sum_{j=t-23}^t |C_j - C_{j-1}|
    # 严格使用评估时间戳前已收盘的 1H K 线, 缺口/分母为0/数据不足时不以 0 代替, 标记为无效
    er_window = 24
    er_version = 'v1.0'
    er_24 = None
    er_valid = 0

    valid_df = df[['ts', 'close']].dropna().sort_values('ts')
    if len(valid_df) >= er_window + 1:
        recent_bars = valid_df.iloc[-(er_window + 1):]
        ts_diff_hours = (recent_bars['ts'].diff() / 3600000.0).iloc[1:]
        # 缺口判定: 1H 数据中间存在连续缺失 > 3.0 小时即判为数据缺口
        has_gap = bool((ts_diff_hours > 3.0).any())

        c_vals = recent_bars['close'].values
        net_disp = abs(c_vals[-1] - c_vals[0])
        steps = np.abs(np.diff(c_vals))
        total_path = float(np.sum(steps))

        if not has_gap and total_path > 1e-12:
            er_val = float(net_disp / total_path)
            er_24 = round(max(0.0, min(1.0, er_val)), 6)
            er_valid = 1

    return {
        'symbol': symbol,
        'eval_date': eval_date,
        'prev_day_ret': round(prev_day_ret, 6),
        'ema_dist': round(ema_dist, 6),
        'vol_surge': round(vol_surge, 6),
        'atr_pct': round(atr_pct, 6),
        'trend_strength': round(trend_strength, 6),
        'er_24': er_24,
        'er_valid': er_valid,
        'er_window': er_window,
        'er_version': er_version,
        'close_at_eval': round(last_close, 6),
        'computed_at': datetime.now(timezone.utc).isoformat(),
    }


def save_context_features(features: dict, db_path: str = None):
    """保存特征到 context_features 表"""
    conn = sqlite3.connect(db_path or _DB_PATH)
    conn.execute('''
        INSERT OR REPLACE INTO context_features
            (symbol, eval_date, prev_day_ret, ema_dist, vol_surge,
             atr_pct, trend_strength, er_24, er_valid, er_window, er_version,
             close_at_eval, computed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (
        features['symbol'], features['eval_date'],
        features['prev_day_ret'], features['ema_dist'],
        features['vol_surge'], features['atr_pct'],
        features['trend_strength'],
        features.get('er_24'), features.get('er_valid', 0),
        features.get('er_window', 24), features.get('er_version', 'v1.0'),
        features['close_at_eval'],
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
