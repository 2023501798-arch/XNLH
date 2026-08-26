#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BarWatch — in-flight K线流水线哨兵 (2026-08-25 性能批)
======================================================
理念 (用户裁定): 不看表、不算边界 — 「一直拉着数据」, 新 bar 出现在
返回 payload 的那一刻系统瞬间响应。延迟下限 = 单次网络往返 (~100ms)。

机制:
  - daemon 线程持 requests.Session (keep-alive 连接复用) 对哨兵标的
    持续发起 limit=2 轻量查询: 返回 [上一闭合bar, 当前forming bar]
  - 哨兵响应中出现「新的已闭合 bar」(open_time 变化) -> 瞬间:
      1) set threading.Event 唤醒引擎主循环 (engine.bar_gate)
      2) 记录 closed_ts 供日志/审计
  - 首轮仅建立基线不触发 (防止存量持仓误报)
  - 异常短退避 (0.4s); 主循环 gate 带 timeout 兜底 -> 行为退化等价旧轮询

限流核算: limit=2 klines weight≈2, 常态 3~5 req/s ≈ 400~600 weight/min,
          远低于 fapi 2400/min 上限; 触发日全池并行拉取为偶发脉冲。
"""
import os
import threading
import time

import requests

FAPI_KLINES = 'https://fapi.binance.com/fapi/v1/klines'


class BarWatch:
    """哨兵流水线: 持续在途请求哨兵标的, 新闭合bar出现即唤醒主循环。"""

    def __init__(self, sentinel_symbol, db_path=None,
                 on_new_bar=None, poll_floor=0.05):
        """
        Args:
            sentinel_symbol: 哨兵标的 (如 'SAMSUNG'); 其 1H bar 边界与全池一致
            db_path: alpha_os.db 路径 (预留; 当前唤醒即可, 入库由 pre_cycle 完成)
            on_new_bar: 新bar回调 (可选; 默认仅置位事件)
            poll_floor: 相邻请求最小间隔秒 (限流保险, 默认50ms)
        """
        self.sentinel = sentinel_symbol.upper()
        self.db_path = db_path
        self.on_new_bar = on_new_bar
        self.poll_floor = poll_floor
        self.prices = {}                       # 哨兵实时价 (forming close)
        self.closed_ts = None                  # 最新已见闭合bar open_ms
        self._new_bar = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._session = None
        self.stats = {'polls': 0, 'errors': 0, 'bars_seen': 0}

    # ---------- 主循环接口 ----------
    def start(self):
        if self._session is None:      # 允许测试/调用方预注入 session
            self._session = requests.Session()
        self._thread = threading.Thread(target=self._run_loop,
                                        name='bar-watch', daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def wait_gate(self, timeout=None):
        """engine.bar_gate 接口: 等新bar事件或超时。返回是否因新bar唤醒。"""
        fired = self._new_bar.wait(timeout)
        if fired:
            self._new_bar.clear()
        return fired

    # ---------- 内部 ----------
    def _fetch_sentinel(self):
        """limit=2: [上一根(已闭合), 当前(forming)]。返回 fapi 原始行列表。"""
        url = f'{FAPI_KLINES}?symbol={self.sentinel}USDT&interval=1h&limit=2'
        resp = self._session.get(url, timeout=(5, 10))
        resp.raise_for_status()
        rows = resp.json()
        if not isinstance(rows, list) or len(rows) < 2:
            raise ValueError(f'bad klines payload: {str(rows)[:60]}')
        return rows

    def _run_loop(self):
        backoff = 0.4
        while not self._stop.is_set():
            try:
                rows = self._fetch_sentinel()
                self.stats['polls'] += 1
                # forming bar 的收盘价 = 哨兵实时价 (顺带喂 prices)
                try:
                    self.prices[self.sentinel] = float(rows[-1][4])
                except (TypeError, ValueError, IndexError):
                    pass
                # 最新已闭合 bar = 倒数第二根
                closed_open_ms = int(rows[-2][0])
                if self.closed_ts is None:
                    self.closed_ts = closed_open_ms     # 首轮: 仅建基线
                    print(f'[bar-watch] baseline closed_bar='
                          f'{closed_open_ms}')
                elif closed_open_ms > self.closed_ts:
                    # 新闭合 bar 出现于返回 payload — 瞬间响应
                    prev = self.closed_ts
                    self.closed_ts = closed_open_ms
                    self.stats['bars_seen'] += 1
                    self._new_bar.set()
                    print(f'[bar-watch] NEW CLOSED BAR {self.sentinel} '
                          f'{prev} -> {closed_open_ms} '
                          f'(latency {time.time()*1000 - (closed_open_ms + 3600000):.0f}ms '
                          f'after boundary)', flush=True)
                    if self.on_new_bar:
                        try:
                            self.on_new_bar(closed_open_ms)
                        except Exception as cb_err:
                            print(f'[bar-watch] callback error: {cb_err}')
                backoff = 0.4
            except Exception as e:
                self.stats['errors'] += 1
                if self.stats['errors'] % 20 == 1:
                    print(f'[bar-watch] poll error ({type(e).__name__}: '
                          f'{str(e)[:70]}) backoff {backoff:.1f}s')
                time.sleep(backoff)
                backoff = min(backoff * 2, 5.0)
                continue
            # 限流保险地板间隔 (无 sleep 则纯RTT节奏, 也符合设计;
            # floor 只是给交易所喘息的礼貌值, 可调至0)
            time.sleep(self.poll_floor)


if __name__ == '__main__':
    import sys
    sym = sys.argv[1] if len(sys.argv) > 1 else 'SAMSUNG'
    watch = BarWatch(sym)
    watch.start()
    print(f'bar-watch smoke on {sym}, Ctrl+C stop')
    t0 = time.time()
    while time.time() - t0 < 120:
        time.sleep(10)
        print('  prices:', watch.prices, '| stats:', watch.stats)
