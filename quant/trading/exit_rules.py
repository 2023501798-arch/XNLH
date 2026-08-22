"""
Exit Rules — 出场判定纯函数 (Phase 3 架构重建)
================================================
把 risk.check_position_exits 的判定核心抽成无副作用纯函数:
  - 输入全部显式传参, 不读 DB / 不碰交易所 / 不改状态
  - shadow 与 real 共用同一套判定 (差异只在调用方如何取价与执行)
  - 可被 SLTPEngine 同粒度对照测试

优先级 (与回测口径一致): fixed SL > trailing > take_profit > timeout
trailing_sl = 0 表示禁用 (P2 2026-08-16 语义)。
"""
from datetime import datetime, timezone
import math  # B1 修复 (2026-08-22 回炉): isnan 判定用


def parse_entry_dt(entry_time):
    """entry_time 兼容 datetime/毫秒/int/ISO 字符串 → aware UTC; 失败返回 None。"""
    if isinstance(entry_time, datetime):
        dt = entry_time
    elif isinstance(entry_time, (int, float)) and entry_time > 0:
        try:
            return datetime.fromtimestamp(entry_time / 1000, tz=timezone.utc)
        except (ValueError, OSError, OverflowError):
            return None
    elif isinstance(entry_time, str) and entry_time:
        try:
            dt = datetime.fromisoformat(str(entry_time).replace(' ', 'T').replace('Z', '+00:00'))
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def evaluate_exit(direction, price, entry_price, peak_price,
                  stop_price=None, trailing_pct=0.015, take_profit_pct=0.15,
                  entry_time=None, max_hold_hours=3, now_utc=None):
    """单持仓出场判定。

    Returns:
        None            — 继续持有
        (reason, pnl_pct) — 出场原因与未扣费盈亏率

    direction: 1 多 / -1 空
    stop_price: 策略级动态止损绝对价, None 时回退 fixed 百分比语义由调用方预折算
                (本函数约定: stop_price=None 时调用方传 fixed_pct 经 fixed_pct_fallback)
    """
    if now_utc is None:
        now_utc = datetime.now(timezone.utc)

    # 防御性数值化: 脏数据 (str/坏类型) 降级为安全默认, 引擎永不因脏输入崩溃
    try:
        price = float(price); entry_price = float(entry_price)
        peak_price = abs(float(peak_price))
        direction = 1 if int(direction) >= 0 else -1
    except (TypeError, ValueError):
        return None
    try:
        stop_price = float(stop_price) if stop_price is not None else None
    except (TypeError, ValueError):
        stop_price = None
    # B1 修复 (2026-08-22 回炉): float 成功但为 NaN 时置 None — NaN 比较恒 False 会绕过 SL 判定
    if stop_price is not None and math.isnan(stop_price):
        stop_price = None

    # B1 修复 (2026-08-22 回炉): NaN 穿透防御 — 旧 'x <= 0' 形式对 NaN 恒 False 会放行脏值,
    # 改为 not(x>0) 三连使 NaN 一并拦截
    if not (entry_price > 0) or not (price > 0) or not (peak_price > 0):
        return None

    pnl_pct = (price / entry_price - 1.0) if direction == 1 else -(price / entry_price - 1.0)

    # 1a. 固定/动态 SL (绝对价优先)
    if stop_price is not None and stop_price > 0:
        if (direction == 1 and price <= stop_price) or \
           (direction == -1 and price >= stop_price):
            return 'fixed_sl', pnl_pct

    # 1b. Trailing SL (bar-boundary peak 回撤; 0 = 禁用)
    if trailing_pct and trailing_pct > 0:
        trail_pct = ((peak_price - price) / peak_price) if direction == 1 \
                    else ((price - peak_price) / peak_price)
        if trail_pct > trailing_pct:
            return 'trailing_sl', pnl_pct

    # 1c. Take Profit
    if take_profit_pct and take_profit_pct > 0 and pnl_pct > take_profit_pct:
        return 'take_profit', pnl_pct

    # 2. Timeout
    entry_dt = parse_entry_dt(entry_time)
    if entry_dt is not None:
        hours_held = (now_utc - entry_dt).total_seconds() / 3600.0
        if hours_held > max_hold_hours:
            return 'timeout', pnl_pct

    return None
