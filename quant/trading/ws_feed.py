#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BinanceKlineFeed — fapi WebSocket 1H K线流式喂料 (2026-08-25 性能批)
====================================================================
目的: 消灭主循环「10秒盲睡 + REST串行拉取」造成的 bar 闭合判定延迟
      (实测 5~10s; 开盘头几秒价格急变期, 每秒都是滑点钱)。

设计:
  - 后台 daemon 线程订阅 fapi 组合流 <symbol>@kline_1h (全部活跃池标的)
  - 收到 kline 事件:
      * 常态: 仅更新内存最新价 (self.prices, 供面板/监控复用)
      * bar 闭合 (k.x == true): 立即 upsert 到 alpha_os.db.ohlcv_1h,
        并 set 对应 threading.Event -> 主循环 wait_any_closed() 秒级唤醒
  - 断线自动重连 (指数退避, 上限60s); 重连成功即回调 on_reconnect
    (runner 用它做一次 REST 补拉, 填补断线窗口缺口)
  - fail-safe: 本模块任何异常不外抛; WS 不可用时主循环退回原 timeout 轮询,
    行为等价于改造前 (interval 兜底节奏), 引擎永不因喂料层而停摆。

线程模型: daemon 线程 + threading.Event, 不持锁、不共享 SQLite 连接
          (upsert 每次自开短连接, 与引擎/market_store 互不干扰)。
"""
import json
import os
import sqlite3
import threading
import time
from datetime import datetime, timezone

FAPI_WS = 'wss://fstream.binance.com/stream'


class BinanceKlineFeed:
    """fapi 1H K线流式喂料。start() 后台运行, 主循环用 wait_any_closed() 替代 sleep。"""

    def __init__(self, symbols, db_path, interval='1h', on_reconnect=None):
        self.symbols = [s.lower() for s in symbols]
        self.db_path = db_path
        self.interval = interval
        self.on_reconnect = on_reconnect or (lambda: None)
        self.prices = {}                       # sym_upper -> last price (内存实时价)
        self._closed_events = {s.upper(): threading.Event()
                               for s in self.symbols}
        self._thread = None
        self._stop = threading.Event()

    # ---------- 主循环接口 ----------
    def start(self):
        self._thread = threading.Thread(target=self._run_loop, daemon=True,
                                        name='ws-kline-feed')
        self._thread.start()

    def stop(self):
        self._stop.set()

    def wait_any_closed(self, timeout=None):
        """阻塞直到任一标的有新闭合bar (或超时)。返回 True=有新bar待处理。
        多标的同刻闭合时事件会被 run_cycle 消费后统一 clear。"""
        evs = list(self._closed_events.values())
        if not evs:
            time.sleep(timeout or 10)
            return False
        cleared = any(e.wait(timeout) for e in evs)
        if cleared:
            for e in evs:
                e.clear()
        return cleared

    def drain_closed_symbols(self):
        """返回本轮已闭合待处理的标的列表 (并清标志)。供精确日志用。"""
        hit = [s for s, e in self._closed_events.items() if e.is_set()]
        for s in hit:
            self._closed_events[s].clear()
        return hit

    # ---------- 内部 ----------
    def _streams_url(self):
        streams = '/'.join(f'{s}@kline_{self.interval}' for s in self.symbols)
        return f'{FAPI_WS}?streams={streams}'

    def _upsert_closed_bar(self, sym_upper, k):
        """闭合bar写入 alpha_os.db.ohlcv_1h (格式与 market_store/REST 口径一致)。"""
        ts = datetime.fromtimestamp(k['t'] / 1000, tz=timezone.utc)
        rec = (ts.strftime('%Y-%m-%d %H:%M:%S'), sym_upper,
               float(k['o']), float(k['h']), float(k['l']),
               float(k['c']), float(k['v']))
        try:
            conn = sqlite3.connect(self.db_path, timeout=10)
            try:
                conn.execute(
                    "INSERT INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) "
                    "VALUES (?,?,?,?,?,?,?) "
                    "ON CONFLICT(ts, symbol) DO UPDATE SET open=excluded.open, "
                    "high=excluded.high, low=excluded.low, close=excluded.close, "
                    "volume=excluded.volume", rec)
                conn.commit()
            finally:
                conn.close()
        except Exception as e:
            print(f'[ws-feed] {sym_upper} upsert failed ({e}) — '
                  f'pre_cycle_hook REST 将兜底补写')

    def _handle_message(self, raw):
        msg = json.loads(raw)
        data = msg.get('data') or msg          # 组合流包 data, 单流裸露
        if data.get('e') != 'kline':
            return
        k = data.get('k') or {}
        sym = (data.get('s') or '').upper()
        if not sym:
            return
        try:
            self.prices[sym] = float(k.get('c', 0) or 0)
        except (TypeError, ValueError):
            pass
        if k.get('x'):                          # bar 闭合
            self._upsert_closed_bar(sym, k)
            ev = self._closed_events.get(sym)
            if ev:
                ev.set()

    def _run_loop(self):
        # P-fix (2026-08-25): websockets 16.x 顶层 connect 已是纯 asyncio 实现,
        # 线程模型必须用官方同步客户端 websockets.sync.client (recv 支持 timeout)。
        from websockets.sync.client import connect as ws_connect
        import ssl
        backoff = 1
        while not self._stop.is_set():
            try:
                with ws_connect(self._streams_url(),
                                ping_interval=20, ping_timeout=20,
                                ssl=ssl.create_default_context()) as ws:
                    print(f'[ws-feed] connected: {len(self.symbols)} streams '
                          f'({self.interval})', flush=True)
                    backoff = 1
                    self.on_reconnect()
                    while not self._stop.is_set():
                        try:
                            raw = ws.recv(timeout=30)
                        except TimeoutError:
                            continue           # 无消息心跳期, 继续等
                        if raw is None:
                            break
                        self._handle_message(raw)
            except Exception as e:
                if self._stop.is_set():
                    break
                print(f'[ws-feed] disconnected ({type(e).__name__}: '
                      f'{str(e)[:80]}) retry in {backoff}s')
                time.sleep(backoff)
                backoff = min(backoff * 2, 60)


if __name__ == '__main__':
    import sys
    # 冒烟: python3 ws_feed.py SYM1 SYM2 [db_path]
    syms = sys.argv[1:-1] if len(sys.argv) > 2 else ['BTCUSDT']
    db = sys.argv[-1] if len(sys.argv) > 2 else '/tmp/ws_feed_smoke.db'
    feed = BinanceKlineFeed(syms, db)
    feed.start()
    print(f'smoke feed running for {syms} -> {db} (Ctrl+C stop)')
    while True:
        time.sleep(5)
        print('prices:', feed.prices)
