"""Stock Perp 数据保鲜 — 每次选股前增量拉新 (2026-08-23 立项)
=============================================================
背景: stock_perp.db 是 universe 选股评估的数据主源 (rolling_engine /
context_features / registry 全从它读), 但原更新器 (_download_perp_stocks.py)
已不存在, 数据冻结在 2026-08-20 且无任何告警 — 选股器每次评估都在吃
越来越旧的数据, 属 2026-07 事故 (数据错→无人知→假结果) 的起点模式。

本模块把"选股前数据必须新鲜"做进 run_daily 管线:
  1. refresh_stock_perp(): 对 symbols 表全部标的, 从 fapi 增量拉 1H K线,
     未闭合 forming bar 不入库 (与回测口径一致)
  2. assert_fresh(): 全部在市标的 1H MAX(ts) 必须 ≤ max_age_hours,
     否则抛异常让 run_daily 中止 — 宁可不选股, 不吃旧数据 (fail-closed)

2026-08-23 审计修复:
  - 退市豁免 (P1): TRADIFI_PERPETUAL 定期退市, 冻结的 MAX(ts) 曾会让
    fail-closed 永久死锁成 fail-dead。现对照 exchangeInfo 只对在市标的断言。
  - 分页截断显式检出 (P2): 页数用满且仍有数据 → 该标的记失败并丢弃部分行,
    杜绝"断言通过但尾部静默缺根"; 边界情况用探测页消除误报。
  - 限频退避 (P2): sleep 移入页间; 429/418 按 Retry-After 退避重试。
  - 按标的提交 + busy timeout + WAL (P2): 单事务不再横跨全程网络 IO,
    与 dashboard 并发读互不锁死。
  - symbols 元数据恢复全周期口径 (P2): bar_count/last_bar_ts 与原更新器
    一致 (含 15m/1d 存量行), 不再静默改写共享表语义。

用法 (一般由 run_daily 自动调用, 无需手动):
  python -m quant.universe.data_refresh            # 刷新 + 断言
  python -m quant.universe.data_refresh --check    # 仅断言
"""
import json
import sqlite3
import sys
import time
import urllib.error
import urllib.request
import os
from datetime import datetime, timezone

# 路径自举 (与 run_daily/rolling_backtest 同款): config.py 有 `from backtest.presets ...`
# 裸导入, 依赖 quant/ 在 sys.path — 服务器 python -m quant.universe.data_refresh 直跑必需
_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)

from .config import _STOCK_PERP_DB_PATH, _DB_PATH

BATCH = 1500
PAGE_SLEEP = 0.25
MAX_PAGES_PER_SYMBOL = 4
INTERVAL_MS_MAP = {'15m': 900_000, '30m': 1_800_000, '1h': 3_600_000,
                   '2h': 7_200_000, '4h': 14_400_000, '1d': 86_400_000}

# T-OBS-21 (2026-10-06): alpha_os 全宇宙刷新的限速参数。
# 12:15 选股那一分钟实测: 104 个标的串行 × 每标的 3 次重试, 把 HL 出口额度
# 打满, 连累引擎 get_positions 的 11 DEX 全扫吃到 429 (17 条), 持仓视图降级
# 62 秒。HL `candleSnapshot` weight=2, 限频 1200 weight/min ≈ 600 req/min;
# 引擎稳态自身只占很小一部分, 选股侧不应长时间吃满。
# 0.08s gap ≈ 12.5 req/s = 750 req/min, 留出 ~20% 空隙给引擎的对账/心跳。
# 实测 104/104 成功时额外耗时 = 104 × 0.08s ≈ 8.3s, 可忽略。
#
# 注: 单标的内部的失败退避 (feed_watch.fetch_candles 的 1s/2s 指数退避,
# 最多 3 次) **不在本模块改** — 那是防御性下限, 保护的是"数据不丢";
# 本工单的根因是请求密度, 故只在此处加间隔。
# T-OPS-40: 0.08s (750 req/min) 超过 HL candleSnapshot weight=2 限频 (1200 weight/min = 600 req/min)。
# 调整为 0.25s (240 req/min = 480 weight/min)，确保占用 ≤40% 额度，为同机 Rust 实盘对账与出场留足配额。
ALPHA_REQ_GAP_SECS = 0.25


def _interval_ms(interval):
    if interval not in INTERVAL_MS_MAP:
        raise ValueError(f'不支持的 interval: {interval} (支持 {sorted(INTERVAL_MS_MAP)})')
    return INTERVAL_MS_MAP[interval]


# ===== Hyperliquid 官方 L1 行情保鲜 =====

def _fetch_listed_symbols(timeout=30):
    """Hyperliquid 在市股票/TradFi 标的清单 (TRADING)。
    从 quant/data/hl_meta.json 与 SymbolResolver 获取。"""
    try:
        from quant.hl.symbols import get_symbol_resolver
        resolver = get_symbol_resolver()
        meta_path = os.path.join(_QUANT_DIR, 'data', 'hl_meta.json')
        if os.path.exists(meta_path):
            with open(meta_path, 'r', encoding='utf-8') as f:
                d = json.load(f)
            syms = d.get('symbols', {})
            listed = [k for k, v in syms.items()
                      if (v.get('category') == 'hip2_stock' or k.startswith('XYZ-'))
                      and not v.get('is_delisted', False)]
            if listed:
                return sorted(listed)
    except Exception:
        pass
    # 兜底从 universe.db 获取
    from .config import _DB_PATH
    if os.path.exists(_DB_PATH):
        conn = sqlite3.connect(_DB_PATH)
        rows = conn.execute("SELECT symbol FROM symbols WHERE status='TRADING'").fetchall()
        conn.close()
        if rows:
            return sorted(r[0] for r in rows)
    raise RuntimeError('Hyperliquid 在市标的清单为空 — 视为获取失败 (fail-closed)')


def refresh_stock_perp(interval='1h', verbose=True, db_path=None,
                       fetch_page=None, listed=None):
    """增量拉新 hyperliquid_1h.db 全部在市标的。返回 (新增根数, 失败标的列表)。

    走 Hyperliquid 官方 candleSnapshot API (FeedWatcher)，
    幂等写入 ohlcv_1h，为 rolling_engine 与实盘提供真实行情。
    """
    target_db = db_path or _STOCK_PERP_DB_PATH

    # 单测/注入路径 (兼容 test_data_refresh.py)
    if fetch_page is not None:
        iv_ms = _interval_ms(interval)
        conn = sqlite3.connect(target_db, timeout=30)
        total_new, failed = 0, []
        try:
            try:
                conn.execute('PRAGMA journal_mode=WAL')
            except Exception:
                pass
            all_syms = [r[0] for r in conn.execute('SELECT symbol FROM symbols ORDER BY symbol')]
            symbols = [s for s in all_syms if listed is None or s in listed]
            now_ms = int(time.time() * 1000)
            for sym in symbols:
                row = conn.execute('SELECT MAX(ts) FROM ohlcv WHERE symbol=? AND interval=?', (sym, interval)).fetchone()
                last = row[0] if row and row[0] else None
                start = last + 1 if last else None
                new_rows = []
                pages_used = 0
                last_page_full = False
                for _page in range(MAX_PAGES_PER_SYMBOL):
                    rows = fetch_page(sym, interval, start)
                    if not isinstance(rows, list) or not rows:
                        break
                    pages_used += 1
                    last_page_full = len(rows) >= BATCH
                    for k in rows:
                        ot = int(k[0])
                        if ot + iv_ms > now_ms:
                            continue
                        if last and ot <= last:
                            continue
                        new_rows.append((sym, interval, ot, float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[5])))
                    if not last_page_full:
                        break
                    start = int(rows[-1][0]) + 1

                truncated = False
                if pages_used == MAX_PAGES_PER_SYMBOL and last_page_full:
                    probe = fetch_page(sym, interval, start)
                    if isinstance(probe, list) and probe:
                        truncated = True

                if truncated:
                    failed.append((sym, f'断档超限 (> {MAX_PAGES_PER_SYMBOL * BATCH} 根), 需人工重建'))
                elif new_rows:
                    conn.executemany('INSERT OR REPLACE INTO ohlcv (symbol, interval, ts, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?,?)', new_rows)
                    max_all = conn.execute('SELECT MAX(ts) FROM ohlcv WHERE symbol=?', (sym,)).fetchone()[0]
                    cnt_all = conn.execute('SELECT COUNT(*) FROM ohlcv WHERE symbol=?', (sym,)).fetchone()[0]
                    conn.execute('UPDATE symbols SET last_bar_ts=?, bar_count=?, updated_at=? WHERE symbol=?',
                                 (max_all, cnt_all, datetime.now(timezone.utc).isoformat(), sym))
                    conn.commit()
                    total_new += len(new_rows)
        finally:
            conn.close()
        return total_new, failed
    if not db_path:
        os.makedirs(os.path.dirname(os.path.abspath(target_db)), exist_ok=True)
    conn = sqlite3.connect(target_db, timeout=30)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except Exception:
        pass
    conn.execute('''
        CREATE TABLE IF NOT EXISTS ohlcv_1h (
            ts TEXT, symbol TEXT, open REAL, high REAL, low REAL,
            close REAL, volume REAL, PRIMARY KEY (ts, symbol)
        )
    ''')
    conn.execute('CREATE INDEX IF NOT EXISTS idx_ohlcv_1h_sym_ts ON ohlcv_1h (symbol, ts)')
    conn.commit()

    symbols = listed or _fetch_listed_symbols()
    total_new = 0
    failed = []

    if verbose:
        print(f"  [HL Refresh] 开始同步 {len(symbols)} 只 Hyperliquid 标的 1H K线...")

    from quant.hl.feed_watch import FeedWatcher
    from quant.hl.symbols import get_symbol_resolver
    watcher = FeedWatcher()
    resolver = get_symbol_resolver()

    # ── T-66 (2026-09-15): 并发拉取 ────────────────────────────────────────
    # 原实现串行逐个 + 每标的 sleep(0.05) + 每标的独立 commit, 全宇宙标的实测
    # 需 5~10 分钟, 网络抖动时更久。三个瓶颈同时作用:
    #   ① 串行 —— N 个标的的 RTT 线性累加;
    #   ② 每标的 commit —— N 次 fsync;
    #   ③ 无响应标的吃满 timeout×重试 且**阻塞整个队列** (最坏单标的 8s×2)。
    # 改为 6 线程并发做网络 IO + 单事务落库 (SQLite 写仍由主线程串行, 不跨线程用连接)。
    # 并发度依据: HL `candleSnapshot` weight=2, 限频 1200 weight/min →
    # 6 worker 理论上限 ≈ 360 req/min, 安全裕量 >3x; 429/418 仍走既有 Retry-After 退避。
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def _pull_one(sym):
        """线程池 worker: 只做网络 IO, 不触碰 sqlite 连接 (SQLite 非线程安全)。"""
        try:
            # T-28: 周频 cron 间隔 168h, 72h 窗会留下 96h/周 的永久数据洞且 assert_fresh
            # (只看 MAX(ts)) 对中段空洞失明 — 200h 覆盖 168h + 32h 裕量, 与割接 backfill 口径一致
            return sym, watcher.fetch_candles(sym, hours=200), None
        except Exception as e:  # noqa: BLE001 — 单标的失败不应拖垮整批
            return sym, None, f"{type(e).__name__}: {str(e)[:50]}"

    pulled = []
    # T-OPS-40: 降低全宇宙拉取并发至 3，避免 6 线程瞬发请求并发打满单 ECS IP
    with ThreadPoolExecutor(max_workers=3) as ex:
        futs = [ex.submit(_pull_one, s) for s in symbols]
        for done, fut in enumerate(as_completed(futs), 1):
            sym, candles, err = fut.result()
            if err:
                failed.append((sym, err))
            elif candles:
                pulled.append((sym, candles))
            if verbose and (done % 25 == 0 or done == len(symbols)):
                print(f"  [HL Refresh] {done}/{len(symbols)} 标的已拉取 ({len(pulled)} 只有新数据)")

    batch_rows = []
    for sym, candles in pulled:
        hl_sym = resolver.to_hl_symbol(sym)
        clean_sym = resolver.from_hl_symbol(sym)
        for c in candles:
            batch_rows.append((c['ts'], hl_sym, c['open'], c['high'], c['low'], c['close'], c['volume']))
            if hl_sym != clean_sym:
                batch_rows.append((c['ts'], clean_sym, c['open'], c['high'], c['low'], c['close'], c['volume']))
        total_new += len(candles)
    if batch_rows:
        conn.executemany(
            'INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) '
            'VALUES (?, ?, ?, ?, ?, ?, ?)',
            batch_rows
        )
    conn.commit()  # 单次提交 (原为每标的 fsync 一次)
    if verbose:
        print(f"  [HL Refresh] 落库完成: {len(batch_rows)} 行 / {len(pulled)} 标的 (单事务)")

    conn.close()
    if failed and verbose:
        print(f"  [HL Refresh] WARNING: {len(failed)} 标的拉取失败: {failed[:5]}")
    return total_new, failed


def audit_hourly_grid(timestamps, start, end):
    """Read-only 24/7 feed continuity audit on [start, end) UTC hourly opens.

    Missing feed samples are not automatically imputed as zero-volume bars.
    Venue/session-specific expected grids must be chosen by the caller.
    """
    import pandas as pd
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    start = start.tz_localize('UTC') if start.tzinfo is None else start.tz_convert('UTC')
    end = end.tz_localize('UTC') if end.tzinfo is None else end.tz_convert('UTC')
    if start >= end or start != start.floor('h') or end != end.floor('h'):
        raise ValueError('grid bounds must be ordered UTC hour boundaries')
    parsed = pd.to_datetime(list(timestamps), utc=True, format='mixed', errors='coerce')
    valid = parsed.dropna()
    expected = pd.date_range(start, end, freq='h', inclusive='left')
    missing = expected.difference(valid)
    return {'ok': not len(missing) and not parsed.isna().any()
                  and not valid.duplicated().any() and not (valid >= end).any()
                  and not (valid != valid.floor('h')).any(),
            'missing': [value.isoformat() for value in missing],
            'invalid_count': int(parsed.isna().sum()),
            'duplicate_count': int(valid.duplicated().sum()),
            'unclosed_or_future_count': int((valid >= end).sum()),
            'off_grid_count': int((valid != valid.floor('h')).sum()),
            'coverage': (len(expected) - len(missing)) / len(expected)}


def assert_fresh(max_age_hours=36, db_path=None, listed=None, interval='1h'):
    """全部在市标的 1H 数据必须 ≤ max_age_hours, 否则抛异常 (调用方中止选股)。

    门槛宽于交易线 freshness gate (24h): 选股周频, 刚 refresh 过正常路径必然
    通过; 此断言防的是 refresh 静默失败后的带病选股。
    """
    db = db_path or _STOCK_PERP_DB_PATH
    conn = sqlite3.connect(db, timeout=30)
    now_utc = datetime.now(timezone.utc)
    stale = []

    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        if 'ohlcv_1h' in tables:
            from quant.hl.symbols import get_symbol_resolver
            resolver = get_symbol_resolver()
            targets = listed or _fetch_listed_symbols()
            for sym in targets:
                hl_sym = resolver.to_hl_symbol(sym)
                clean_sym = resolver.from_hl_symbol(sym)
                row = conn.execute(
                    "SELECT MAX(ts) FROM ohlcv_1h WHERE symbol=? OR symbol=?",
                    (hl_sym, clean_sym)
                ).fetchone()
                last_ts_str = row[0] if row else None
                if not last_ts_str:
                    stale.append((sym, "无数据"))
                    continue
                try:
                    last_dt = datetime.strptime(last_ts_str, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
                    age_h = (now_utc - last_dt).total_seconds() / 3600.0
                    if age_h < 0 or age_h > max_age_hours:
                        stale.append((sym, f"{last_ts_str} (age={age_h:.1f}h; future/stale)"))
                except Exception:
                    stale.append((sym, f"解析异常 {last_ts_str}"))
        elif 'ohlcv' in tables:
            iv_ms = _interval_ms(interval)
            cutoff_ms = int(time.time() * 1000) - max_age_hours * iv_ms
            rows = conn.execute(
                "SELECT s.symbol, MAX(o.ts) FROM symbols s LEFT JOIN ohlcv o "
                "ON o.symbol = s.symbol AND o.interval = ? "
                "GROUP BY s.symbol HAVING COALESCE(MAX(o.ts), 0) < ?",
                (interval, cutoff_ms)).fetchall()
            if listed is not None:
                listed_set = set(listed)
                rows = [x for x in rows if x[0] in listed_set]
            for s, t in rows:
                ts_str = (datetime.fromtimestamp(t / 1000, tz=timezone.utc).strftime('%m-%d %H:%M')) if t else '无数据'
                stale.append((s, ts_str))
        else:
            raise RuntimeError('No supported OHLCV table; freshness cannot be verified')
    finally:
        conn.close()

    if stale:
        parts = [f"{s}({info})" for s, info in stale[:8]]
        raise RuntimeError(
            f'Hyperliquid stock perp {interval} 数据陈旧: {len(stale)} 标的 > {max_age_hours}h '
            f'— 中止选股 (fail-closed): {", ".join(parts)}')
    return True


def main():
    check_only = '--check' in sys.argv
    listed = None
    try:
        listed = _fetch_listed_symbols()
        print(f'HL 在市标的: {len(listed)}')  # T-66: 源已切 hl_meta.json, 不再走币安 fapi
    except Exception as e:
        # 获取失败不豁免任何人 — 保守方向 (宁可多报陈旧, 不可漏报)
        print(f'WARNING: hl_meta/universe 获取失败, 本次无退市豁免: {e}')
    if not check_only:
        n, failed = refresh_stock_perp(listed=listed)
        print(f'refresh 完成: 新增 {n} 根, 失败 {len(failed)} 标的')
    assert_fresh(listed=listed)
    print('FRESH: 全部在市标的 1H 数据新鲜, 可以选股')


# ===== alpha_os 全宇宙增量拉新 (2026-09-03, BREADTH_GATE 部署缺口) =====
# alpha_os.db 是面包度门禁的数据源 (分库后为纯 HL HIP-2 股票宇宙,
# 与选股 stock_perp 的 144 股票型口径互补)。原建设者 master_fetch.py 为手动
# 全量脚本, 无调度 — 宇宙数据曾冻结 9 天 + 被引擎 5 标的实时写入污染。
# 本函数挂入 run_daily step15, 每周二选股前顺手保鲜, 与 stock_perp 同一套
# 分页/限频/forming-bar/按标的提交纪律。ts 存 TEXT 秒级 (与既有表对齐)。
# 路径统一走 config.paths (本地 quant/data/ 与云端 /data/ 布局不同, 自拼会踩空)。


def _alpha_os_db_path():
    try:
        from config.paths import DB_ALPHA_OS
        return DB_ALPHA_OS
    except Exception:
        return os.path.join(_QUANT_DIR, 'data', 'alpha_os.db')


def refresh_alpha_os(interval='1h', verbose=True, db_path=None,
                     fetch_page=None, max_pages=8):
    """增量拉新 alpha_os.db ohlcv_1h 全宇宙。返回 (新增根数, 失败标的列表)。

    与 refresh_stock_perp 的差异:
      - 宇宙 = 库内既有 symbol (首次空库退化为 master_fetch 全量拉, 走
        exchangeInfo TRADIFI_PERPETUAL 清单建宇宙, 不会把 BTC 币本位等
        非 TRADIFI 合约拉进来);
      - ts = TEXT '%Y-%m-%d %H:%M:%S' (表既有格式), forming bar 不入库;
      - 只拉 1h (门禁只需日频 20 日线, 15m/1d 无人消费)。

    T-OBS-21 (2026-10-06, 选股打满 HL 额度连带引擎 429 实测闭环):
    原实现是**串行 104 个标的 × 每标的最多 3 次请求**, 且每次请求失败都
    指数退避 (1s/2s) 后立刻重打, 与引擎的 `get_positions` 11 DEX 全扫共用
    同一个 HL 出口额度。12:15 选股那一分钟实测 5 个标的被打满 429, 引擎
    同期 17 条 429 + 23 条 positions degraded + equity 节拍被拖到 62 秒。

    现加请求间隔 ALPHA_REQ_GAP_SECS 平滑请求速率, 给引擎留出额度空隙。
    **不改变任何控制流与成功率口径**: 失败仍计入 failed, 仍只 WARN 不 abort
    (T-FIX-15 的 fail-closed 只覆盖生产池标的), 落库仍单事务, 分页逻辑不变。
    """
    target_db = db_path or _alpha_os_db_path()
    # Preserve default first-use creation at the writer, not config import time.
    if not db_path:
        os.makedirs(os.path.dirname(os.path.abspath(target_db)), exist_ok=True)
    conn = sqlite3.connect(target_db, timeout=30)
    _fetch = fetch_page or _fetch_page
    iv_ms = _interval_ms(interval)
    total_new, failed = 0, []
    try:
        try:
            conn.execute('PRAGMA journal_mode=WAL')
        except Exception:
            pass
        conn.execute(
            'CREATE TABLE IF NOT EXISTS ohlcv_1h ('
            'ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, '
            'close REAL, volume REAL, PRIMARY KEY (ts, symbol))')
        conn.execute(
            'CREATE INDEX IF NOT EXISTS idx_ohlcv_1h_sym_ts '
            'ON ohlcv_1h(symbol, ts)')
        conn.commit()

        syms = [r[0] for r in conn.execute(
            'SELECT DISTINCT symbol FROM ohlcv_1h ORDER BY symbol')]
        db_empty = not syms
        if db_empty:
            # 空库首建: 必须取得 HL 在市股票清单; get_tradifi_listed 自身在
            # 取不到时抛 RuntimeError (fail-closed), 不静默空转。
            tradifi = set(get_tradifi_listed())
            syms = sorted(tradifi)
            if verbose:
                print(f'  [alpha_os] 空库首建: exchangeInfo TRADIFI {len(syms)} 标的')
        else:
            # 非空库: 白名单过滤, 剔除库内混入的加密/meme 永续 (与 R09 投研侧同源治理)。
            # 归一化必须走 SymbolResolver 正向映射 — 跨所别名 (SAMSUNG -> XYZ-SMSN,
            # SKHYNIX -> XYZ-SKHX) 无法用字符串替换匹配, 纯 replace 会把在市韩股
            # 误判为"不在市"而漏刷。
            # 过滤后若为空 → 本期不刷新任何标的 (fail-safe), 绝不回退全宇宙:
            # 旧实现用 `if not syms` 兜底, 会把"过滤后为空"放大成 104 标的批量拉取
            # (2026-09-15 由 test_alpha_refresh / R08 回归捕获)。
            try:
                tradifi = set(get_tradifi_listed())
            except Exception:
                tradifi = set()
            if tradifi:
                from quant.hl.symbols import get_symbol_resolver
                resolver = get_symbol_resolver()

                def _is_listed(s):
                    clean = s.replace('USDT', '')
                    if s in tradifi or clean in tradifi or f'{clean}USDT' in tradifi:
                        return True
                    try:
                        return resolver.to_hl_symbol(clean) in tradifi
                    except Exception:
                        return False

                syms = [s for s in syms if _is_listed(s)]
                if verbose and not syms:
                    print('  [alpha_os] 库内标的均不在 HL 在市清单 — 本期跳过刷新')
        now_ms = int(time.time() * 1000)

        for i, sym in enumerate(syms, 1):
            try:
                last_row = conn.execute(
                    'SELECT MAX(ts) FROM ohlcv_1h WHERE symbol=?',
                    (sym,)).fetchone()
                last_str = last_row[0] if last_row and last_row[0] else None
                if last_str:
                    last_ms = int(datetime.strptime(
                        last_str, '%Y-%m-%d %H:%M:%S')
                        .replace(tzinfo=timezone.utc).timestamp() * 1000)
                else:
                    last_ms = None
                start = max(0, last_ms - 200 * 3600 * 1000) if last_ms else None
                new_rows = []
                for _page in range(max_pages):
                    # T-OBS-21: 请求间隔 — 平滑速率, 给引擎的对账/心跳留额度空隙
                    time.sleep(ALPHA_REQ_GAP_SECS)
                    rows = _fetch(sym + 'USDT', interval, start)
                    if not isinstance(rows, list) or not rows:
                        break
                    for k in rows:
                        ot = int(k[0])
                        if ot + iv_ms > now_ms:   # forming bar 不入库
                            continue
                        # Re-upsert the bounded overlap window, including old
                        # timestamps: otherwise a middle gap can never be filled.
                        if last_ms and ot < last_ms - 200 * 3600 * 1000:
                            continue
                        ts_str = datetime.fromtimestamp(
                            ot / 1000, tz=timezone.utc).strftime(
                            '%Y-%m-%d %H:%M:%S')
                        new_rows.append((ts_str, sym, float(k[1]),
                                         float(k[2]), float(k[3]),
                                         float(k[4]), float(k[5])))
                    if len(rows) < BATCH:
                        break
                    start = int(rows[-1][0]) + 1
                    time.sleep(PAGE_SLEEP)
                if new_rows:
                    existing = {r[0] for r in conn.execute(
                        'SELECT ts FROM ohlcv_1h WHERE symbol=? AND ts>=? AND ts<=?',
                        (sym, min(r[0] for r in new_rows), max(r[0] for r in new_rows)))}
                    inserted = len({r[0] for r in new_rows} - existing)
                    conn.executemany(
                        'INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, '
                        'high, low, close, volume) VALUES (?,?,?,?,?,?,?)',
                        new_rows)
                    conn.commit()   # Per-symbol transaction, including bounded gap repair.
                    total_new += inserted
                if verbose and (i % 30 == 0 or i == len(syms)):
                    print(f'  [alpha_os] {i}/{len(syms)} 标的, 累计新增 {total_new} 根')
            except Exception as e:
                try:
                    conn.rollback()
                except Exception:
                    pass
                failed.append((sym, f'{type(e).__name__}: {str(e)[:50]}'))
            time.sleep(PAGE_SLEEP)
    finally:
        conn.close()
    if failed:
        print(f'  [alpha_os] WARNING: {len(failed)} 标的拉取失败: {failed[:5]}')
    return total_new, failed


def _fetch_page(symbol_full, interval, start_ms=None):
    from quant.hl.feed_watch import FeedWatcher
    from quant.hl.symbols import get_symbol_resolver
    watcher = FeedWatcher()
    resolver = get_symbol_resolver()
    clean = resolver.from_hl_symbol(symbol_full.replace('USDT', ''))
    # T-28: 同选股主源 — alpha_os 周频刷新同样需要 200h 窗覆盖 168h 间隔
    candles = watcher.fetch_candles(clean, hours=200)
    rows = []
    for c in candles:
        try:
            ts_ms = int(datetime.strptime(c['ts'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc).timestamp() * 1000)
            rows.append([ts_ms, c['open'], c['high'], c['low'], c['close'], c['volume']])
        except Exception:
            continue
    return rows


def get_tradifi_listed(timeout=30):
    """Hyperliquid 在市标的清单 (同 _fetch_listed_symbols)。"""
    return _fetch_listed_symbols(timeout=timeout)


if __name__ == '__main__':
    main()
