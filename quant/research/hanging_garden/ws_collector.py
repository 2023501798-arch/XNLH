#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
空中花园 WS 采集器 — Hyperliquid l2Book WebSocket 实时流
========================================================
v2 数据底座: WS 订阅不占 REST 权重预算 → 20 标的全部实时, 粒度 1s (REST 版的 5 倍)。

设计:
  - 订阅 {type: l2Book, coin: api_name}: 每条推送即当前订单簿全量状态
  - 1s 降采样: 每秒对每标的落一份 5 档快照; 顶档 5 档未变化的秒不落 (状态可推导去重)
  - 分片格式与 REST 版逐字段兼容 (复用 MarketDataWriter), sync_market_data/面板无感
  - 心跳 ping 20s; 静默 >30s 断线重连 (指数退避); 10s 缓冲区落盘; TTL 每小时清扫
  - 零 REST 权重: 不与交易引擎争预算 (R01 长期方案落地)
  - 进程文件锁 (fcntl.flock): 物理杜绝同目录多实例重入

运行:
  python ws_collector.py [--duration 0] [--data-dir DIR] [--ttl-days 14]
"""
import argparse
import asyncio
import fcntl
import json
import logging
import math
import os
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_QUANT_DIR = _HERE.parent.parent
_PROJECT_DIR = _QUANT_DIR.parent
for _p in (_QUANT_DIR, _PROJECT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import websockets  # noqa: E402

from quant.scripts.market_collector import MarketDataWriter  # noqa: E402  分片格式单一事实源
from quant.config.market_calendar import is_regular_session  # noqa: E402

WS_URL = 'wss://api.hyperliquid.xyz/ws'
COINS = [
    # (api_name, 内部符号) — 与 REST 版 20 标的一致
    ('xyz:SMSN', 'SMSN'), ('xyz:SKHX', 'SKHX'), ('xyz:DRAM', 'DRAM'), ('xyz:SKHY', 'SKHY'),
    ('xyz:SNDK', 'SNDK'), ('xyz:NVDA', 'NVDA'), ('xyz:TSLA', 'TSLA'), ('xyz:MU', 'MU'),
    ('xyz:GOOGL', 'GOOGL'), ('xyz:INTC', 'INTC'), ('xyz:MRVL', 'MRVL'), ('xyz:AAPL', 'AAPL'),
    ('xyz:AMD', 'AMD'), ('xyz:META', 'META'), ('xyz:NBIS', 'NBIS'), ('xyz:HOOD', 'HOOD'),
    ('xyz:SOXL', 'SOXL'), ('xyz:SPCX', 'SPCX'), ('xyz:EWY', 'EWY'), ('xyz:MSTR', 'MSTR'),
]
KR_SEEDS = {'SMSN', 'SKHX', 'DRAM', 'SKHY', 'SAMSUNG', 'KORU'}
LEVELS = 5
PING_S = 20
STALL_S = 30

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s [%(levelname)s] %(message)s',
                    datefmt='%Y-%m-%d %H:%M:%S')
logger = logging.getLogger('ws_collector')


def _market_of(sym: str) -> str:
    return 'KR' if sym in KR_SEEDS else 'US'


def _book_signature(levels) -> str:
    return json.dumps(levels, separators=(',', ':'))


def acquire_process_lock(lock_file_path: Path):
    """文件锁: 保证同目录下只有一个 WS 采集器实例运行"""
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


class WsCollector:
    def __init__(self, data_dir: Path, ttl_days: int = 14):
        self.data_dir = Path(data_dir)
        self.writer = MarketDataWriter(self.data_dir)
        self.ttl_days = ttl_days
        self.coin_map = {api: (api, sym) for api, sym in COINS}
        self.books = {}          # api_name -> {'levels': raw, 'time': ms, 'sym': sym}
        self.last_written = {}   # api_name -> signature (去重: 书未变不写)
        self.stats = {'msgs': 0, 'written': 0, 'dedup': 0, 'reconnects': 0}
        self._last_ttl = 0.0
        self.last_msg_time = time.time()
        self.running = True

    def _ttl_sweep(self):
        if time.time() - self._last_ttl < 3600:
            return
        self._last_ttl = time.time()
        cutoff = time.time() - self.ttl_days * 86400
        removed = 0
        for f in self.data_dir.glob('*/*.jsonl.gz'):
            try:
                if f.stat().st_mtime < cutoff:
                    f.unlink()
                    removed += 1
            except OSError:
                continue
        if removed:
            logger.info(f'[TTL] 清理 {removed} 个超期分片')

    def _snapshot_record(self, api_name: str, sym: str, book, ts_ms: int) -> dict:
        levels = book.get('levels') or [[], []]
        try:
            bids = [(float(l['px']), float(l['sz'])) for l in (levels[0] or [])[:LEVELS]]
            asks = [(float(l['px']), float(l['sz'])) for l in (levels[1] or [])[:LEVELS]]
        except (KeyError, TypeError, ValueError):
            return {}
        if not bids or not asks:
            return {}
        mid = (bids[0][0] + asks[0][0]) / 2.0
        sp_bps = (asks[0][0] - bids[0][0]) / mid * 10000.0 if mid > 0 else 0.0
        if mid <= 0 or not math.isfinite(mid) or sp_bps < 0 or not math.isfinite(sp_bps):
            return {}
        market = _market_of(sym)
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
            'in_sess': is_regular_session(market, now_utc),
            'mid': round(mid, 4),
            'sp_bps': round(sp_bps, 2),
            'bids': [(round(p, 4), round(s, 2)) for p, s in bids],
            'asks': [(round(p, 4), round(s, 2)) for p, s in asks],
            'feed': 'ws',
        }

    def flush_tick(self):
        """每秒降采样: 书有变化的标的落一份快照。"""
        now_ms = int(time.time() * 1000)
        hour_str = datetime.now(timezone.utc).strftime('%Y%m%d_%H')
        for api_name, entry in list(self.books.items()):
            raw_levels = entry.get('levels') or [[], []]
            top_levels = [(raw_levels[0] or [])[:LEVELS], (raw_levels[1] or [])[:LEVELS]]
            sig = _book_signature(top_levels)  # 5 档签名足以判定变化
            if sig == self.last_written.get(api_name):
                self.stats['dedup'] += 1
                continue
            sym = entry['sym']
            record = self._snapshot_record(api_name, sym, entry, entry.get('time') or now_ms)
            if not record:
                continue
            self.writer.write_record(sym, record, hour_str)
            self.last_written[api_name] = sig
            self.stats['written'] += 1

        # 缓冲满 10 秒统一落盘压缩, 提高 gzip 压缩比
        if time.time() - self.writer.last_flush >= 10.0:
            self.writer.flush()
        self._ttl_sweep()

    async def _consume(self, ws):
        async for raw in ws:
            self.last_msg_time = time.time()
            self.stats['msgs'] += 1
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if msg.get('channel') != 'l2Book':
                continue
            data = msg.get('data') or {}
            coin = data.get('coin')
            entry = self.coin_map.get(coin)
            if entry is None:
                continue
            _, sym = entry
            self.books[coin] = {'levels': data.get('levels') or [], 'time': data.get('time', 0), 'sym': sym}

    async def _pinger(self, ws):
        while True:
            await asyncio.sleep(PING_S)
            try:
                await ws.send(json.dumps({'method': 'ping'}))
            except Exception:
                return

    async def _flusher(self):
        while True:
            await asyncio.sleep(1.0)
            try:
                self.flush_tick()
            except Exception as exc:
                logger.warning(f'flush_tick 异常 (非致命): {exc}')

    async def _watchdog(self):
        """静默看门狗: 超过 STALL_S 无消息则退出触发重连"""
        while True:
            await asyncio.sleep(5.0)
            if time.time() - self.last_msg_time > STALL_S:
                logger.warning(f'WS 静默超过 {STALL_S}s, 触发断线重连')
                return

    async def _duration_timer(self, remaining: float):
        await asyncio.sleep(remaining)

    async def session(self, max_duration: float = None):
        sub = [{'method': 'subscribe', 'subscription': {'type': 'l2Book', 'coin': api}} for api, _ in COINS]
        async with websockets.connect(WS_URL, ping_interval=None, open_timeout=15) as ws:
            for s in sub:
                await ws.send(json.dumps(s))
            self.last_msg_time = time.time()
            logger.info(f'已订阅 {len(sub)} 个 l2Book 通道 | 落盘 {self.data_dir}')
            tasks = [
                asyncio.create_task(self._consume(ws)),
                asyncio.create_task(self._pinger(ws)),
                asyncio.create_task(self._flusher()),
                asyncio.create_task(self._watchdog()),
            ]
            if max_duration is not None and max_duration > 0:
                tasks.append(asyncio.create_task(self._duration_timer(max_duration)))

            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            for task in done:
                task.result()

    async def run(self, duration_s: int = 0):
        started = time.time()
        backoff = 2.0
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
            self.writer.flush()
            if duration_s > 0 and (time.time() - started) >= duration_s:
                break
            if not self.running:
                break
            await asyncio.sleep(min(backoff, remaining if remaining else backoff))
            backoff = min(backoff * 2, 60.0)

        self.writer.flush()
        self.writer.close_all()
        logger.info(f"达到预定时长或收到终止信号, 停止采集 | 累计统计: {self.stats}")


async def _amain(duration_s, data_dir, ttl_days):
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    collector = WsCollector(Path(data_dir), ttl_days)

    def _sig_handler():
        logger.info("收到退出信号, 正在安全停止...")
        collector.running = False

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _sig_handler)
        except NotImplementedError:
            pass

    await collector.run(duration_s=duration_s)


def main():
    ap = argparse.ArgumentParser(description='空中花园 WS l2Book 实时采集器 (零 REST 权重)')
    ap.add_argument('--duration', type=int, default=0, help='运行秒数 (0=常驻)')
    ap.add_argument('--data-dir', type=str,
                    default='/opt/xnlh/data/hf_ws' if os.path.exists('/opt/xnlh')
                    else str(_HERE / 'data' / 'hf_ws'))
    ap.add_argument('--ttl-days', type=int, default=14)
    args = ap.parse_args()

    data_dir = Path(args.data_dir)
    lock_file = data_dir / 'ws_collector.lock'
    lock_fd = acquire_process_lock(lock_file)

    try:
        asyncio.run(_amain(args.duration, args.data_dir, args.ttl_days))
    finally:
        try:
            fcntl.flock(lock_fd.fileno(), fcntl.LOCK_UN)
            lock_fd.close()
        except Exception:
            pass


if __name__ == '__main__':
    main()
