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

def get_value(db_name: str, key: str) -> Optional[str]:
    conn = sqlite3.connect(get_db_path(db_name), timeout=30.0)
    try:
        row = conn.execute(
            "SELECT value FROM shadow_state WHERE key=?", (key,)).fetchone()
        return row[0] if row and row[0] is not None else None
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def set_value(db_name: str, key: str, value) -> None:
    conn = sqlite3.connect(get_db_path(db_name), timeout=30.0)
    try:
        conn.execute(
            "INSERT OR REPLACE INTO shadow_state VALUES (?, ?)", (key, str(value)))
        conn.commit()
    finally:
        conn.close()


def del_value(db_name: str, key: str) -> None:
    conn = sqlite3.connect(get_db_path(db_name), timeout=30.0)
    try:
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
    del_value(_DB, stop_key(symbol))


# --- 日桶去重 ---
def get_last_signal_period(symbol: str) -> Optional[str]:
    return get_value(_DB, last_signal_key(symbol))


def set_last_signal_period(symbol: str, period: str) -> None:
    set_value(_DB, last_signal_key(symbol), period)
