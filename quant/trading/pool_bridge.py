"""Pool Bridge — universe 选股结果 → 交易模块可执行配置
================================================================
2026-08-22 验收立项 (用户指令: 交易模块负责交易 universe 传过来的标的)。

职责链:
  1. 精度解析三级回退:
        universe.symbols 表 (scan 时从 exchangeInfo filters 回填)
        → 按价格量级推导安全默认
        → 冻结实测默认 (SNDK/SPCX 实测值)
  2. 等权仓位分配: weight = 1/N (rank 加权属新假设, 未经验证不启用)
  3. 持久化: trading_log.db pool_symbols 表 ← Rust 引擎每整点热装载 (唯一交易读方);
     面板经 60s 缓存读取展示
  4. 生效方式: 引擎每整点周期重读 pool_symbols 并热切换 active_pool
     (Rust engine.rs sync_candles_and_evaluate_entries 开头; 重启式守卫已于
     2026-09-19 退役 — 桥接写完即在下个整点周期自动生效, 无需重启引擎)。

铁律:
  - QUARANTINE/DECAY 状态标的绝不入池 (调用方负责过滤)
  - 本模块只写配置, 不下单; 下单时机由引擎信号决定
"""
import os
from pathlib import Path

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
        # T-OPS-41: 配置 30s 繁忙等待与 PRAGMA busy_timeout
        uri = Path(_universe_db_path()).absolute().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=30.0)
        conn.execute("PRAGMA busy_timeout = 5000;")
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


def _cfg_from_hl_resolver(symbol, only_known=False):
    """从 Hyperliquid SymbolResolver 解析精度四件套与 szDecimals。"""
    try:
        try:
            from quant.hl.symbols import get_symbol_resolver
        except ModuleNotFoundError:
            from hl.symbols import get_symbol_resolver
        resolver = get_symbol_resolver()
        if only_known and not resolver.has_symbol(symbol):
            return None
        info = resolver.get_info(symbol)
        if not info:
            return None
        return {
            'step_size': float(info.get('step_size', 0.01)),
            'min_qty': float(info.get('min_sz', info.get('step_size', 0.01))),
            'min_cost': float(info.get('min_cost', 10.0)),
            'price_precision': int(info.get('price_decimals', 2)),
            'szDecimals': int(info.get('szDecimals', 2)),
        }
    except Exception:
        return None


def _safe_default_cfg(price, min_cost=5.0):
    """按价格量级推导安全精度 (无法从表/交易所获取时的兜底)。

    原则: 宁可 tick 偏细被交易所四舍五入拒收重试, 不可偏粗导致价格被
    舍入到非交易档位。min_qty 保证名义 >= min_cost + 缓冲。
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
    min_notional = (min_cost + 2.0) if min_cost >= 10.0 else (min_cost + 1.0)
    min_qty = tick * max(1, int(-(-min_notional // (tick * price))))
    return {'step_size': tick, 'min_qty': min_qty,
            'min_cost': float(min_cost), 'price_precision': prec}


def provision_symbol(symbol, price_hint=None):
    """解析单标的配置。
    支持双端自动适配:
      - 若为 Hyperliquid (环境变量 EXCHANGE_TYPE=hyperliquid 或 hl):
        优先使用 HL SymbolResolver (L1 官方 szDecimals 与 $10 min_cost),
        回退至 universe.symbols 表 (强制 min_cost=10),
        最后回退至价格估算兜底 (min_cost=10)。
      - 若为默认/Binance:
        优先使用 universe.symbols 表 (min_cost=5),
        次选价格估算兜底 (min_cost=5),
        最后回退至 HL SymbolResolver (仅收录的已知标的)。
    """
    is_hl = os.environ.get('EXCHANGE_TYPE', '').strip().lower() in ('hyperliquid', 'hl')

    if is_hl:
        hl_cfg = _cfg_from_hl_resolver(symbol, only_known=False)
        if hl_cfg is not None:
            return dict(hl_cfg, _source='hl_resolver')
        cfg = _cfg_from_universe_table(symbol)
        if cfg is not None:
            return dict(cfg, min_cost=10.0, _source='symbols_table')
        if price_hint and price_hint > 0:
            return dict(_safe_default_cfg(price_hint, min_cost=10.0), _source='price_default')
    else:
        cfg = _cfg_from_universe_table(symbol)
        if cfg is not None:
            return dict(cfg, _source='symbols_table')
        if price_hint and price_hint > 0:
            return dict(_safe_default_cfg(price_hint, min_cost=5.0), _source='price_default')
        hl_cfg = _cfg_from_hl_resolver(symbol, only_known=True)
        if hl_cfg is not None:
            return dict(hl_cfg, _source='hl_resolver')

    return None


def sync_pool(pool_symbols, prices=None, persist=True):
    """把选股池写入交易配置。pool_symbols 为 base 名列表 (如 ['SNDK','SPY'])。

    返回报告 dict: {added, kept, removed, configs}。
    persist=False 时只更新内存 (verify_integration 测试路径用)。

    2026-08-23 审计修复 (P1): 持久化改单事务整体重写 — 同一事务内
    DELETE 全表 + 重插 N 行 + 计数校验。旧实现逐标的 commit 后才执行
    淘汰 DELETE 且失败被吞: 注册后崩溃/DELETE 抛错 → 表内残留新旧并集,
    下次重启 load_pool_overrides 全表信任 → 已淘汰标的带旧权重复活交易
    (WEIGHTS 总和可超 2.0)。现改为 all-or-nothing, 任一步失败抛异常,
    由 step45 FAILED 分支接管并发 Telegram 告警。
    """
    from trading.strategy_config import (
        SYMBOL_CONFIG, WEIGHTS, UNIVERSE, register_symbol,
    )
    pool_symbols = list(dict.fromkeys(pool_symbols))
    if not pool_symbols:
        raise ValueError("sync_pool received empty pool_symbols — refusing to persist empty pool")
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
            def_min_cost = 10.0 if os.environ.get('EXCHANGE_TYPE', '').strip().lower() in ('hyperliquid', 'hl') else 5.0
            cfg = {'step_size': 0.01, 'min_qty': 0.01, 'min_cost': def_min_cost,
                   'price_precision': 2, '_source': 'frozen_default'}
        w = round(1.0 / n, 4)
        if i == n - 1:
            w = round(1.0 - sum(round(1.0 / n, 4) for _ in pool_symbols[:-1]), 4)
        register_symbol(sym, cfg, weight=w, persist=False)
        configs[sym] = dict(cfg, weight=w)

    # 淘汰标的权重清零 (V25.3 打回#2 语义保留; 行级清理由下面的整体重写覆盖)
    for sym in removed:
        WEIGHTS[sym] = 0.0
    UNIVERSE[:] = list(pool_symbols)

    if persist:
        import json as _json
        from trading.db import get_connection
        with get_connection('trading_log.db') as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS pool_symbols (
                symbol TEXT PRIMARY KEY,
                config TEXT NOT NULL,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )''')
            conn.execute('DELETE FROM pool_symbols')
            for sym in pool_symbols:
                cfg = {k: v for k, v in configs[sym].items()
                       if not k.startswith('_')}
                _key = sym[:-4] if sym.endswith('USDT') else sym
                conn.execute(
                    'INSERT INTO pool_symbols (symbol, config) VALUES (?, ?)',
                    (_key, _json.dumps(cfg, sort_keys=True)))
            n_rows = conn.execute(
                'SELECT COUNT(*) FROM pool_symbols').fetchone()[0]
            if n_rows != len(pool_symbols):
                raise RuntimeError(
                    f'pool_symbols 原子写校验失败: {n_rows} != {len(pool_symbols)}')
        # get_connection 正常退出时 commit; 异常时 rollback 并向上抛出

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


def preview_catalog_contracts(catalog, instrument_keys, *, as_of=None):
    """Exact metadata-only preview. No defaults, pool writes, weights, or symbol registration."""
    from quant.hl.instruments import require, resolve_instrument
    require(len(instrument_keys) == len(set(instrument_keys)), 'duplicate preview instrument')
    result = []
    for key in instrument_keys:
        require(key in catalog['instruments'], 'preview instrument not discovered')
        entry = catalog['instruments'][key]
        entry = resolve_instrument(catalog, entry['dex'], entry['native_coin'], as_of=as_of)
        classification = entry['classification']
        require(classification.get('state') == 'reviewed', 'preview classification not reviewed')
        result.append({
            'instrument_key': key, 'catalog_id': catalog['catalog_id'],
            'generation': entry['generation'], 'spec_digest': entry['spec_digest'],
            'dex': entry['dex'], 'native_coin': entry['native_coin'], 'asset_id': entry['asset_id'],
            'sz_decimals': entry['metadata']['sz_decimals'],
            'max_leverage': entry['metadata']['max_leverage'],
            'collateral': entry['metadata']['collateral'],
            'underlying_id': classification['underlying_id'],
            'selection_enabled': False, 'execution_enabled': False,
            'admission': 'M3_execution_and_underlying_routing_not_approved',
        })
    return result
