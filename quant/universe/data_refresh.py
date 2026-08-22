"""Stock Perp 数据保鲜 — 每次选股前增量拉新 (2026-08-23 立项)
==============================================================
背景: stock_perp.db 是 universe 选股评估的数据主源 (rolling_engine /
context_features / registry 全从它读), 但原更新器 (_download_perp_stocks.py)
已不存在, 数据冻结在 2026-08-20 且无任何告警 — 选股器每次评估都在吃
越来越旧的数据, 属 2026-07 事故 (数据错→无人知→假结果) 的起点模式。

本模块把"选股前数据必须新鲜"做进 run_daily 管线:
  1. refresh_stock_perp(): 对 symbols 表全部标的, 从 fapi 增量拉 1H K线,
     未闭合 forming bar 不入库 (与回测口径一致)
  2. assert_fresh(): 全部标的 1H MAX(ts) 必须 ≤ max_age_hours,
     否则抛异常让 run_daily 中止 — 宁可不选股, 不吃旧数据 (fail-closed)

用法 (一般由 run_daily 自动调用, 无需手动):
  python -m quant.universe.data_refresh            # 刷新 + 断言
  python -m quant.universe.data_refresh --check    # 仅断言
"""
import json
import sqlite3
import sys
import time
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
BATCH = 1500
PAGE_SLEEP = 0.08          # 尊重 fapi 限频 (权重 ~5/页, 240/min 上限内)
MAX_PAGES_PER_SYMBOL = 4   # 单次最多补 6000 根 (250天) — 断档超过此数需人工重建
INTERVAL_MS = 3600_000


def _fetch_page(symbol_full, interval, start_ms=None):
    url = (f'{FAPI_KLINES}?symbol={symbol_full}&interval={interval}'
           f'&limit={BATCH}')
    if start_ms:
        url += f'&startTime={start_ms}'
    req = urllib.request.Request(url, headers={'User-Agent': 'XNLH/2.0'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def refresh_stock_perp(interval='1h', verbose=True, db_path=None,
                       fetch_page=None):
    """增量拉新 stock_perp.db 全部标的。返回 (新增根数, 失败标的列表)。

    幂等: INSERT OR REPLACE + 跳过 ≤ 已有 MAX(ts) 的 bar。
    db_path/fetch_page 参数供单测注入 (本地被币安地域屏蔽, 无法真连 fapi)。
    """
    conn = sqlite3.connect(db_path or _STOCK_PERP_DB_PATH)
    _fetch = fetch_page or _fetch_page
    symbols = [r[0] for r in conn.execute(
        'SELECT symbol FROM symbols ORDER BY symbol')]
    now_ms = int(time.time() * 1000)
    total_new, failed = 0, []

    for i, sym in enumerate(symbols, 1):
        try:
            row = conn.execute(
                'SELECT MAX(ts) FROM ohlcv WHERE symbol=? AND interval=?',
                (sym, interval)).fetchone()
            last = row[0] if row and row[0] else None
            start = last + 1 if last else None
            new_rows = []
            for _page in range(MAX_PAGES_PER_SYMBOL):
                rows = _fetch(sym, interval, start)
                if not isinstance(rows, list) or not rows:
                    break
                for k in rows:
                    ot = int(k[0])
                    if ot + INTERVAL_MS > now_ms:   # forming bar 不入库
                        continue
                    if last and ot <= last:
                        continue
                    new_rows.append((sym, interval, ot, float(k[1]),
                                     float(k[2]), float(k[3]), float(k[4]),
                                     float(k[5])))
                if len(rows) < BATCH:
                    break
                start = int(rows[-1][0]) + 1
            if new_rows:
                conn.executemany(
                    'INSERT OR REPLACE INTO ohlcv (symbol, interval, ts, '
                    'open, high, low, close, volume) VALUES (?,?,?,?,?,?,?,?)',
                    new_rows)
                conn.execute(
                    'UPDATE symbols SET last_bar_ts=?, bar_count=?, '
                    'updated_at=? WHERE symbol=?',
                    (max(r[2] for r in new_rows),
                     conn.execute('SELECT COUNT(*) FROM ohlcv WHERE symbol=? '
                                  'AND interval=?', (sym, interval)).fetchone()[0],
                     datetime.now(timezone.utc).isoformat(), sym))
                total_new += len(new_rows)
            if verbose and (i % 30 == 0 or i == len(symbols)):
                print(f'  [refresh] {i}/{len(symbols)} 标的, 累计新增 {total_new} 根')
            time.sleep(PAGE_SLEEP)
        except Exception as e:
            failed.append((sym, f'{type(e).__name__}: {str(e)[:50]}'))

    conn.commit()
    conn.close()
    if failed:
        print(f'  [refresh] WARNING: {len(failed)} 标的拉取失败: {failed[:5]}')
    return total_new, failed


def assert_fresh(max_age_hours=36, db_path=None):
    """全部标的 1H 数据必须 ≤ max_age_hours, 否则抛异常 (调用方中止选股)。

    门槛宽于交易线 freshness gate (24h): 选股周频, 隔周末 48h+ 停市后
    36h 仍可能全部陈旧 — 但 run_daily 刚 refresh 过, 正常路径必然通过;
    此断言防的是 refresh 静默失败后的带病选股。
    """
    conn = sqlite3.connect(db_path or _STOCK_PERP_DB_PATH)
    cutoff_ms = int(time.time() * 1000) - max_age_hours * 3600_000
    stale = conn.execute(
        "SELECT s.symbol, MAX(o.ts) FROM symbols s LEFT JOIN ohlcv o "
        "ON o.symbol = s.symbol AND o.interval = '1h' "
        "GROUP BY s.symbol HAVING COALESCE(MAX(o.ts), 0) < ?",
        (cutoff_ms,)).fetchall()
    conn.close()
    if stale:
        parts = []
        for s, t in stale[:8]:
            ts_str = (datetime.fromtimestamp(t / 1000, tz=timezone.utc)
                      .strftime('%m-%d %H:%M')) if t else '无数据'
            parts.append(f'{s}({ts_str})')
        raise RuntimeError(
            f'stock_perp 1H 数据陈旧: {len(stale)} 标的 > {max_age_hours}h '
            f'— 中止选股 (fail-closed): {", ".join(parts)}')
    return True


def main():
    check_only = '--check' in sys.argv
    if not check_only:
        n, failed = refresh_stock_perp()
        print(f'refresh 完成: 新增 {n} 根, 失败 {len(failed)} 标的')
    assert_fresh()
    print('FRESH: 全部标的 1H 数据新鲜, 可以选股')


if __name__ == '__main__':
    main()
