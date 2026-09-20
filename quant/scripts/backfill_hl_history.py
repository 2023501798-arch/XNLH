"""
Hyperliquid 历史 1H K 线批量回填工具 (纯离线辅助脚本)
======================================================
用途: 币安 -> Hyperliquid L1 割接前, 把新活跃池标的最近约 200 根 1H K 线
预回填到 quant/data/alpha_os.db 的 ohlcv_1h 表, 保证 AlphaEngine
(min_history_bars=72) 在割接后前 3 天不会因历史数据不足而拒单。

设计原则 (严禁重复造轮子, 全部复用现有封装):
  * 抓取与入库完全走 quant/hl/feed_watch.py 的 FeedWatcher:
      - fetch_candles / sync_candles_to_db 已内建 candleSnapshot 请求、
        SymbolResolver 符号归一 (AAPL -> xyz:AAPL)、INSERT OR REPLACE 幂等防重、
        UTC 'YYYY-MM-DD HH:MM:SS' 时间戳格式化;
      - 本脚本绝不自行手搓任何 HTTP 请求。
  * 本脚本只提供三个增量能力:
      1) --pool 自动读取当前活跃池标的 (trading_log.db / universe.db, 均只读打开);
      2) --hours 默认 200 (约 8.3 天, 相对 72 根门槛留足冗余);
      3) 回填后完整性体检: 每标的 Bar 数量 / 最早与最新 ts / 1H 时间断层检测
         (feed_watch.check_candles_freshness 只查最新 bar 滞后, 不查中间断层)。
  * 只允许写 ohlcv_1h 表 (且仅经 FeedWatcher.sync_candles_to_db);
    universe.db / trading_log.db / 体检阶段的 alpha_os.db 一律 mode=ro 只读。
  * 单标的失败自动重试退避, 重试后仍失败则跳过, 绝不中断整体回填。

用法示例:
  python quant/scripts/backfill_hl_history.py --pool
  python quant/scripts/backfill_hl_history.py --symbols AAPL,NVDA,BTC,ETH --hours 200
  python quant/scripts/backfill_hl_history.py --pool --pool-source universe
  python quant/scripts/backfill_hl_history.py --symbols BTC --hours 24 --db /tmp/test.db

退出码: 0 = 全部达标 (允许 WARN); 1 = 参数错误 / 池读取失败;
        2 = 流程完成但存在 FAIL 标的 (库内不足 72 根)。
"""

import argparse
import logging
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from quant.hl.feed_watch import FeedWatcher  # noqa: E402

MIN_HISTORY_BARS = 72          # AlphaEngine min_history_bars 硬门槛
DEFAULT_HOURS = 200            # 回填回溯小时数 (~8.3 天, > 72 根留冗余)
RETRY_DELAYS_SEC = (2.0, 5.0)  # 单标的失败重试退避序列 (共 3 次尝试)
MAX_GAPS_SHOWN = 5             # 报告中每标的最多展示的断层区间数

# 数据目录以 config.paths 单一事实源为准 (旧硬编码 quant/data/ 已随数据迁移失效:
# alpha_os 会落到空壳并静默建库、trading_log 会读到残留桩; 2026-09-21 收口)
try:
    from config.paths import get_db_path as _get_db_path
    _DEFAULT_DB = _get_db_path('alpha_os.db')
    _TRADING_LOG_DB = _get_db_path('trading_log.db')
except Exception:  # noqa: BLE001 - 极端场景回退根级 data/
    _DEFAULT_DB = os.path.join(ROOT, 'data', 'alpha_os.db')
    _TRADING_LOG_DB = os.path.join(ROOT, 'data', 'trading_log.db')
_UNIVERSE_DB = os.path.join(ROOT, 'quant', 'universe', 'universe.db')
_TS_FMT = '%Y-%m-%d %H:%M:%S'


def load_pool_symbols(source: str, resolver) -> List[str]:
    """只读读取当前活跃池标的, 返回清洁内部代码列表 (去重、保序)。

    :param source: 'trading_log' -> data/trading_log.db 的 pool_symbols 表
                   (生产实盘当前池的单一事实源, symbol 已是清洁代码);
                   'universe'    -> universe/universe.db 的 symbols 表
                   state='PRODUCTION' (币安风格如 'DRAMUSDT', 经 resolver 归一)。
    """
    if source == 'trading_log':
        db_path = _TRADING_LOG_DB
        sql = 'SELECT symbol FROM pool_symbols ORDER BY symbol'
    elif source == 'universe':
        db_path = _UNIVERSE_DB
        sql = "SELECT symbol FROM symbols WHERE state = 'PRODUCTION' ORDER BY symbol"
    else:
        raise ValueError(f'未知的池数据源: {source}')

    if not os.path.exists(db_path):
        raise FileNotFoundError(f'池数据库不存在: {db_path}')

    with sqlite3.connect(f'file:{db_path}?mode=ro', uri=True) as conn:
        rows = conn.execute(sql).fetchall()

    symbols: List[str] = []
    for (raw,) in rows:
        # resolver.from_hl_symbol: 'DRAMUSDT'->'DRAM', 'XYZ-AAPL'->'AAPL', 清洁代码幂等
        clean = resolver.from_hl_symbol(str(raw))
        if clean and clean not in symbols:
            symbols.append(clean)
    return symbols


def detect_hour_gaps(ts_list: List[str]) -> Tuple[List[Tuple[str, str, int]], int]:
    """按 1H 间隔遍历 ts 序列, 检测中间时间断层 (纯函数, 可离线单测)。

    :param ts_list: 'YYYY-MM-DD HH:MM:SS' 格式的 UTC 时间戳列表 (无需预排序)
    :return: (断层列表 [(断层前一根 ts, 断层后一根 ts, 缺失小时数)], 解析失败条数)
    """
    parsed: List[Tuple[datetime, str]] = []
    parse_errors = 0
    for ts in sorted(ts_list):
        try:
            parsed.append((datetime.strptime(ts, _TS_FMT).replace(tzinfo=timezone.utc), ts))
        except (ValueError, TypeError):
            parse_errors += 1

    gaps: List[Tuple[str, str, int]] = []
    for (dt_prev, ts_prev), (dt_cur, ts_cur) in zip(parsed, parsed[1:]):
        delta_hours = int((dt_cur - dt_prev).total_seconds() // 3600)
        if delta_hours > 1:
            gaps.append((ts_prev, ts_cur, delta_hours - 1))
    return gaps, parse_errors


def build_integrity_report(db_path: str, symbols: List[str]) -> List[Dict]:
    """只读查询目标库 ohlcv_1h, 为每个标的生成完整性体检条目。"""
    entries: List[Dict] = []

    def _empty_entry(sym: str, error: str) -> Dict:
        return {
            'symbol': sym, 'bars': 0, 'first_ts': None, 'last_ts': None,
            'gap_count': 0, 'missing_hours': 0, 'gaps': [], 'parse_errors': 0,
            'enough': False, 'status': 'FAIL', 'error': error,
        }

    if not os.path.exists(db_path):
        for sym in symbols:
            entries.append(_empty_entry(sym, f'目标库文件不存在: {db_path}'))
        return entries

    conn = sqlite3.connect(f'file:{db_path}?mode=ro', uri=True)
    try:
        for sym in symbols:
            try:
                rows = conn.execute(
                    'SELECT ts FROM ohlcv_1h WHERE symbol = ? ORDER BY ts', (sym,)
                ).fetchall()
            except sqlite3.OperationalError as exc:  # 例如 ohlcv_1h 表尚不存在
                entries.append(_empty_entry(sym, f'查询失败: {exc}'))
                continue

            ts_list = [r[0] for r in rows if r[0]]
            bars = len(ts_list)
            if bars == 0:
                entries.append(_empty_entry(sym, 'NO_DATA (库内 0 根)'))
                continue

            gaps, parse_errors = detect_hour_gaps(ts_list)
            enough = bars >= MIN_HISTORY_BARS
            if not enough:
                status = 'FAIL'
            elif gaps or parse_errors:
                status = 'WARN'
            else:
                status = 'PASS'
            entries.append({
                'symbol': sym, 'bars': bars,
                'first_ts': ts_list[0], 'last_ts': ts_list[-1],
                'gap_count': len(gaps),
                'missing_hours': sum(g[2] for g in gaps),
                'gaps': gaps, 'parse_errors': parse_errors,
                'enough': enough, 'status': status, 'error': None,
            })
    finally:
        conn.close()
    return entries


def print_report(entries: List[Dict]) -> None:
    """打印完整性体检报告 (含时间断层明细)。"""
    now_utc = datetime.now(timezone.utc).strftime(_TS_FMT)
    print(f'\n=== 回填完整性体检报告 (UTC {now_utc}, 门槛 {MIN_HISTORY_BARS} 根) ===')
    for e in entries:
        sym = e['symbol']
        if e['bars'] == 0:
            print(f"  - {sym:<12}: [{e['status']}] 库内 0 根 Bar ({e['error']})")
            continue
        print(f"  - {sym:<12}: [{e['status']}] Bars={e['bars']} | 最早={e['first_ts']} | "
              f"最新={e['last_ts']} | 断层={e['gap_count']} 处 / 共缺 {e['missing_hours']} 根")
        for g in e['gaps'][:MAX_GAPS_SHOWN]:
            print(f'        缺口: {g[0]} -> {g[1]} (缺 {g[2]} 小时)')
        if e['gap_count'] > MAX_GAPS_SHOWN:
            rest = e['gap_count'] - MAX_GAPS_SHOWN
            print(f'        ... 另有 {rest} 处缺口未展示')
        if e['parse_errors']:
            print(f"        [NOTE] {e['parse_errors']} 条 ts 解析失败已跳过")
    n_pass = sum(1 for e in entries if e['status'] == 'PASS')
    n_warn = sum(1 for e in entries if e['status'] == 'WARN')
    n_fail = sum(1 for e in entries if e['status'] == 'FAIL')
    print(f'  汇总: PASS={n_pass} WARN={n_warn} FAIL={n_fail} '
          f'(PASS=达标无断层; WARN=达标但存在中间断层; FAIL=不足 {MIN_HISTORY_BARS} 根)')


def backfill_symbol(watcher: FeedWatcher, symbol: str, hours: int, db_path: str) -> int:
    """单标的回填: 直接复用 FeedWatcher.sync_candles_to_db (幂等 INSERT OR REPLACE),
    外层带重试退避; 重试耗尽仍无数据则返回 0 (由调用方跳过, 不中断整体)。"""
    attempts = len(RETRY_DELAYS_SEC) + 1
    for i in range(attempts):
        try:
            written = watcher.sync_candles_to_db([symbol], hours=hours, target_db=db_path)
        except Exception as exc:  # sync 内部已按标的捕获, 此处兜底防御
            written = 0
            print(f'  [{symbol}] 第 {i + 1}/{attempts} 次尝试异常: {exc}')
        if written > 0:
            return written
        if i < attempts - 1:
            delay = RETRY_DELAYS_SEC[i]
            print(f'  [{symbol}] 第 {i + 1}/{attempts} 次尝试未写入数据, {delay:.0f}s 后重试...')
            time.sleep(delay)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description='Hyperliquid 历史 1H K 线批量回填工具 (复用 FeedWatcher, 幂等入库, 含断层体检)')
    parser.add_argument('--symbols', type=str, default=None,
                        help='标的列表, 逗号分隔 (如 AAPL,NVDA,BTC,ETH)')
    parser.add_argument('--pool', action='store_true',
                        help='自动读取当前活跃池标的 (免手敲)')
    parser.add_argument('--universe', action='store_true',
                        help='回填 HL 全部 HIP-2 美股标的 (~102 只, 经 hl_meta 快照解析)')
    parser.add_argument('--pool-source', type=str, choices=('trading_log', 'universe'),
                        default='trading_log',
                        help="池数据源: trading_log=实盘 pool_symbols (默认), "
                             "universe=symbols 表 state='PRODUCTION'")
    parser.add_argument('--hours', type=int, default=DEFAULT_HOURS,
                        help=f'回溯小时数 (默认 {DEFAULT_HOURS}, 约 8.3 天)')
    parser.add_argument('--db', type=str, default=_DEFAULT_DB,
                        help='目标数据库路径 (默认 config.paths 解析的 alpha_os.db)')
    args = parser.parse_args()

    if not args.symbols and not args.pool and not args.universe:
        print('[Backfill] 错误: --symbols / --pool / --universe 至少需给出一个。', file=sys.stderr)
        return 1
    if args.hours < 1:
        print('[Backfill] 错误: --hours 必须 >= 1。', file=sys.stderr)
        return 1

    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    watcher = FeedWatcher(db_path=args.db)

    symbols: List[str] = []
    if args.symbols:
        for s in args.symbols.split(','):
            clean = watcher.resolver.from_hl_symbol(s)
            if clean and clean not in symbols:
                symbols.append(clean)
    if args.pool:
        try:
            pool = load_pool_symbols(args.pool_source, watcher.resolver)
        except Exception as exc:
            print(f'[Backfill] 错误: 读取活跃池失败 (--pool-source={args.pool_source}): {exc}',
                  file=sys.stderr)
            return 1
        if not pool:
            print(f'[Backfill] 错误: 活跃池为空 (--pool-source={args.pool_source})。',
                  file=sys.stderr)
            return 1
        print(f'[Backfill] 活跃池 (--pool-source={args.pool_source}): {pool}')
        for s in pool:
            if s not in symbols:
                symbols.append(s)
    if args.universe:
        # T-32: 全宇宙 HIP-2 标的解析 (hl_meta 快照) — 面包度门禁数据面修复的回填入口
        uni = watcher.resolver.list_hip2_symbols()
        if not uni:
            print('[Backfill] 错误: --universe 解析到 0 只标的 (hl_meta.json 未加载或为空?)。',
                  file=sys.stderr)
            return 1
        print(f'[Backfill] HIP-2 全宇宙: {len(uni)} 只')
        for s in uni:
            if s not in symbols:
                symbols.append(s)

    print(f'[Backfill] 目标库: {args.db} | 标的 {len(symbols)} 只: {symbols} | 回溯 {args.hours}h')
    total_written = 0
    failed: List[str] = []
    for sym in symbols:
        written = backfill_symbol(watcher, sym, args.hours, args.db)
        if written > 0:
            total_written += written
            print(f'  [{sym}] 写入/更新 {written} 根 Bar')
        else:
            failed.append(sym)
            print(f'  [{sym}] [WARN] 重试后仍无数据, 已跳过 (本地无网络或该标的暂无 HL 1H K 线)')
    failed_txt = ','.join(failed) if failed else '无'
    print(f'[Backfill] 抓取阶段完成: 共写入/更新 {total_written} 根 Bar; 失败标的: {failed_txt}')

    entries = build_integrity_report(args.db, symbols)
    print_report(entries)

    if any(e['status'] == 'FAIL' for e in entries):
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
