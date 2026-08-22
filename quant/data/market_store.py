"""
Market Store — OHLCV 唯一读写收口 (Phase 1 架构重建)
=====================================================
背景: 五个写入方曾各自手搓 sqlite upsert, 时间戳格式分裂 (T vs 空格) 导致
ORDER BY ts 取错最新 bar。本模块是全仓唯一的 K 线读写入口:

  - 写入: upsert_klines() 强制空格规范格式 + 去重
  - 读取: get_latest_*() 统一排序取数
  - 校验: assert_monotonic() 供测试/运维断言时序健康

铁律: 任何新代码禁止手写 INSERT INTO ohlcv_* / ORDER BY ts 直查。
"""
import sqlite3
from datetime import datetime, timezone

CANONICAL_TS_FMT = "%Y-%m-%d %H:%M:%S"   # METHODOLOGY 规范 (空格分隔, UTC)

TABLES = {"1h": "ohlcv_1h", "15m": "ohlcv_15m", "1d": "ohlcv_1d", "5m": "ohlcv_5m"}   # 5m: vision 补全通道 (2026-08-22 回炉纳入)


def normalize_ts(ts):
    if isinstance(ts, str):
        dt = datetime.fromisoformat(ts.replace("T", " ").replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.strftime(CANONICAL_TS_FMT)
    if isinstance(ts, (int, float)):
        dt = datetime.fromtimestamp(ts / 1000 if ts > 1e11 else ts, tz=timezone.utc)
        return dt.strftime(CANONICAL_TS_FMT)
    if isinstance(ts, datetime):
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return ts.astimezone(timezone.utc).strftime(CANONICAL_TS_FMT)
    raise TypeError("unsupported ts type: " + str(type(ts)))


def ensure_table(conn, table):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS " + table + " ("
        "ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL)")
    # P0 修复 (2026-08-22 回炉): INSERT OR REPLACE 只有在唯一约束存在时才幂等;
    # 旧 schema 只建非唯一索引, 同 (symbol, ts) 跨调用重复累积。
    # 对无约束存量库: 先去重 (保留 MAX(rowid) = 最新快照价), 再补唯一索引。
    uix = "uix_" + table + "_sym_ts"
    have_uix = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='index' AND name=?", (uix,)).fetchone()
    if not have_uix:
        conn.execute(
            "DELETE FROM " + table + " WHERE rowid NOT IN "
            "(SELECT MAX(rowid) FROM " + table + " GROUP BY symbol, ts)")
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS " + uix + " ON " + table + "(symbol, ts)")


def upsert_klines(db_path, interval, rows, commit=True):
    table = TABLES[interval]
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        ensure_table(conn, table)
        dedup = {}
        for r in rows:
            key = (normalize_ts(r[0]), r[1])
            dedup[key] = (key[0], key[1], float(r[2]), float(r[3]), float(r[4]), float(r[5]), float(r[6]))
        payload = list(dedup.values())
        conn.executemany(
            "INSERT OR REPLACE INTO " + table + " (ts, symbol, open, high, low, close, volume) "
            "VALUES (?,?,?,?,?,?,?)", payload)
        if commit:
            conn.commit()
        return len(payload)
    finally:
        conn.close()


def delete_symbol(db_path, interval, symbol):
    """删除某标的整段历史 (批量管道全量刷新用)。"""
    table = TABLES[interval]
    conn = sqlite3.connect(db_path, timeout=30.0)
    try:
        ensure_table(conn, table)
        conn.execute("DELETE FROM " + table + " WHERE symbol=?", (symbol,))
        conn.commit()
    finally:
        conn.close()


def _connect_ro(db_path):
    return sqlite3.connect("file:" + db_path + "?mode=ro", uri=True, timeout=30.0)


def get_latest_bars(db_path, interval, symbol, n=1, field="*"):
    table = TABLES[interval]
    conn = _connect_ro(db_path)
    try:
        cur = conn.execute(
            "SELECT " + field + " FROM " + table + " WHERE symbol=? ORDER BY ts DESC LIMIT ?",
            (symbol, n))
        return cur.fetchall()
    finally:
        conn.close()


def get_latest_close(db_path, symbol):
    row = get_latest_bars(db_path, "1h", symbol, 1, "close")
    return row[0][0] if row else None


def get_latest_open(db_path, symbol):
    row = get_latest_bars(db_path, "1h", symbol, 1, "open")
    return row[0][0] if row else None


def assert_monotonic(db_path, symbol, interval="1h"):
    """时序健康断言: 字符串排序 == 时间排序 (格式统一的最终检验)。"""
    table = TABLES[interval]
    conn = _connect_ro(db_path)
    try:
        rows = conn.execute(
            "SELECT ts FROM " + table + " WHERE symbol=? ORDER BY ts", (symbol,)).fetchall()
    finally:
        conn.close()
    parsed = []
    for r in rows:
        try:
            parsed.append(datetime.strptime(r[0], CANONICAL_TS_FMT))
        except (ValueError, TypeError):
            return False
    return all(parsed[i] <= parsed[i + 1] for i in range(len(parsed) - 1))
