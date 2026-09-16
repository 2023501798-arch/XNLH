#!/usr/bin/env python3
"""
Sync Pool Candles — 独立数据管道: 定时抓取活跃池 1H K 线增量写入 alpha_os.db
=============================================================================
1. 自动从 trading_log.db (或 fallback 到 settings/config) 获取当前活跃池 5 标的;
2. 调用 FeedWatcher (Hyperliquid candleSnapshot API) 增量同步 72 小时 1H K 线;
3. 幂等 INSERT OR REPLACE INTO alpha_os.db (ohlcv_1h);
4. 保证时间戳永不落后 (>1h 报警);
5. 纯只读 Info API, 零交易权限, 独立进程, 完全解耦于交易引擎。
"""
import os
import sys
import sqlite3
import logging

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_QUANT = os.path.join(_ROOT, 'quant')
if _QUANT not in sys.path:
    sys.path.insert(0, _QUANT)

from quant.hl.feed_watch import FeedWatcher

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('sync_pool_candles')


def get_active_pool(data_dir: str) -> list:
    trading_db = os.path.join(data_dir, 'trading_log.db')
    if os.path.exists(trading_db):
        try:
            with sqlite3.connect(trading_db) as conn:
                rows = conn.execute(
                    "SELECT symbol FROM pool_symbols ORDER BY symbol"
                ).fetchall()
                if rows:
                    return [r[0] for r in rows]
        except Exception as e:
            logger.warning(f"Failed to read active pool from {trading_db}: {e}")

    universe_db = os.path.join(_QUANT, 'universe', 'universe.db')
    if os.path.exists(universe_db):
        try:
            with sqlite3.connect(universe_db) as conn:
                row = conn.execute(
                    "SELECT symbols FROM pools WHERE pool_id='PRODUCTION'"
                ).fetchone()
                if row and row[0]:
                    import json
                    return json.loads(row[0])
        except Exception as e:
            logger.warning(f"Failed to read from {universe_db}: {e}")

    return ['KORU', 'NBIS', 'ORCL', 'SAMSUNG', 'SNDK']


def main():
    data_dir = os.environ.get('XNLH_DATA_DIR') or os.path.join(_QUANT, 'data')
    alpha_db = os.path.join(data_dir, 'alpha_os.db')

    symbols = get_active_pool(data_dir)
    logger.info(f"[Sync] Starting K-line sync for pool: {symbols} -> {alpha_db}")

    watcher = FeedWatcher(db_path=alpha_db)
    inserted = watcher.sync_candles_to_db(symbols, hours=72)
    logger.info(f"[Sync] Successfully updated {inserted} bars for {len(symbols)} symbols")

    fresh = watcher.check_candles_freshness(symbols, target_db=alpha_db, max_lag_hours=2.0)
    stale = [s for s, d in fresh.get('details', {}).items() if 'STALE' in d.get('status', '')]
    if stale:
        logger.warning(f"[Sync] Warning: Stale symbols detected: {stale}")
    else:
        logger.info("[Sync] All symbols FRESH (lag <= 2.0h)")


if __name__ == '__main__':
    main()
