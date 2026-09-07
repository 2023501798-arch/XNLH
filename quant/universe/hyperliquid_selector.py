"""Hyperliquid HIP-2 生产池选拔器 (Top 15)
=====================================
数据源: quant/data/hyperliquid_1h.db
  - ohlcv_1h: 单大表 (symbol, ts, open, high, low, close, volume), ts 为 UTC 小时整点字符串
  - 库内全部为 XYZ-* 前缀 HIP-2 标的 (股票/指数/商品 Perp); 纯 Crypto 主流币不在本库,
    选拔器保留 crypto 类别通道, 当前数据下池完全由 HIP-2 标的构成 (偏差已在选拔统计中显式打印)。

门禁 (Hard Gate):
  1. 历史记录数 >= 100 条
  2. 全历史零成交量小时占比 > 35% 剔除
  3. 附加: 最近一根 K 线滞后全局最新时间超过 48h 视为停更, 剔除 (生产池不可含死数据)

选拔:
  - 成交额榜 (最近 24h 估算成交额 sum(close*volume)) 与波动榜 (ATR14/Price) 双排名等权合成
  - Crypto 主流 (BTC/ETH/SOL) 若存在于库则优先保送, 其余按合成分补足
  - HIP-2 标的名额 5~8 只; 当库内无 Crypto 时名额自动扩至补满 15 (记录于统计输出)

用法:
  python -m quant.universe.hyperliquid_selector \
      --output quant/config/universe_hyperliquid.json

铁律: 全程 UTC; SQL 一律参数绑定; 单标的异常跳过并告警, 不中断。
"""

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Union, Dict, Any, List

# 路径自举 (与 rolling_backtest/data_refresh 同款): quant/config/__init__.py 有
# `from config.settings import *` 裸导入, 依赖 quant/ 与项目根在 sys.path —
# python -m quant.universe.hyperliquid_selector 直跑必需
_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)

if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)
if _PROJECT_DIR not in sys.path:
    sys.path.insert(0, _PROJECT_DIR)

from quant.config.paths import DATA_DIR, QUANT_DIR

DB_NAME = 'hyperliquid_1h.db'
TABLE = 'ohlcv_1h'

HARD_MIN_ROWS = 100          # 最低历史记录数
MAX_ZERO_VOL_RATIO = 0.35    # 零成交小时占比上限 (超过即剔除)
MAX_STALE_HOURS = 48         # 最新 K 线滞后全局上限 (小时)
TARGET_POOL = 15             # 生产池目标规模
XYZ_MIN, XYZ_MAX = 5, 8      # HIP-2 标的名额区间 (存在 Crypto 时生效)
ATR_PERIOD = 14              # ATR 窗口 (1h bars)
ATR_WARMUP = 40              # 计算 ATR 需要回看的 bar 数
RECENT_HOURS = 24            # 成交额/均价统计窗口 (小时)
CRYPTO_MAJORS = ('BTC', 'ETH', 'SOL')
TS_FMT = '%Y-%m-%d %H:%M:%S'


def _parse_ts(ts: str) -> datetime:
    return datetime.strptime(ts, TS_FMT).replace(tzinfo=timezone.utc)


def _fetch_symbol_rows(conn: sqlite3.Connection, symbol: str, limit: int) -> list:
    cur = conn.execute(
        f'SELECT ts, open, high, low, close, volume FROM {TABLE} '
        f'WHERE symbol = ? ORDER BY ts DESC LIMIT ?',
        (symbol, limit))
    rows = cur.fetchall()
    rows.reverse()
    return rows


def _atr_pct(rows: list) -> float:
    """简单 ATR (算术均值, 非 Wilder 递推) / 最新收盘价 * 100"""
    if len(rows) < ATR_PERIOD + 1:
        return 0.0
    trs = []
    for prev, cur in zip(rows, rows[1:]):
        tr = max(cur[2] - cur[3],
                 abs(cur[2] - prev[4]),
                 abs(cur[3] - prev[4]))
        trs.append(tr)
    atr = sum(trs[-ATR_PERIOD:]) / ATR_PERIOD
    last_close = rows[-1][4]
    return (atr / last_close * 100.0) if last_close else 0.0


def scan_symbol(conn: sqlite3.Connection, symbol: str, global_max_dt: datetime) -> dict:
    """单标的体检与指标计算; 返回指标 dict, 门禁不过或异常时抛出 SkipSymbol"""
    n_rows, zero_vol, min_ts, max_ts = conn.execute(
        f'SELECT COUNT(*), SUM(volume = 0), MIN(ts), MAX(ts) '
        f'FROM {TABLE} WHERE symbol = ?', (symbol,)).fetchone()

    if n_rows < HARD_MIN_ROWS:
        raise SkipSymbol(f'记录数不足 ({n_rows} < {HARD_MIN_ROWS})')
    if zero_vol / n_rows > MAX_ZERO_VOL_RATIO:
        raise SkipSymbol(f'零成交占比 {zero_vol / n_rows:.1%} > {MAX_ZERO_VOL_RATIO:.0%}')

    last_dt = _parse_ts(max_ts)
    stale_hours = (global_max_dt - last_dt).total_seconds() / 3600.0
    if stale_hours > MAX_STALE_HOURS:
        raise SkipSymbol(f'停更 {stale_hours:.0f}h > {MAX_STALE_HOURS}h')

    window_start = (global_max_dt - timedelta(hours=RECENT_HOURS - 1)
                    ).strftime(TS_FMT)
    recent = conn.execute(
        f'SELECT AVG(close), AVG(volume), SUM(close * volume), COUNT(*) '
        f'FROM {TABLE} WHERE symbol = ? AND ts >= ?',
        (symbol, window_start)).fetchone()
    avg_price, avg_hourly_vol, usd_24h, n_recent = recent

    rows = _fetch_symbol_rows(conn, symbol, ATR_WARMUP)

    return {
        'symbol': symbol,
        'category': 'hip2_stock' if symbol.startswith('XYZ-') else 'crypto',
        'n_rows': n_rows,
        'zero_vol_ratio': zero_vol / n_rows,
        'avg_price_24h': avg_price or 0.0,
        'avg_hourly_vol': avg_hourly_vol or 0.0,
        'est_daily_usd_vol': (usd_24h or 0.0) / RECENT_HOURS * 24.0,
        'atr_pct': _atr_pct(rows),
        'stale_hours': stale_hours,
    }


class SkipSymbol(Exception):
    """单标的不合格, 携带人类可读原因"""


def select_pool(candidates: list) -> tuple:
    """主流加密优先 + HIP-2 双榜合成选拔, 返回 (pool, 统计说明)"""
    for rank, c in enumerate(
            sorted(candidates, key=lambda x: -x['est_daily_usd_vol']), 1):
        c['rank_usd'] = rank
    for rank, c in enumerate(
            sorted(candidates, key=lambda x: -x['atr_pct']), 1):
        c['rank_atr'] = rank
    for c in candidates:
        c['score'] = c['rank_usd'] + c['rank_atr']

    majors = [c for c in candidates if c['symbol'] in CRYPTO_MAJORS]
    other_crypto = [c for c in candidates
                    if c['category'] == 'crypto'
                    and c['symbol'] not in CRYPTO_MAJORS]
    hip2 = sorted((c for c in candidates if c['category'] == 'hip2_stock'),
                  key=lambda x: x['score'])

    crypto = majors + other_crypto
    if crypto:
        xyz_quota = min(XYZ_MAX, max(XYZ_MIN, TARGET_POOL - len(crypto)))
        note = (f'Crypto 在库 {len(crypto)} 只, HIP-2 名额 {xyz_quota}')
    else:
        xyz_quota = TARGET_POOL
        note = (f'库内无 Crypto 主流 (框架预设 BTC/ETH/SOL 不在数据源), '
                f'HIP-2 名额扩至 {TARGET_POOL} 补满生产池 — 需反重力确认口径')
    pool = crypto + hip2[:xyz_quota]
    return pool[:TARGET_POOL], note


def select_universe(target_pool: int = TARGET_POOL, db_file: Optional[Path] = None) -> dict:
    db_path = db_file or (Path(DATA_DIR) / DB_NAME)
    if not db_path.exists():
        raise FileNotFoundError(f'数据库不存在: {db_path}')
    conn = sqlite3.connect(str(db_path))
    try:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        if TABLE not in tables:
            raise ValueError(f'{db_path} 缺少表 {TABLE}')

        symbols = [r[0] for r in conn.execute(
            f'SELECT DISTINCT symbol FROM {TABLE} ORDER BY symbol')]
        max_ts = conn.execute(
            f'SELECT MAX(ts) FROM {TABLE}').fetchone()[0]
        global_max_dt = _parse_ts(max_ts)

        qualified, skipped = [], []
        for sym in symbols:
            try:
                qualified.append(scan_symbol(conn, sym, global_max_dt))
            except SkipSymbol as e:
                skipped.append((sym, str(e)))
            except Exception as e:
                skipped.append((sym, f'异常 {type(e).__name__}: {e}'))
    finally:
        conn.close()

    pool, note = select_pool(qualified)
    pool = pool[:target_pool]

    return {
        'total_scanned': len(symbols),
        'qualified': len(qualified),
        'rejected': len(skipped),
        'selected': pool,
        'skipped_details': skipped,
        'note': note,
    }


def write_universe_json(stats: dict, output_path: Path) -> None:
    output_path = Path(output_path)
    pool = stats.get('selected', [])
    payload = {
        'exchange': 'hyperliquid',
        'update_time_utc': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'pool_size': len(pool),
        'max_active_positions': 5,
        'symbols': [c['symbol'] for c in pool],
        'metadata': {
            c['symbol']: {
                'category': c['category'],
                'avg_hourly_vol': round(c['avg_hourly_vol'], 4),
                'avg_price_24h': round(c['avg_price_24h'], 4),
                'est_daily_usd_vol': round(c['est_daily_usd_vol'], 2),
                'atr_pct': round(c['atr_pct'], 3),
            } for c in pool
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8')
    print(f'已写入: {output_path}')


def run(output_path: Path) -> int:
    try:
        stats = select_universe()
    except Exception as e:
        print(f'FATAL: {e}')
        return 1

    pool = stats['selected']
    print(f'== Hyperliquid 生产池选拔 ==')
    print(f'扫描标的: {stats["total_scanned"]} | 合格: {stats["qualified"]} | '
          f'剔除: {stats["rejected"]} | 入池: {len(pool)}')
    print(stats['note'])
    hdr = (f'{"symbol":<16}{"category":<12}{"rows":>7}{"zero%":>7}'
           f'{"px24h":>12}{"vol/h":>14}{"usd/24h":>16}{"atr%":>7}')
    print(hdr)
    for c in pool:
        print(f'{c["symbol"]:<16}{c["category"]:<12}{c["n_rows"]:>7}'
              f'{c["zero_vol_ratio"] * 100:>6.1f}{c["avg_price_24h"]:>12.2f}'
              f'{c["avg_hourly_vol"]:>14,.1f}{c["est_daily_usd_vol"]:>16,.0f}'
              f'{c["atr_pct"]:>7.2f}')
    if stats['skipped_details']:
        print(f'-- 剔除明细 ({len(stats["skipped_details"])}) --')
        for sym, reason in stats['skipped_details']:
            print(f'   {sym:<16} {reason}')

    write_universe_json(stats, output_path)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description='Hyperliquid HIP-2 生产池选拔器 (Top 15)')
    parser.add_argument(
        '--output', default=str(QUANT_DIR / 'config' / 'universe_hyperliquid.json'),
        help='输出配置 JSON 路径 (默认 quant/config/universe_hyperliquid.json)')
    args = parser.parse_args()
    return run(Path(args.output))


if __name__ == '__main__':
    sys.exit(main())
