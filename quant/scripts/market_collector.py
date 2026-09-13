#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
XNLH Hyperliquid 高频市场数据采集器 (market_collector)
======================================================
服务定位:
  轻量常驻采集进程, 定时对精选活跃标的 (美股/韩股) 采集 L2 盘口深度与成交信息,
  用于积累盘中真实价差分布 (In-Session TWAS) 与微观订单流, 为高频做市与套利研究提供数据底座。

核心设计与安全防线:
  1. 存储压缩: 按小时分片采用 Python 内置 Gzip 压缩落盘 ({symbol}/{YYYYMMDD_HH}.jsonl.gz),
     单标的一天仅约 1.5~2.5 MB, 20 只标的录满一周仅约 140~200 MB。
  2. 滚动 TTL: 内置强制 14 天自动淘汰机制, 启动及每小时定时扫描清理超期分片, 物理杜绝打满磁盘。
  3. 物理隔离: 纯只读公共 Info API, 零私钥依赖, 零写入 trading_log.db, 完全不影响撮合主引擎 xnlh-real。
  4. 进程锁与信号: fcntl.flock 文件锁防重入; 捕获 SIGINT/SIGTERM 优雅 flush 关流退出。
  5. 会话打标: 自动识别每个标的是否处于该市场真实交易时段 (in_session: true/false)。

用法:
  python3 quant/scripts/market_collector.py                    # 默认参数运行 (20只标的, 1Hz, 14天TTL)
  python3 quant/scripts/market_collector.py --symbols SNDK,NVDA --duration 10 --dry-run
"""
import argparse
import fcntl
import gzip
import json
import logging
import os
import signal
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

# 路径自适应: 支持本地 WSL (/mnt/d/XNLH) 与云端部署 (/opt/xnlh/quant)
_FILE_DIR = Path(__file__).resolve().parent
_QUANT_DIR = _FILE_DIR.parent
_PROJECT_DIR = _QUANT_DIR.parent

for _p in (str(_QUANT_DIR), str(_PROJECT_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from quant.hl.client import HyperliquidClient
from quant.hl.symbols import get_symbol_resolver
from quant.trading.signal_builder import classify_session

# 默认 Top 20 活跃标的 (基于过去 35 天历史交易日日均成交额 ADV 实测)
DEFAULT_TARGET_SYMBOLS = [
    # 韩股 (4 只)
    'SKHX', 'SMSN', 'DRAM', 'SKHY',
    # 美股核心龙头与高频 (16 只)
    'SNDK', 'NVDA', 'TSLA', 'MU', 'GOOGL', 'INTC', 'MRVL', 'AAPL',
    'AMD', 'META', 'NBIS', 'HOOD', 'SOXL', 'SPCX', 'EWY', 'MSTR'
]

# 会话时间窗 (UTC 小时)
SESSIONS_UTC = {
    'KR': (0, 7),        # UTC 00:00 - 06:30
    'US': (13, 20),      # UTC 13:00 - 20:00 (夏令时 13:30 - 20:00)
    '24_7': (0, 24)
}

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('market_collector')


def get_default_data_dir() -> Path:
    env_dir = os.environ.get('XNLH_DATA_DIR')
    if env_dir:
        return Path(env_dir) / 'market_data'
    # 默认回退本地 quant/data/market_data
    return _QUANT_DIR / 'data' / 'market_data'


def is_in_session(market: str, dt_utc: datetime) -> bool:
    if market == '24_7':
        return True
    from quant.config.market_calendar import is_regular_session
    return is_regular_session(market, dt_utc)


class MarketDataWriter:
    """按标的 + 小时分片写入 .jsonl.gz, 采用独立 Gzip Member 追加机制 (RFC 1952)"""

    def __init__(self, base_dir: Path):
        self.base_dir = base_dir
        self.buffers = {}      # symbol -> list of json strings
        self.hour_map = {}     # symbol -> current hour_str
        self.last_flush = time.time()

    def write_record(self, symbol: str, record: dict, hour_str: str):
        # 跨小时强制刷新上一小时
        if self.hour_map.get(symbol) and self.hour_map[symbol] != hour_str:
            self.flush_symbol(symbol)

        self.hour_map[symbol] = hour_str
        if symbol not in self.buffers:
            self.buffers[symbol] = []

        line = json.dumps(record, separators=(',', ':')) + '\n'
        self.buffers[symbol].append(line)

    def flush_symbol(self, symbol: str):
        buf = self.buffers.get(symbol)
        if not buf:
            return
        hour_str = self.hour_map.get(symbol)
        if not hour_str:
            return

        sym_dir = self.base_dir / symbol
        sym_dir.mkdir(parents=True, exist_ok=True)
        filepath = sym_dir / f"{hour_str}.jsonl.gz"

        data_bytes = "".join(buf).encode('utf-8')
        compressed = gzip.compress(data_bytes, compresslevel=6)
        try:
            with open(filepath, 'ab') as f:
                f.write(compressed)
                f.flush()
            buf.clear()
        except Exception as e:
            logger.error(f"Flush error for {symbol}: {e}")

    def flush(self):
        for sym in list(self.buffers.keys()):
            self.flush_symbol(sym)
        self.last_flush = time.time()

    def close_all(self):
        self.flush()


class RequestBudget:
    """Thread-safe rolling-minute research budget, including every retry."""
    def __init__(self, limit=480, clock=time.monotonic, sleep=time.sleep):
        from collections import deque
        import threading
        self.limit, self.clock, self.sleep = limit, clock, sleep
        self.calls, self.lock = deque(), threading.Lock()

    def acquire(self, weight=2):
        if weight <= 0 or weight > self.limit:
            raise ValueError('invalid request weight')
        while True:
            with self.lock:
                now = self.clock()
                while self.calls and self.calls[0][0] <= now - 60:
                    self.calls.popleft()
                if sum(w for _, w in self.calls) + weight <= self.limit:
                    self.calls.append((now, weight))
                    return
                delay = max(0.01, self.calls[0][0] + 60 - now)
            self.sleep(delay)


class MarketCollector:
    def __init__(self, symbols: list, levels: int = 5, interval_s: float = 5.0,
                 data_dir: Path = None, ttl_days: int = 14, dry_run: bool = False):
        if not symbols or levels <= 0 or interval_s <= 0:
            raise ValueError('symbols, levels and interval must be positive')
        self.symbols = list(dict.fromkeys(symbols))
        self.levels = levels
        self.interval_s = max(5.0, interval_s)
        self.request_budget = RequestBudget(480)
        self.fetch_errors = 0
        self.data_dir = data_dir or get_default_data_dir()
        self.ttl_days = ttl_days
        self.dry_run = dry_run
        self.running = True

        self.resolver = get_symbol_resolver()
        self.client = HyperliquidClient(timeout_s=6.0, max_retries=2,
                                        request_limiter=self.request_budget)
        self.writer = MarketDataWriter(self.data_dir) if not dry_run else None

        # 标的元信息预热 (market, api_name)
        self.target_meta = {}
        for s in self.symbols:
            try:
                market = classify_session(s)
            except Exception:
                market = 'US'
            api_name = self.resolver.to_api_name(s) if self.resolver.has_symbol(s) else f"xyz:{s}"
            self.target_meta[s] = {'market': market, 'api_name': api_name}

        self.last_prune_time = 0.0

    def prune_old_files(self):
        """扫描删除超过 TTL 的过期分片文件"""
        if self.dry_run or not self.data_dir.exists():
            return
        now_ts = time.time()
        max_age_s = self.ttl_days * 86400
        del_count, reclaimed_bytes = 0, 0

        for gz_file in self.data_dir.glob("*/*.jsonl.gz"):
            try:
                stat = gz_file.stat()
                if now_ts - stat.st_mtime > max_age_s:
                    reclaimed_bytes += stat.st_size
                    gz_file.unlink()
                    del_count += 1
            except Exception as e:
                logger.warning(f"Failed to check/delete {gz_file}: {e}")

        # 计算当前数据总占用
        total_size = sum(f.stat().st_size for f in self.data_dir.glob("*/*.jsonl.gz"))
        mb = total_size / (1024 * 1024)
        logger.info(f"[TTL 清理] 删除超期文件 {del_count} 个 (释放 {reclaimed_bytes/1024:.1f} KB) | "
                    f"当前保留数据总量: {mb:.1f} MB (上限 {self.ttl_days} 天)")
        self.last_prune_time = now_ts

    def _fetch_single_book(self, symbol: str) -> dict:
        meta = self.target_meta[symbol]
        api_name = meta['api_name']
        market = meta['market']
        now = datetime.now(timezone.utc)
        ts_ms = int(now.timestamp() * 1000)

        in_sess = is_in_session(market, now)

        try:
            book = self.client.get_l2_book(api_name, depth_levels=self.levels)
            recv_ms = int(time.time() * 1000)
            bids = book.get('bids', [])
            asks = book.get('asks', [])
            if not bids or not asks:
                return None

            best_bid = bids[0][0]
            best_ask = asks[0][0]
            mid = (best_bid + best_ask) / 2.0
            spread_bps = (best_ask - best_bid) / mid * 10000.0 if mid > 0 else 0.0

            return {
                'ts': ts_ms,
                'request_time_ms': ts_ms,
                'recv_time_ms': recv_ms,
                'event_time': book.get('time_utc'),
                'venue': 'hyperliquid',
                'data_kind': 'l2_snapshot',
                'sym': symbol,
                'mkt': market,
                'in_sess': in_sess,
                'mid': round(mid, 4),
                'sp_bps': round(spread_bps, 2),
                'bids': [(round(p, 4), round(s, 2)) for p, s in bids[:self.levels]],
                'asks': [(round(p, 4), round(s, 2)) for p, s in asks[:self.levels]]
            }
        except Exception as e:
            self.fetch_errors += 1
            logger.warning('L2 fetch failed for %s: %s (errors=%s, http429=%s)',
                           symbol, e, self.fetch_errors, self.client.http_429_count)
            return None

    def run_cycle(self, executor: ThreadPoolExecutor, hour_str: str) -> int:
        futures = {executor.submit(self._fetch_single_book, s): s for s in self.symbols}
        saved_count = 0
        for f in futures:
            res = f.result()
            if res:
                saved_count += 1
                if self.writer:
                    record_hour = datetime.fromtimestamp(res['ts'] / 1000, timezone.utc).strftime('%Y%m%d_%H')
                    self.writer.write_record(res['sym'], res, record_hour)
        return saved_count

    def run(self, duration_s: int = 0):
        logger.info(f"启动 XNLH 市场数据采集器: {len(self.symbols)} 标的 | "
                    f"节拍: {self.interval_s:.1f}s | 深度: {self.levels}档 | "
                    f"目录: {self.data_dir} | TTL: {self.ttl_days}天")
        logger.info(f"标的池: {', '.join(self.symbols)}")

        self.prune_old_files()

        start_time = time.time()
        cycle_count = 0
        total_records = 0

        # 最多 5 线程并发请求，复用 HTTP 连接池
        with ThreadPoolExecutor(max_workers=min(5, len(self.symbols))) as executor:
            while self.running:
                t0 = time.time()
                now_utc = datetime.now(timezone.utc)
                hour_str = now_utc.strftime('%Y%m%d_%H')

                # 定时执行 TTL 清理 (每 3600 秒)
                if t0 - self.last_prune_time > 3600:
                    self.prune_old_files()

                saved = self.run_cycle(executor, hour_str)
                cycle_count += 1
                total_records += saved

                # 每 10 秒刷新一次缓冲区
                if self.writer and (time.time() - self.writer.last_flush > 10.0):
                    self.writer.flush()

                if cycle_count % 30 == 0:
                    elapsed = time.time() - start_time
                    logger.info(f"[采样心跳] 已运行 {elapsed:.0f}s ({cycle_count} 轮), "
                                f"累计入库快照 {total_records} 条, "
                                f"当前轮捕获 {saved}/{len(self.symbols)} 只标的")

                if duration_s > 0 and (time.time() - start_time) >= duration_s:
                    logger.info(f"已达到预定运行时间 {duration_s} 秒, 正常退出循环")
                    break

                # 控制循环节奏
                spent = time.time() - t0
                sleep_s = max(0.05, self.interval_s - spent)
                time.sleep(sleep_s)

        if self.writer:
            self.writer.flush()
            self.writer.close_all()
        logger.info(f"采集器安全停止, 共采集 {total_records} 根 L2 快照")


def acquire_process_lock(lock_file_path: Path):
    """文件锁: 保证云端或本地同一时刻仅有唯一一个采集实例在跑"""
    lock_file_path.parent.mkdir(parents=True, exist_ok=True)
    f = open(lock_file_path, 'w')
    try:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        f.write(f"{os.getpid()}\n")
        f.flush()
        return f
    except (IOError, BlockingIOError):
        logger.error(f"无法获取进程锁 {lock_file_path}, 已有其他采集器实例在运行, 退出")
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="XNLH Hyperliquid L2 盘口数据采集器")
    parser.add_argument('--symbols', type=str, default=None,
                        help="逗号分隔标的代码, 默认读取 Top 20 活跃股")
    parser.add_argument('--levels', type=int, default=5,
                        help="盘口档位深度 (默认 5 档)")
    parser.add_argument('--interval', type=float, default=5.0,
                        help="轮询间隔秒数 (最小5s; 研究请求含重试受480权重/分钟预算限制)")
    parser.add_argument('--data-dir', type=str, default=None,
                        help="数据存储根目录 (默认 $XNLH_DATA_DIR/market_data 或 quant/data/market_data)")
    parser.add_argument('--ttl-days', type=int, default=14,
                        help="保留天数上限, 超期自动删除 (默认 14 天)")
    parser.add_argument('--duration', type=int, default=0,
                        help="测试运行指定秒数后退出, 默认 0 = 持续常驻")
    parser.add_argument('--dry-run', action='store_true',
                        help="空跑模式: 只抓取打印, 不写入磁盘")
    args = parser.parse_args()

    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(',') if s.strip()]
    else:
        symbols = DEFAULT_TARGET_SYMBOLS

    data_dir = Path(args.data_dir) if args.data_dir else get_default_data_dir()
    lock_dir = data_dir.parent if data_dir.name == 'market_data' else data_dir
    lock_path = lock_dir / 'market_collector.lock'

    lock_file = None
    if not args.dry_run:
        lock_file = acquire_process_lock(lock_path)

    collector = MarketCollector(
        symbols=symbols,
        levels=args.levels,
        interval_s=args.interval,
        data_dir=data_dir,
        ttl_days=args.ttl_days,
        dry_run=args.dry_run
    )

    def handle_signal(sig, frame):
        logger.info(f"接收到停止信号 ({sig}), 正在优雅关闭并 flush 数据...")
        collector.running = False

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    try:
        collector.run(duration_s=args.duration)
    finally:
        if lock_file:
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
                lock_file.close()
            except Exception:
                pass


if __name__ == '__main__':
    main()
