"""
Trading State — shadow_state 键名注册表 + 类型化访问器 (Phase 2 架构重建)
==========================================================================
背景: shadow_state 曾是无类型 KV 上帝表, 六个模块靠字符串前缀约定耦合
('peak_', 'stop_', 'last_signal_hour_'...), 拼写错误即静默状态丢失。

本模块是全部键名的唯一注册处 + 高频族的类型化读写器。
铁律: 引擎代码禁止再手写 "f'peak_{symbol}'" 之类的裸字符串键。

值序列化约定: 全部经 str() 写入 / 显式 float()/int() 读出 (列类型 TEXT)。
"""
import sqlite3
from typing import Optional
from pathlib import Path

from trading.db import get_db_path


# ===== 键名常量 (唯一注册处) =====
K_CAPITAL              = 'capital'
K_FREE_BALANCE         = 'free_balance'
K_PEAK_EQUITY          = 'peak_equity'
K_KILL_SWITCH_STOPPED  = 'kill_switch_stopped'
K_KILL_SWITCH_REASON   = 'kill_switch_reason'
K_KILL_SWITCH_TS       = 'stopped_at'
K_CONSEC_LOSSES        = 'consecutive_losses'
K_PREFLIGHT_PASSED     = 'preflight_passed'
K_BREADTH_GATE_STATE   = 'breadth_gate_state'        # BREADTH_GATE_20260903: ON=高位急坠, 禁开新仓
K_BREADTH_GATE_JUDGED  = 'breadth_gate_judged_at'    # 判定时间戳 (step46 周二写入)
K_LEGACY_LAST_SIGNAL   = 'last_signal_hour'          # 旧全局去重键 (只读兼容)

FMT_PEAK        = 'peak_{symbol}'            # trailing 峰值 (float)
FMT_PEAK_BAR    = 'peak_bar_{symbol}'        # 峰值处理进度 (bar ts 字符串)
FMT_STOP        = 'stop_{symbol}'            # 策略级动态止损绝对价 (float)
FMT_LAST_SIGNAL = 'last_signal_hour_{symbol}'  # 日桶去重 (period 字符串)


def peak_key(symbol: str) -> str:
    return FMT_PEAK.format(symbol=symbol)


def peak_bar_key(symbol: str) -> str:
    return FMT_PEAK_BAR.format(symbol=symbol)


def stop_key(symbol: str) -> str:
    return FMT_STOP.format(symbol=symbol)


def last_signal_key(symbol: str) -> str:
    return FMT_LAST_SIGNAL.format(symbol=symbol)


# ===== 底层访问器 =====

def _connect_state(db_name: str, timeout: float = 30.0):
    """Prepare the parent only when opening this existing writable state connection."""
    db_path = get_db_path(db_name)
    Path(db_path).absolute().parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(db_path, timeout=timeout)


def _ensure_table(conn) -> None:
    # A7/B7 修复 (2026-08-22 回炉): 底层访问器自身保证 shadow_state 表存在,
    # 引擎/熔断监控/健康报告等调用方才能安全删除各自散落的 CREATE TABLE DDL
    conn.execute("CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value TEXT)")


def get_value(db_name: str, key: str) -> Optional[str]:
    conn = _connect_state(db_name)
    try:
        _ensure_table(conn)
        row = conn.execute(
            "SELECT value FROM shadow_state WHERE key=?", (key,)).fetchone()
        return row[0] if row and row[0] is not None else None
    except sqlite3.Error as e:
        # B6 修复 (2026-08-22 回炉): 吞异常前先 print 告警 — 静默丢状态难排查 (保留返回 None 语义)
        print(f"  [State] Warning: get_value('{key}') sqlite error: {e}")
        return None
    finally:
        conn.close()


def set_value(db_name: str, key: str, value) -> None:
    conn = _connect_state(db_name)
    try:
        _ensure_table(conn)  # A7/B7 修复 (2026-08-22 回炉): 写入前保证表存在
        conn.execute(
            "INSERT OR REPLACE INTO shadow_state VALUES (?, ?)", (key, str(value)))
        conn.commit()
    finally:
        conn.close()


def del_value(db_name: str, key: str) -> None:
    conn = _connect_state(db_name)
    try:
        _ensure_table(conn)  # A7/B7 修复 (2026-08-22 回炉): 删除前保证表存在
        conn.execute("DELETE FROM shadow_state WHERE key=?", (key,))
        conn.commit()
    finally:
        conn.close()


# ===== 领域族访问器 (trading_log.db) =====

_DB = 'trading_log.db'


def get_float(key: str, default: Optional[float] = None) -> Optional[float]:
    v = get_value(_DB, key)
    if v is None:
        return default
    try:
        return float(v)
    except (ValueError, TypeError):
        return default


def set_float(key: str, value: float) -> None:
    set_value(_DB, key, repr(float(value)))


# --- trailing peak ---
def get_peak(symbol: str) -> Optional[float]:
    return get_float(peak_key(symbol))


def set_peak(symbol: str, price: float) -> None:
    set_float(peak_key(symbol), price)


def delete_peak(symbol: str) -> None:
    del_value(_DB, peak_key(symbol))


# --- peak 处理进度 ---
def get_peak_bar(symbol: str) -> Optional[str]:
    return get_value(_DB, peak_bar_key(symbol))


def set_peak_bar(symbol: str, bar_ts: str) -> None:
    set_value(_DB, peak_bar_key(symbol), bar_ts)


def delete_peak_bar(symbol: str) -> None:
    del_value(_DB, peak_bar_key(symbol))


# --- 策略级动态止损 ---
def get_stop(symbol: str) -> Optional[float]:
    return get_float(stop_key(symbol))


def set_stop(symbol: str, price: float) -> None:
    set_float(stop_key(symbol), price)


def delete_stop(symbol: str) -> None:
    # The confirmed stop and recovery intent belong to the same lifecycle.
    with _connect_state(_DB) as conn:
        _ensure_table(conn)
        conn.execute('DELETE FROM shadow_state WHERE key IN (?, ?)',
                     (stop_key(symbol), f'desired_stop_{symbol}'))


# --- 日桶去重 ---
def get_last_signal_period(symbol: str) -> Optional[str]:
    return get_value(_DB, last_signal_key(symbol))


def set_last_signal_period(symbol: str, period: str) -> None:
    set_value(_DB, last_signal_key(symbol), period)


# --- capital (A7 修复 2026-08-22 回炉 新增收口助手) ---
def get_capital() -> Optional[float]:
    """读取 capital (float); 缺失/脏值回退 equity 表最新一行，全无返回 None。"""
    val = get_float(K_CAPITAL)
    if val is not None and val > 0:
        return val
    try:
        conn = _connect_state(_DB, timeout=10.0)
        try:
            row = conn.execute("SELECT equity FROM equity ORDER BY ts DESC LIMIT 1").fetchone()
            if row and row[0] is not None:
                eq = float(row[0])
                if eq > 0:
                    return eq
        finally:
            conn.close()
    except Exception:
        pass
    return None


def set_capital(value: float) -> None:
    """写入 capital — 序列化与旧引擎直写一致 (TEXT 列存 str(float))。"""
    set_float(K_CAPITAL, value)


# --- 面包度门禁 (BREADTH_GATE_20260903, run_daily step46 周二写入 universe.db kv;
# 引擎每周期读 trading_log.db 的镜像键 — 由 step46 同步写入, 见下) ---
def get_breadth_gate() -> Optional[dict]:
    """读取门禁状态 JSON; 缺失/损坏返回 None (fail-open: 无状态 = 不拦)."""
    import json
    raw = get_value(_DB, K_BREADTH_GATE_STATE)
    if raw is None:
        return None
    try:
        d = json.loads(raw)
        return d if isinstance(d, dict) else None
    except (ValueError, TypeError):
        return None


# --- 引擎批量加载助手 (A7 修复 2026-08-22 回炉 新增) ---
def load_peaks(exclude_peak_equity: bool = True):
    """加载全部 peak_* 行 [(key, value)]，供引擎启动恢复 trailing peak。

    exclude_peak_equity=True 时排除 'peak_equity' (回撤监控的权益峰值键, 非 per-symbol peak),
    与引擎旧 SQL 条件 LIKE 'peak_%' AND key != 'peak_equity' 等价。"""
    conn = _connect_state(_DB)
    try:
        _ensure_table(conn)
        sql = ("SELECT key, value FROM shadow_state WHERE key GLOB 'peak_*' "
               "AND key NOT GLOB 'peak_bar_*'")
        if exclude_peak_equity:
            sql += " AND key != 'peak_equity'"
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def load_last_signal_periods() -> dict:
    """加载全部 last_signal_hour_{symbol} → {symbol: period_str} (引擎重启去重状态恢复)。"""
    prefix_len = len(FMT_LAST_SIGNAL.format(symbol=''))
    conn = _connect_state(_DB)
    try:
        _ensure_table(conn)
        rows = conn.execute(
            "SELECT key, value FROM shadow_state WHERE key LIKE 'last_signal_hour_%'").fetchall()
        return {row[0][prefix_len:]: row[1] for row in rows}
    finally:
        conn.close()


def delete_last_signal_period(symbol: str) -> None:
    # P# 修复 (2026-08-22 回炉): 仿 delete_stop 补齐 last_signal 族删除器, 供 verify_integration 清理测试残留键
    del_value(_DB, last_signal_key(symbol))


# ===== Order / lifecycle persistence (T-16 phase 1) =====
def _ensure_stop_orders(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS active_stop_orders (
        symbol TEXT, order_type TEXT, order_id TEXT, price REAL,
        created_at TEXT, PRIMARY KEY (symbol, order_type))''')


def save_active_stop_order(symbol, order_type, order_id, price, created_at):
    from trading.db import get_connection
    with get_connection(_DB) as conn:
        _ensure_stop_orders(conn)
        conn.execute('''INSERT OR REPLACE INTO active_stop_orders
            (symbol, order_type, order_id, price, created_at) VALUES (?, ?, ?, ?, ?)''',
            (symbol, order_type, str(order_id), price, created_at))


def delete_active_stop_order(symbol, order_type=None):
    from trading.db import get_connection
    with get_connection(_DB) as conn:
        _ensure_stop_orders(conn)
        if order_type:
            conn.execute('DELETE FROM active_stop_orders WHERE symbol=? AND order_type=?',
                         (symbol, order_type))
        else:
            conn.execute('DELETE FROM active_stop_orders WHERE symbol=?', (symbol,))


def load_active_stop_orders():
    from trading.db import get_connection
    with get_connection(_DB) as conn:
        _ensure_stop_orders(conn)
        rows = conn.execute('SELECT symbol, order_type, order_id, price FROM active_stop_orders').fetchall()
    result = {}
    for symbol, order_type, order_id, price in rows:
        result.setdefault(symbol, {})[order_type] = {'order_id': str(order_id), 'price': price}
    return result


def is_trade_closed(trade_id: str, symbol: str) -> bool:
    """Durable idempotency anchor; do not match unrelated fill-id substrings."""
    from trading.db import get_connection
    with get_connection(_DB) as conn:
        for table, sql in (
            ('trades', 'SELECT 1 FROM trades WHERE trade_id=? AND symbol=? '
                       'AND exit_time IS NOT NULL AND pnl IS NOT NULL LIMIT 1'),
            ('event_log', "SELECT 1 FROM event_log WHERE trade_id=? AND symbol=? "
                          "AND event_type='position_closed' LIMIT 1"),
        ):
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                if conn.execute(sql, (trade_id, symbol)).fetchone():
                    return True
    return False
