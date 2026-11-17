#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
XNLH Hyperliquid 高频市场数据采集器 (market_collector)
======================================================
服务定位:
  轻量常驻采集进程, 维护精选活跃标的 (美股/韩股) L2 盘口深度与成交信息,
  用于积累盘中真实价差分布 (In-Session TWAS) 与微观订单流, 为高频做市与套利研究提供数据底座。

双引擎架构:
  1. WebSocket 引擎 (默认, --engine ws):
     - 连接 Hyperliquid l2Book WS 实时流 (20 标的全量订阅), 消耗 0 REST 权重预算 (不挤占实盘交易)。
     - 1s 降采样落盘, 顶档 5 档未变化去重, 10s 缓冲区批量 Gzip 压缩追加。
  2. REST 轮询引擎 (--engine rest, 兼容回退):
     - 5s/轮轮询, 内置 RequestBudget(480) 严格限流。

核心设计与安全防线:
  1. 存储压缩: 按标的+小时分片采用 Python 内置 Gzip 压缩追加 ({symbol}/{YYYYMMDD_HH}.jsonl.gz),
     稳态写入约 47MB/天, 14 天 TTL 滚动仅约 660MB。
  2. 滚动 TTL: 内置 14 天自动淘汰机制, 启动及每小时定时扫描清理超期分片, 物理杜绝打满磁盘。
  3. 物理隔离: 纯只读公共 Info API / WS, 零私钥依赖, 零写入 trading_log.db, 完全不影响撮合主引擎 xnlh-real。
  4. 进程锁与信号: fcntl.flock 文件锁防重入; 捕获 SIGINT/SIGTERM 优雅 flush 关流退出。
  5. 会话打标: 自动识别每个标的是否处于该市场真实交易时段 (in_sess: true/false)。

用法:
  python3 quant/scripts/market_collector.py                    # 默认 WS 引擎运行 (20只标的, 0权重, 14天TTL)
  python3 quant/scripts/market_collector.py --engine rest      # REST 轮询回退模式
  python3 quant/scripts/market_collector.py --duration 10 --dry-run
"""
import argparse
import asyncio
try:
    import fcntl
except ImportError:
    fcntl = None
    import msvcrt
import gzip
import json
import logging
import math
import os
import signal
import sys
import time
from collections import defaultdict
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

try:
    import websockets
except ImportError:
    websockets = None

from quant.hl.client import HyperliquidClient
from quant.hl.symbols import get_symbol_resolver
from quant.core.sessions import classify_session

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
    return _PROJECT_DIR / 'data' / 'market_data'


def get_default_trades_dir() -> Path:
    env_dir = os.environ.get('XNLH_DATA_DIR')
    if env_dir:
        return Path(env_dir) / 'trades'
    return _PROJECT_DIR / 'data' / 'trades'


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
        # A stopped collector must not report success with unwritten samples.
        errors = []
        for symbol in list(self.buffers):
            try:
                self.flush_symbol(symbol)
            except Exception as exc:
                errors.append(f"{symbol}: {exc}")
            if self.buffers.get(symbol):
                errors.append(f"{symbol}: {len(self.buffers[symbol])} records not flushed")
        if errors:
            raise OSError("Collector final flush failed: " + "; ".join(errors))


class RequestBudget:
    """Thread-safe rolling-minute research budget, including every retry."""
    def __init__(self, limit=480, clock=time.monotonic, sleep=time.sleep, stop_requested=None):
        from collections import deque
        import threading
        self.limit, self.clock, self.sleep = limit, clock, sleep
        self.calls, self.lock = deque(), threading.Lock()
        self.stop_requested = stop_requested

    def acquire(self, weight=2):
        if weight <= 0 or weight > self.limit:
            raise ValueError('invalid request weight')
        while True:
            if self.stop_requested is not None and self.stop_requested():
                raise CollectorStopped("Collector stopped before REST request")
            with self.lock:
                now = self.clock()
                while self.calls and self.calls[0][0] <= now - 60:
                    self.calls.popleft()
                if sum(w for _, w in self.calls) + weight <= self.limit:
                    self.calls.append((now, weight))
                    return
                delay = max(0.01, self.calls[0][0] + 60 - now)
            # Signal handlers only change a boolean; no Event/Condition lock
            # can be re-entered by a SIGTERM on the main thread.
            self.sleep(min(delay, 0.1) if self.stop_requested is not None else delay)


class CollectorStopped(Exception):
    """A local stop request, not an exchange/network failure."""


class WsMarketCollector:
    """Hyperliquid l2Book WebSocket 实时流采集器 (零 REST 权重, 1Hz 降采样去重)"""
    WS_URL = 'wss://api.hyperliquid.xyz/ws'
    PING_S = 20
    STALL_S = 30
    CLOSE_TIMEOUT_S = 2

    def __init__(
        self,
        symbols=None,
        levels: int = 5,
        interval_s: float = 1.0,
        data_dir: Path = None,
        ttl_days: int = 14,
        dry_run: bool = False,
        with_trades: bool = True,
        trades_dir: Path = None,
    ):
        self.symbols = symbols or DEFAULT_TARGET_SYMBOLS
        self.levels = levels
        self.interval_s = max(0.5, interval_s)
        self.data_dir = Path(data_dir or get_default_data_dir())
        self.ttl_days = ttl_days
        self.dry_run = dry_run
        self.with_trades = with_trades
        self.trades_dir = Path(trades_dir or get_default_trades_dir())

        self.writer = MarketDataWriter(self.data_dir) if not dry_run else None
        self.trades_writer = MarketDataWriter(self.trades_dir) if (with_trades and not dry_run) else None
        self.trades_buf = defaultdict(list)

        self.resolver = get_symbol_resolver()
        self.api_to_sym = {}
        self.sym_to_api = {}
        self.target_meta = {}
        for s in self.symbols:
            api_name = self.resolver.to_api_name(s) if self.resolver.has_symbol(s) else f"xyz:{s}"
            try:
                market = classify_session(s)
            except Exception:
                market = 'US'
            self.api_to_sym[api_name] = s
            self.sym_to_api[s] = api_name
            self.target_meta[s] = {'market': market, 'api_name': api_name}

        self.books = {}
        self.last_written = {}
        self.stats = {'msgs': 0, 'written': 0, 'dedup': 0, 'reconnects': 0, 'trades_recv': 0, 'trades_written': 0}
        self.last_msg_time = time.time()
        self._last_ttl = 0.0
        self.running = True
        self._loop = None
        self._stop_event = None

    def request_stop(self):
        self.running = False
        if self._loop is not None and self._stop_event is not None:
            self._loop.call_soon_threadsafe(self._stop_event.set)

    def prune_old_files(self):
        if self.dry_run:
            return
        now_ts = time.time()
        max_age_s = self.ttl_days * 86400
        dirs_to_prune = [self.data_dir]
        if self.with_trades and self.trades_dir:
            dirs_to_prune.append(self.trades_dir)

        for target_dir in dirs_to_prune:
            if not target_dir.exists():
                continue
            del_count, reclaimed_bytes = 0, 0
            for gz_file in target_dir.glob("*/*.jsonl.gz"):
                try:
                    stat = gz_file.stat()
                    if now_ts - stat.st_mtime > max_age_s:
                        reclaimed_bytes += stat.st_size
                        gz_file.unlink()
                        del_count += 1
                except Exception as e:
                    logger.warning(f"Failed to check/delete {gz_file}: {e}")

            total_size = sum(f.stat().st_size for f in target_dir.glob("*/*.jsonl.gz"))
            mb = total_size / (1024 * 1024)
            logger.info(f"[TTL 清理] [{target_dir.name}] 删除超期文件 {del_count} 个 (释放 {reclaimed_bytes/1024:.1f} KB) | "
                        f"当前保留数据总量: {mb:.1f} MB (上限 {self.ttl_days} 天)")
        self._last_ttl = now_ts

    def _snapshot_record(self, api_name: str, sym: str, book, ts_ms: int) -> dict:
        levels = book.get('levels') or [[], []]
        try:
            bids = [(float(l['px']), float(l['sz'])) for l in (levels[0] or [])[:self.levels]]
            asks = [(float(l['px']), float(l['sz'])) for l in (levels[1] or [])[:self.levels]]
        except (KeyError, TypeError, ValueError):
            return None
        if not bids or not asks:
            return None
        mid = (bids[0][0] + asks[0][0]) / 2.0
        sp_bps = (asks[0][0] - bids[0][0]) / mid * 10000.0 if mid > 0 else 0.0
        if mid <= 0 or not math.isfinite(mid) or sp_bps < 0 or not math.isfinite(sp_bps):
            return None
        market = self.target_meta.get(sym, {}).get('market', 'US')
        now_utc = datetime.now(timezone.utc)
        return {
            'ts': ts_ms,
            'request_time_ms': int(now_utc.timestamp() * 1000),
            'recv_time_ms': int(now_utc.timestamp() * 1000),
            'event_time': datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),
            'venue': 'hyperliquid',
            'data_kind': 'l2_snapshot',
            'sym': sym,
            'mkt': market,
            'in_sess': is_in_session(market, now_utc),
            'mid': round(mid, 4),
            'sp_bps': round(sp_bps, 2),
            'bids': [(round(p, 4), round(s, 2)) for p, s in bids],
            'asks': [(round(p, 4), round(s, 2)) for p, s in asks],
            'feed': 'ws',
        }

    def _trade_record(self, sym: str, t: dict, recv_ms: int) -> dict | None:
        try:
            px = float(t['px'])
            sz = float(t['sz'])
            ts_ms = int(t['time'])
        except (KeyError, TypeError, ValueError):
            return None
        if px <= 0 or sz <= 0:
            return None
        market = self.target_meta.get(sym, {}).get('market', 'US')
        now_utc = datetime.now(timezone.utc)
        return {
            'ts': ts_ms,
            'recv_time_ms': recv_ms,
            'event_time': datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),
            'venue': 'hyperliquid',
            'data_kind': 'trade',
            'sym': sym,
            'mkt': market,
            'in_sess': is_in_session(market, now_utc),
            'side': t.get('side'),
            'px': round(px, 6),
            'sz': round(sz, 8),
            'notional': round(px * sz, 4),
            'tid': t.get('tid'),
            'hash': t.get('hash'),
            'users': t.get('users') or [],
            'feed': 'ws',
        }

    def _sample_books(self):
        now_ms = int(time.time() * 1000)
        hour_str = datetime.now(timezone.utc).strftime('%Y%m%d_%H')
        for api_name, entry in list(self.books.items()):
            raw_levels = entry.get('levels') or [[], []]
            top_levels = [(raw_levels[0] or [])[:self.levels], (raw_levels[1] or [])[:self.levels]]
            sig = json.dumps(top_levels, separators=(',', ':'))
            if sig == self.last_written.get(api_name):
                self.stats['dedup'] += 1
                continue
            sym = entry['sym']
            record = self._snapshot_record(api_name, sym, entry, entry.get('time') or now_ms)
            if not record:
                continue
            if self.dry_run:
                logger.info(f"[DRY-RUN] [L2] {sym} mid={record['mid']} sp_bps={record['sp_bps']} "
                            f"bids={len(record['bids'])} asks={len(record['asks'])}")
            elif self.writer:
                self.writer.write_record(sym, record, hour_str)
            self.last_written[api_name] = sig
            self.stats['written'] += 1

    def _drain_trades(self):
        if self.with_trades and self.trades_buf:
            for sym, recs in list(self.trades_buf.items()):
                if not recs:
                    continue
                consumed = 0
                try:
                    for r in recs:
                        h_str = datetime.fromtimestamp(r['ts'] / 1000.0, tz=timezone.utc).strftime('%Y%m%d_%H')
                        if self.dry_run:
                            logger.info(f"[DRY-RUN] [TRADE] {sym} {r['side']} px={r['px']} sz={r['sz']}")
                        elif self.trades_writer:
                            self.trades_writer.write_record(sym, r, h_str)
                        consumed += 1
                finally:
                    # On a later write failure, already transferred records
                    # belong to the writer buffer, not to the retry queue.
                    del recs[:consumed]
                    self.stats['trades_written'] += consumed
            self.trades_buf.clear()

    def flush_tick(self, *, prune=True):
        self._sample_books()
        self._drain_trades()
        if self.writer and (time.time() - self.writer.last_flush >= 10.0):
            self.writer.flush()
        if self.trades_writer and (time.time() - self.trades_writer.last_flush >= 10.0):
            self.trades_writer.flush()
        if prune and time.time() - self._last_ttl > 3600:
            self.prune_old_files()

    async def _consume(self, ws):
        async for raw in ws:
            self.last_msg_time = time.time()
            self.stats['msgs'] += 1
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            channel = msg.get('channel')
            if channel == 'l2Book':
                data = msg.get('data') or {}
                coin = data.get('coin')
                sym = self.api_to_sym.get(coin)
                if sym is not None:
                    self.books[coin] = {'levels': data.get('levels') or [], 'time': data.get('time', 0), 'sym': sym}
            elif channel == 'trades' and self.with_trades:
                data = msg.get('data')
                items = data if isinstance(data, list) else [data]
                recv_ms = int(time.time() * 1000)
                for t in items:
                    if not isinstance(t, dict):
                        continue
                    sym = self.api_to_sym.get(t.get('coin'))
                    if sym is None:
                        continue
                    try:
                        rec = self._trade_record(sym, t, recv_ms)
                        if rec is not None:
                            self.trades_buf[sym].append(rec)
                            self.stats['trades_recv'] += 1
                    except Exception as e:
                        logger.warning(f"trade record error: {e}")

    async def _pinger(self, ws):
        while True:
            await asyncio.sleep(self.PING_S)
            try:
                await ws.send(json.dumps({'method': 'ping'}))
            except Exception:
                return

    async def _flusher(self):
        while True:
            await asyncio.sleep(self.interval_s)
            try:
                self.flush_tick()
            except Exception as exc:
                logger.warning(f'flush_tick 异常 (非致命): {exc}')

    async def _watchdog(self):
        while True:
            await asyncio.sleep(5.0)
            if time.time() - self.last_msg_time > self.STALL_S:
                logger.warning(f'WS 静默超过 {self.STALL_S}s, 触发断线重连')
                return

    async def _duration_timer(self, remaining: float):
        await asyncio.sleep(remaining)

    async def session(self, max_duration: float = None):
        if websockets is None:
            raise RuntimeError("websockets 库未安装, 请先执行 pip install websockets")
        subs = [{'method': 'subscribe', 'subscription': {'type': 'l2Book', 'coin': self.sym_to_api[s]}} for s in self.symbols]
        if self.with_trades:
            subs.extend([{'method': 'subscribe', 'subscription': {'type': 'trades', 'coin': self.sym_to_api[s]}} for s in self.symbols])

        # Cancellation must also reach connection/subscription waits, not only recv.
        tasks = []
        try:
            async with websockets.connect(
                self.WS_URL, ping_interval=None, open_timeout=15,
                close_timeout=self.CLOSE_TIMEOUT_S,
            ) as ws:
                for subscription in subs:
                    await ws.send(json.dumps(subscription))
                self.last_msg_time = time.time()
                logger.info(f'已通过 WebSocket 订阅 {len(self.symbols)} 个标的 (l2Book + trades={self.with_trades}) (零 REST 权重) | '
                            f'L2: {self.data_dir} | Trades: {self.trades_dir}')
                tasks = [
                    asyncio.create_task(self._consume(ws)),
                    asyncio.create_task(self._pinger(ws)),
                    asyncio.create_task(self._flusher()),
                    asyncio.create_task(self._watchdog()),
                ]
                if max_duration is not None and max_duration > 0:
                    tasks.append(asyncio.create_task(self._duration_timer(max_duration)))
                try:
                    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()
                finally:
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            # All producers are joined before any caller drains shared buffers.
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _run_sessions(self, duration_s: int = 0):
        started = time.time()
        backoff = 2.0
        self.prune_old_files()

        while self.running:
            remaining = (duration_s - (time.time() - started)) if duration_s > 0 else None
            if remaining is not None and remaining <= 0:
                break
            try:
                await self.session(max_duration=remaining)
                logger.warning('WS 会话正常关闭, 重连')
                backoff = 2.0
            except Exception as exc:
                if not self.running:
                    break
                logger.warning(f'WS 异常: {type(exc).__name__}: {exc} — {backoff:.0f}s 后重连')
            self.stats['reconnects'] += 1
            if self.writer:
                self.writer.flush()
            if self.trades_writer:
                self.trades_writer.flush()
            if duration_s > 0 and (time.time() - started) >= duration_s:
                break
            if not self.running:
                break
            await asyncio.sleep(min(backoff, remaining if remaining else backoff))
            backoff = min(backoff * 2, 60.0)

    def _finish_writers(self):
        errors = []
        # Independently drain both streams even when one output path fails.
        for drain in (self._sample_books, self._drain_trades):
            try:
                drain()
            except Exception as exc:
                errors.append(f"pending records: {exc}")
        for writer in (self.writer, self.trades_writer):
            if writer is None:
                continue
            try:
                writer.close_all()
            except Exception as exc:
                errors.append(str(exc))
        if errors:
            raise OSError("WS collector shutdown: " + "; ".join(errors))

    async def run_async(self, duration_s: int = 0):
        self._loop = asyncio.get_running_loop()
        self._stop_event = asyncio.Event()
        runner = stop_waiter = None
        try:
            if not self.running:
                return
            runner = asyncio.create_task(self._run_sessions(duration_s))
            stop_waiter = asyncio.create_task(self._stop_event.wait())
            done, _ = await asyncio.wait((runner, stop_waiter), return_when=asyncio.FIRST_COMPLETED)
            if runner in done:
                runner.result()
        finally:
            for task in (runner, stop_waiter):
                if task is not None and not task.done():
                    task.cancel()
            await asyncio.gather(*(t for t in (runner, stop_waiter) if t is not None),
                                 return_exceptions=True)
            self._loop = None
            self._stop_event = None
            self._finish_writers()
        logger.info(f"WS 采集器停止 | 累计统计: {self.stats}")

    def run(self, duration_s: int = 0):
        asyncio.run(self.run_async(duration_s=duration_s))


class MarketCollector:
    """REST 轮询版市场数据采集器 (兼容回退引擎)"""

    def __init__(
        self,
        symbols=None,
        levels: int = 5,
        interval_s: float = 5.0,
        data_dir: Path = None,
        ttl_days: int = 14,
        dry_run: bool = False,
        **kwargs
    ):
        self.symbols = symbols or DEFAULT_TARGET_SYMBOLS
        self.levels = levels
        self.interval_s = max(5.0, interval_s)
        self.request_budget = RequestBudget(480, stop_requested=lambda: not self.running)
        self.fetch_errors = 0
        self.data_dir = data_dir or get_default_data_dir()
        self.ttl_days = ttl_days
        self.dry_run = dry_run
        self.running = True

        self.resolver = get_symbol_resolver()
        self.client = HyperliquidClient(timeout_s=6.0, max_retries=2,
                                        request_limiter=self.request_budget)
        self.writer = MarketDataWriter(self.data_dir) if not dry_run else None

        self.target_meta = {}
        for s in self.symbols:
            try:
                market = classify_session(s)
            except Exception:
                market = 'US'
            api_name = self.resolver.to_api_name(s) if self.resolver.has_symbol(s) else f"xyz:{s}"
            self.target_meta[s] = {'market': market, 'api_name': api_name}

        self.last_prune_time = 0.0

    def request_stop(self):
        # Called directly by Python signal handlers: never take a thread lock.
        self.running = False

    def _wait_interval(self, seconds):
        deadline = time.monotonic() + seconds
        while self.running:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(remaining, 0.1))

    def prune_old_files(self):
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
            if not self.running:
                return None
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
        except CollectorStopped:
            return None
        except Exception as e:
            self.fetch_errors += 1
            logger.warning('L2 fetch failed for %s: %s (errors=%s, http429=%s)',
                           symbol, e, self.fetch_errors, self.client.http_429_count)
            return None

    def run_cycle(self, executor: ThreadPoolExecutor, hour_str: str) -> int:
        futures = {executor.submit(self._fetch_single_book, s): s for s in self.symbols}
        saved_count = 0
        for f in futures:
            if not self.running:
                # Join already-running bounded HTTP requests; do not start queued ones.
                for pending in futures:
                    pending.cancel()
            if f.cancelled():
                continue
            res = f.result()
            if res:
                saved_count += 1
                if self.writer:
                    record_hour = datetime.fromtimestamp(res['ts'] / 1000, timezone.utc).strftime('%Y%m%d_%H')
                    self.writer.write_record(res['sym'], res, record_hour)
        return saved_count

    def run(self, duration_s: int = 0):
        logger.info(f"启动 XNLH 市场数据采集器 (REST 模式): {len(self.symbols)} 标的 | "
                    f"节拍: {self.interval_s:.1f}s | 深度: {self.levels}档 | "
                    f"目录: {self.data_dir} | TTL: {self.ttl_days}天")
        logger.info(f"标的池: {', '.join(self.symbols)}")

        self.prune_old_files()

        start_time = time.time()
        cycle_count = 0
        total_records = 0

        try:
            with ThreadPoolExecutor(max_workers=min(5, len(self.symbols))) as executor:
                while self.running:
                    t0 = time.time()
                    now_utc = datetime.now(timezone.utc)
                    hour_str = now_utc.strftime('%Y%m%d_%H')

                    if t0 - self.last_prune_time > 3600:
                        self.prune_old_files()

                    saved = self.run_cycle(executor, hour_str)
                    cycle_count += 1
                    total_records += saved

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

                    spent = time.time() - t0
                    sleep_s = max(0.05, self.interval_s - spent)
                    self._wait_interval(sleep_s)

        finally:
            if self.writer:
                self.writer.close_all()
        logger.info(f"REST 采集器安全停止, 共采集 {total_records} 根 L2 快照")


def acquire_process_lock(lock_file_path: Path):
    """文件锁: 保证云端或本地同一时刻仅有唯一一个采集实例在跑"""
    lock_file_path.parent.mkdir(parents=True, exist_ok=True)
    if fcntl is not None:
        f = open(lock_file_path, 'w')
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            f.write(f"{os.getpid()}\n")
            f.flush()
            return f
        except (IOError, BlockingIOError):
            f.close()
            logger.error(f"无法获取进程锁 {lock_file_path}, 已有其他采集器实例在运行, 退出")
            sys.exit(1)

    # Windows fallback using msvcrt.locking on byte 0 without truncating an active lock file first.
    f = open(lock_file_path, 'a+')
    try:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        f.seek(0)
        f.truncate()
        f.write(f"{os.getpid()}\n")
        f.flush()
        return f
    except OSError:
        f.close()
        logger.error(f"无法获取进程锁 {lock_file_path}, 已有其他采集器实例在运行, 退出")
        sys.exit(1)


def release_process_lock(lock_file) -> None:
    if lock_file is None:
        return
    try:
        if fcntl is not None:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        else:
            lock_file.seek(0)
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
    except Exception:
        pass
    try:
        lock_file.close()
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser(description="XNLH Hyperliquid L2 盘口数据采集器")
    parser.add_argument('--symbols', type=str, default=None,
                        help="逗号分隔标的代码, 默认读取 Top 20 活跃股")
    parser.add_argument('--levels', type=int, default=5,
                        help="盘口档位深度 (默认 5 档)")
    parser.add_argument('--interval', type=float, default=1.0,
                        help="采样/轮询间隔秒数 (WS 默认 1.0s; REST 最小 5.0s)")
    parser.add_argument('--engine', type=str, choices=['ws', 'rest'], default='ws',
                        help="采集引擎: ws (默认, 0 REST权重, 1Hz降采样去重) 或 rest (5s轮询, 480权重/分)")
    parser.add_argument('--data-dir', type=str, default=None,
                        help="数据存储根目录 (默认 $XNLH_DATA_DIR/market_data 或仓库根 data/market_data)")
    parser.add_argument('--ttl-days', type=int, default=14,
                        help="保留天数上限, 超期自动删除 (默认 14 天)")
    parser.add_argument('--duration', type=int, default=0,
                        help="测试运行指定秒数后退出, 默认 0 = 持续常驻")
    parser.add_argument('--with-trades', action='store_true', default=True,
                        help="同时订阅并落盘成交流 trades (默认开启)")
    parser.add_argument('--no-trades', dest='with_trades', action='store_false',
                        help="禁用成交流 trades 订阅")
    parser.add_argument('--trades-dir', type=str, default=None,
                        help="成交流数据存储目录 (默认 $XNLH_DATA_DIR/trades 或仓库根 data/trades)")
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

    kwargs = {}
    if args.engine == 'ws':
        kwargs['with_trades'] = args.with_trades
        if args.trades_dir:
            kwargs['trades_dir'] = Path(args.trades_dir)

    CollectorCls = WsMarketCollector if args.engine == 'ws' else MarketCollector
    collector = CollectorCls(
        symbols=symbols,
        levels=args.levels,
        interval_s=args.interval,
        data_dir=data_dir,
        ttl_days=args.ttl_days,
        dry_run=args.dry_run,
        **kwargs
    )

    def handle_signal(sig, frame):
        collector.request_stop()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)
    if hasattr(signal, 'SIGBREAK'):
        signal.signal(signal.SIGBREAK, handle_signal)

    try:
        collector.run(duration_s=args.duration)
    finally:
        release_process_lock(lock_file)


if __name__ == '__main__':
    main()
