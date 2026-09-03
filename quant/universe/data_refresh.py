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

from .config import _STOCK_PERP_DB_PATH

FAPI_KLINES = 'https://fapi.binance.com/fapi/v1/klines'
FAPI_EXCHANGE_INFO = 'https://fapi.binance.com/fapi/v1/exchangeInfo'
BATCH = 1500
PAGE_SLEEP = 0.25          # 尊重 fapi 限频: 页间/标的间均间隔 (limit=1500 权重约 10)
MAX_PAGES_PER_SYMBOL = 4   # 单次最多补 ~6000 根 (~250天) — 超过则显式报"需人工重建"
INTERVAL_MS_MAP = {'15m': 900_000, '30m': 1_800_000, '1h': 3_600_000,
                   '2h': 7_200_000, '4h': 14_400_000, '1d': 86_400_000}


def _interval_ms(interval):
    if interval not in INTERVAL_MS_MAP:
        raise ValueError(
            f'不支持的 interval: {interval} (支持 {sorted(INTERVAL_MS_MAP)})')
    return INTERVAL_MS_MAP[interval]


def _fetch_listed_symbols(timeout=30):
    """在市标的清单 (status=TRADING)。退市/结算豁免的唯一事实源。
    2026-08-23 复审修复 (P1): 空/缺失清单视同获取失败抛异常 — 若放行空清单,
    assert_fresh 对空集过滤永真, 选股会带病吃旧数据 (2026-07 事故复活口)。"""
    req = urllib.request.Request(
        FAPI_EXCHANGE_INFO, headers={'User-Agent': 'XNLH/2.0'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read())
    listed = [s['symbol'] for s in data.get('symbols', [])
              if s.get('status') == 'TRADING']
    if not listed:
        raise RuntimeError('exchangeInfo 成功但 TRADING 清单为空 — 视为获取失败 (fail-closed)')
    return listed


def _fetch_page(symbol_full, interval, start_ms=None, _retries=3):
    url = (f'{FAPI_KLINES}?symbol={symbol_full}&interval={interval}'
           f'&limit={BATCH}')
    if start_ms:
        url += f'&startTime={start_ms}'
    for attempt in range(_retries):
        req = urllib.request.Request(url, headers={'User-Agent': 'XNLH/2.0'})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            # 2026-08-23 审计修复 (P2): 限频按 Retry-After 退避, 防回填突发
            # 触发批量 429 → 整轮失败。
            if e.code in (429, 418) and attempt < _retries - 1:
                ra = (e.headers or {}).get('Retry-After', '')
                wait = float(ra) if str(ra).isdigit() else 30.0 * (attempt + 1)
                print(f'  [refresh] {symbol_full} HTTP {e.code}, 退避 {wait:.0f}s')
                time.sleep(wait)
                continue
            raise


def refresh_stock_perp(interval='1h', verbose=True, db_path=None,
                       fetch_page=None, listed=None):
    """增量拉新 stock_perp.db 全部标的。返回 (新增根数, 失败标的列表)。

    幂等: INSERT OR REPLACE + 跳过 ≤ 已有 MAX(ts) 的 bar。
    db_path/fetch_page 参数供单测注入 (本地被币安地域屏蔽, 无法真连 fapi)。
    listed: 在市标的白名单 (None = 不过滤)。传入时非在市标的全跳过 +
    断言豁免 — 退市标的的冻结时间线不再参与任何判定。

    2026-08-23 审计修复: 按标的粒度 commit (崩溃只丢当个标的, 幂等可续);
    分页用满且探测仍有数据 = 显式截断失败, 丢弃该标的部分行 — 宁可报错
    人工重建, 不可让 rolling_engine 把带洞窗口当新鲜数据。
    """
    iv_ms = _interval_ms(interval)
    conn = sqlite3.connect(db_path or _STOCK_PERP_DB_PATH, timeout=30)
    _fetch = fetch_page or _fetch_page
    total_new, failed = 0, []
    try:
        try:
            conn.execute('PRAGMA journal_mode=WAL')
        except Exception:
            pass
        all_syms = [r[0] for r in conn.execute(
            'SELECT symbol FROM symbols ORDER BY symbol')]
        symbols = [s for s in all_syms if listed is None or s in listed]
        if verbose and listed is not None:
            skipped = len(all_syms) - len(symbols)
            if skipped:
                print(f'  [refresh] 豁免非在市/未上市标的 {skipped} 个 (exchangeInfo)')
        now_ms = int(time.time() * 1000)

        for i, sym in enumerate(symbols, 1):
            try:
                row = conn.execute(
                    'SELECT MAX(ts) FROM ohlcv WHERE symbol=? AND interval=?',
                    (sym, interval)).fetchone()
                last = row[0] if row and row[0] else None
                start = last + 1 if last else None
                new_rows = []
                pages_used = 0
                last_page_full = False
                for _page in range(MAX_PAGES_PER_SYMBOL):
                    rows = _fetch(sym, interval, start)
                    if not isinstance(rows, list) or not rows:
                        break
                    pages_used += 1
                    last_page_full = len(rows) >= BATCH
                    for k in rows:
                        ot = int(k[0])
                        if ot + iv_ms > now_ms:   # forming bar 不入库
                            continue
                        if last and ot <= last:
                            continue
                        new_rows.append((sym, interval, ot, float(k[1]),
                                         float(k[2]), float(k[3]), float(k[4]),
                                         float(k[5])))
                    if not last_page_full:
                        break
                    start = int(rows[-1][0]) + 1
                    if _page < MAX_PAGES_PER_SYMBOL - 1:
                        time.sleep(PAGE_SLEEP)

                truncated = False
                if pages_used == MAX_PAGES_PER_SYMBOL and last_page_full:
                    # 边界消歧: 再探一页 — 有数据才算真截断 (恰好在上限处
                    # 补齐的正常情况不误报)
                    probe = _fetch(sym, interval, start)
                    if isinstance(probe, list) and probe:
                        truncated = True

                if truncated:
                    # 显式失败且不落库: 部分回填会让断言通过但尾部缺根
                    failed.append((sym, f'断档超限 (> {MAX_PAGES_PER_SYMBOL * BATCH} 根), 需人工重建'))
                elif new_rows:
                    conn.executemany(
                        'INSERT OR REPLACE INTO ohlcv (symbol, interval, ts, '
                        'open, high, low, close, volume) VALUES (?,?,?,?,?,?,?,?)',
                        new_rows)
                    # 元数据全周期口径 (与原更新器契约一致, 含存量 15m/1d 行)
                    max_all = conn.execute(
                        'SELECT MAX(ts) FROM ohlcv WHERE symbol=?',
                        (sym,)).fetchone()[0]
                    cnt_all = conn.execute(
                        'SELECT COUNT(*) FROM ohlcv WHERE symbol=?',
                        (sym,)).fetchone()[0]
                    conn.execute(
                        'UPDATE symbols SET last_bar_ts=?, bar_count=?, '
                        'updated_at=? WHERE symbol=?',
                        (max_all, cnt_all,
                         datetime.now(timezone.utc).isoformat(), sym))
                    conn.commit()   # 按标的提交 — 崩溃只丢当标的, 幂等可续
                    total_new += len(new_rows)
                if verbose and (i % 30 == 0 or i == len(symbols)):
                    print(f'  [refresh] {i}/{len(symbols)} 标的, 累计新增 {total_new} 根')
            except Exception as e:
                # 回滚本标的未提交行 — 防止搭后续标的 commit 的顺风车
                try:
                    conn.rollback()
                except Exception:
                    pass
                failed.append((sym, f'{type(e).__name__}: {str(e)[:50]}'))
            time.sleep(PAGE_SLEEP)
    finally:
        conn.close()
    if failed:
        print(f'  [refresh] WARNING: {len(failed)} 标的拉取失败: {failed[:5]}')
    return total_new, failed


def assert_fresh(max_age_hours=36, db_path=None, listed=None, interval='1h'):
    """全部在市标的 1H 数据必须 ≤ max_age_hours, 否则抛异常 (调用方中止选股)。

    门槛宽于交易线 freshness gate (24h): 选股周频, 刚 refresh 过正常路径必然
    通过; 此断言防的是 refresh 静默失败后的带病选股。
    2026-08-23 审计修复 (P1): listed 白名单豁免退市/结算标的 — 否则任一
    退市留下的永久冻结 MAX(ts) 会把 fail-closed 死锁成 fail-dead, 选股管线
    从此全面停摆。listed=None 时不过滤 (保守方向不变)。
    """
    iv_ms = _interval_ms(interval)
    conn = sqlite3.connect(db_path or _STOCK_PERP_DB_PATH, timeout=30)
    cutoff_ms = int(time.time() * 1000) - max_age_hours * iv_ms
    try:
        stale = conn.execute(
            "SELECT s.symbol, MAX(o.ts) FROM symbols s LEFT JOIN ohlcv o "
            "ON o.symbol = s.symbol AND o.interval = ? "
            "GROUP BY s.symbol HAVING COALESCE(MAX(o.ts), 0) < ?",
            (interval, cutoff_ms)).fetchall()
    finally:
        conn.close()
    if listed is not None:
        listed_set = set(listed)
        stale = [x for x in stale if x[0] in listed_set]
    if stale:
        parts = []
        for s, t in stale[:8]:
            ts_str = (datetime.fromtimestamp(t / 1000, tz=timezone.utc)
                      .strftime('%m-%d %H:%M')) if t else '无数据'
            parts.append(f'{s}({ts_str})')
        raise RuntimeError(
            f'stock_perp {interval} 数据陈旧: {len(stale)} 标的 > {max_age_hours}h '
            f'— 中止选股 (fail-closed): {", ".join(parts)}')
    return True


def main():
    check_only = '--check' in sys.argv
    listed = None
    try:
        listed = _fetch_listed_symbols()
        print(f'fapi TRADING 标的: {len(listed)}')
    except Exception as e:
        # 获取失败不豁免任何人 — 保守方向 (宁可多报陈旧, 不可漏报)
        print(f'WARNING: exchangeInfo 获取失败, 本次无退市豁免: {e}')
    if not check_only:
        n, failed = refresh_stock_perp(listed=listed)
        print(f'refresh 完成: 新增 {n} 根, 失败 {len(failed)} 标的')
    assert_fresh(listed=listed)
    print('FRESH: 全部在市标的 1H 数据新鲜, 可以选股')


# ===== alpha_os 全宇宙增量拉新 (2026-09-03, BREADTH_GATE 部署缺口) =====
# alpha_os.db 是面包度门禁的数据源 (206 全 TRADIFI 宇宙, 含币/商品/杠杆基,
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
    """
    conn = sqlite3.connect(db_path or _alpha_os_db_path(), timeout=30)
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
        if not syms:
            tradifi = get_tradifi_listed()
            syms = sorted(tradifi)
            if verbose:
                print(f'  [alpha_os] 空库首建: exchangeInfo TRADIFI {len(syms)} 标的')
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
                start = last_ms + 1 if last_ms else None
                new_rows = []
                for _page in range(max_pages):
                    rows = _fetch(sym + 'USDT', interval, start)
                    if not isinstance(rows, list) or not rows:
                        break
                    for k in rows:
                        ot = int(k[0])
                        if ot + iv_ms > now_ms:   # forming bar 不入库
                            continue
                        if last_ms and ot <= last_ms:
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
                    conn.executemany(
                        'INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, '
                        'high, low, close, volume) VALUES (?,?,?,?,?,?,?)',
                        new_rows)
                    conn.commit()   # 按标的提交 — 崩溃只丢当标的, 幂等可续
                    total_new += len(new_rows)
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


def get_tradifi_listed(timeout=30):
    """exchangeInfo 在市 TRADIFI_PERPETUAL 清单 (master_fetch 同口径)。"""
    req = urllib.request.Request(
        FAPI_EXCHANGE_INFO, headers={'User-Agent': 'XNLH/2.0'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read())
    listed = [s['symbol'].replace('USDT', '') for s in data.get('symbols', [])
              if s.get('quoteAsset') == 'USDT'
              and s.get('status') == 'TRADING'
              and s.get('contractType') == 'TRADIFI_PERPETUAL']
    if not listed:
        raise RuntimeError('exchangeInfo TRADIFI 清单为空 — 视为获取失败')
    return listed


if __name__ == '__main__':
    main()
