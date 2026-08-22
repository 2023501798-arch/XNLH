"""Pool Bridge — universe 选股结果 → 交易模块可执行配置
================================================================
2026-08-22 验收立项 (用户指令: 交易模块负责交易 universe 传过来的标的)。

职责链:
  1. 精度解析三级回退:
        universe.symbols 表 (scan 时从 exchangeInfo filters 回填)
        → 按价格量级推导安全默认
        → 冻结实测默认 (SNDK/SPCX 实测值)
  2. 等权仓位分配: weight = 1/N (rank 加权属新假设, 未经验证不启用)
  3. 持久化: trading_log.db pool_symbols 表 ← strategy_config 启动时装载
  4. 生效方式: 引擎重启装载制 (资金安全优先, 不做热切换);
     每日 EOD 20:00 UTC 全平仓, 重启窗口天然无持仓冲突。

铁律:
  - QUARANTINE/DECAY 状态标的绝不入池 (调用方负责过滤)
  - 本模块只写配置, 不下单; 下单时机由引擎信号决定
"""
import os

_SYMBOLS_TABLE_HINT = 'quant/universe/universe.db'


def _universe_db_path():
    try:
        from quant.universe.config import _DB_PATH
        return _DB_PATH
    except Exception:
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(here, 'universe', 'universe.db')


def _cfg_from_universe_table(symbol):
    """从 universe.symbols 表解析精度四件套; 缺列/NULL 返回 None。"""
    try:
        import sqlite3
        conn = sqlite3.connect(_universe_db_path())
        try:
            row = conn.execute(
                "SELECT step_size, min_qty, min_cost, price_precision FROM symbols "
                "WHERE symbol=? OR base_asset=? OR stock_code=? LIMIT 1",
                (symbol, symbol.replace('USDT', ''), symbol.replace('USDT', '')),
            ).fetchone()
        finally:
            conn.close()
        if not row:
            return None
        step_size, min_qty, min_cost, prec = row
        if None in (step_size, min_qty, min_cost, prec):
            return None
        return {'step_size': float(step_size), 'min_qty': float(min_qty),
                'min_cost': float(min_cost), 'price_precision': int(prec)}
    except Exception:
        return None


def _safe_default_cfg(price):
    """按价格量级推导安全精度 (无法从表/交易所获取时的兜底)。

    原则: 宁可 tick 偏细被交易所四舍五入拒收重试, 不可偏粗导致价格被
    舍入到非交易档位。min_qty 保证名义 >= 6U (min_cost 5U + 缓冲)。
    """
    price = max(float(price or 0), 1e-8)
    if price >= 500:
        tick, prec = 0.01, 2
    elif price >= 10:
        tick, prec = 0.01, 2
    elif price >= 1:
        tick, prec = 0.001, 3
    else:
        tick, prec = 0.0001, 4
    min_notional = 6.0
    min_qty = tick * max(1, int(-(-min_notional // (tick * price))))
    return {'step_size': tick, 'min_qty': min_qty,
            'min_cost': 5, 'price_precision': prec}


def provision_symbol(symbol, price_hint=None):
    """解析单标的三件套配置。返回 dict 或 None (全源失败且无价参考)。"""
    cfg = _cfg_from_universe_table(symbol)
    if cfg is not None:
        return dict(cfg, _source='symbols_table')
    if price_hint and price_hint > 0:
        return dict(_safe_default_cfg(price_hint), _source='price_default')
    return None


def sync_pool(pool_symbols, prices=None, persist=True):
    """把选股池写入交易配置。pool_symbols 为 base 名列表 (如 ['SNDK','SPY'])。

    返回报告 dict: {added, kept, removed, configs}。
    persist=False 时只更新内存 (verify_integration 测试路径用)。
    """
    from trading.strategy_config import (
        SYMBOL_CONFIG, WEIGHTS, UNIVERSE, register_symbol,
    )
    pool_symbols = list(dict.fromkeys(pool_symbols))
    prices = prices or {}
    prev = list(UNIVERSE)
    added = [s for s in pool_symbols if s not in prev]
    kept = [s for s in pool_symbols if s in prev]
    removed = [s for s in prev if s not in pool_symbols]

    configs = {}
    n = len(pool_symbols)
    for i, sym in enumerate(pool_symbols):
        cfg = provision_symbol(sym, prices.get(sym))
        if cfg is None:
            # 无任何精度来源: 用冻结实测默认 (最常见档位), 并显式标注来源
            cfg = {'step_size': 0.01, 'min_qty': 0.01, 'min_cost': 5,
                   'price_precision': 2, '_source': 'frozen_default'}
        w = round(1.0 / n, 4)
        if i == n - 1:
            w = round(1.0 - sum(round(1.0 / n, 4) for _ in pool_symbols[:-1]), 4)
        register_symbol(sym, cfg, weight=w, persist=persist)
        configs[sym] = dict(cfg, weight=w)

    # V25.3 验收修复 (打回#2): 淘汰标的权重清零 + 同步 DELETE 持久化行,
    # 否则下次重启 load_pool_overrides 会把旧池并集复活交易。
    for sym in removed:
        WEIGHTS[sym] = 0.0
    UNIVERSE[:] = list(pool_symbols)

    if persist and removed:
        try:
            from trading.db import get_connection
            with get_connection('trading_log.db') as conn:
                for s in removed:
                    conn.execute('DELETE FROM pool_symbols WHERE symbol IN (?, ?)',
                                 (s, s + 'USDT'))
                conn.commit()
        except Exception as e:
            print(f'  [PoolBridge] WARNING: 淘汰行清理失败 {removed}: {e}')

    return {'added': added, 'kept': kept, 'removed': removed,
            'configs': configs}


def current_trading_pool():
    """读取当前活跃交易池 (base 名列表)。"""
    from trading.strategy_config import UNIVERSE
    return list(UNIVERSE)


def to_base(symbol):
    """'SNDKUSDT' -> 'SNDK'; 其余原样。"""
    s = str(symbol).upper()
    return s[:-4] if s.endswith('USDT') else s
