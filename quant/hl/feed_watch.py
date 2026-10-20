"""
Hyperliquid 真实行情数据流保鲜守护器 (Feed Watch & Sync)
==========================================================
负责直接从 Hyperliquid L1 官方节点 (POST /info) 增量拉取 1H 完结 K 线，
落地写入本地 SQLite (alpha_os.db / hyperliquid_1h.db)，为实盘信号中枢
提供零前视、零缺失的实时行情喂送。

核心安全规范:
  1. 纯只读网络请求: 仅访问 POST /info (candleSnapshot)，绝无出站写权限；
  2. 精度与符号对齐: 自动经由 SymbolResolver 将内部符号转为 API 原生名 (如 AAPL -> xyz:AAPL)；
  3. 幂等增量写入: 采用 INSERT OR REPLACE INTO ohlcv_1h 严格防重；
  4. 全程 UTC: 时间戳统一格式化为 'YYYY-MM-DD HH:MM:SS'。
"""

import os
import sys
import time
import socket
import sqlite3
from contextlib import closing
from pathlib import Path
import logging
import argparse
import ipaddress
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from urllib.parse import urlparse

import requests

from quant.hl.symbols import get_symbol_resolver

logger = logging.getLogger(__name__)

_DEFAULT_API_URL = "https://api.hyperliquid.xyz/info"
_DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "alpha_os.db")

# SSRF 硬白名单 (Mimosa 审计要求): api_url 仅允许 HL 官方 info 端点主机,
# 构造期校验, 阻断任何指向内网/环回/云元数据的重定向或误配置
_ALLOWED_API_HOSTS = ("api.hyperliquid.xyz", "api.hyperliquid-testnet.xyz")

# T-66 (2026-09-15): DNS 解析缓存 —— 原实现**每个标的、每次重试**都同步调用
# gethostbyname; 全宇宙标的 × 最多 3 次尝试 = 数百次 DNS 往返 (TUN 透明代理
# 环境下每次 10~100ms, 合计可白等数十秒)。api_url 在进程生命周期内固定不变,
# 解析结果可安全缓存 —— DNS rebinding 防护语义不变, 仍由 _is_forbidden_ip
# 对**解析出的 IP** 做私网/环回判定 (缓存的是解析结果, 不是校验结论)。
_DNS_CACHE: Dict[str, str] = {}


def _resolve_host_cached(hostname: str) -> str:
    """解析主机名为 IP, 同进程内同域名只解析一次。"""
    ip = _DNS_CACHE.get(hostname)
    if ip is None:
        ip = socket.gethostbyname(hostname)
        _DNS_CACHE[hostname] = ip
    return ip


def _resolve_db_path(value, default_path: str) -> str:
    """仅未传参数时采用环境目录；显式坏路径不能触发默认回退。"""
    if value is None:
        directory = os.environ.get('XNLH_DATA_DIR')
        value = os.path.join(directory, os.path.basename(default_path)) if directory else default_path
    path = os.fspath(value)
    if not isinstance(path, str) or not path.strip() or '\0' in path:
        raise ValueError('Database path must be a nonempty filesystem path')
    path = os.path.abspath(path)
    if os.path.isdir(path):
        raise ValueError(f'Database path is a directory: {path}')
    return path



class FeedWatcher:
    """Hyperliquid 实时 K 线同步与保鲜检查器"""

    def __init__(self, api_url: str = _DEFAULT_API_URL, db_path: Optional[str] = None):
        from urllib.parse import urlparse
        _host = (urlparse(api_url).hostname or "").lower()
        if _host not in _ALLOWED_API_HOSTS:
            raise ValueError(
                f"[Feed Watch] api_url 主机不在 HL 官方白名单内: {_host} (允许: {_ALLOWED_API_HOSTS})")
        self.api_url = api_url
        self.db_path = _resolve_db_path(db_path, _DEFAULT_DB_PATH)
        self.resolver = get_symbol_resolver()

    def fetch_candles(self, symbol: str, hours: int = 72) -> List[Dict[str, Any]]:
        """
        从 Hyperliquid L1 实时抓取指定标的的 1H 历史 K 线。
        
        :param symbol: 内部符号 (如 AAPL, TSLA, BTC)
        :param hours: 回溯小时数 (默认 72 小时)
        :return: 包含 ts, symbol, open, high, low, close, volume 的标准列表
        """
        api_name = self.resolver.to_api_name(symbol)
        clean_symbol = self.resolver.from_hl_symbol(symbol)

        now_ms = int(time.time() * 1000)
        start_ms = now_ms - (hours * 3600 * 1000)

        payload = {
            "type": "candleSnapshot",
            "req": {
                "coin": api_name,
                "interval": "1h",
                "startTime": start_ms,
                "endTime": now_ms,
            },
        }

        raw_data = None
        for attempt in range(3):
            try:
                # SSRF 防护 (Mimosa 审计): 每次请求前校验 scheme/域名白名单, 并解析 IP
                # 拒绝私网/环回/保留/链路本地地址 (DNS rebinding 防护)。
                # TUN 透明代理环境的 Fake-IP 段 (198.18.0.0/15) 依 commit 55237fa 裁决放行 —
                # 与 client.validate_url 同一裁决, 复用其判定函数 (单一事实源)。
                _u = urlparse(self.api_url)
                if _u.scheme != 'https' or (_u.hostname or '') not in _ALLOWED_API_HOSTS:
                    raise ValueError(f'[Feed Watch] api_url 未通过白名单校验: {self.api_url}')
                from quant.hl.client import _is_forbidden_ip
                # T-66: 走 DNS 缓存 (原为每标的每重试一次同步解析); timeout 12s→8s ——
                # 1H K 线响应正常 <1s, 8s 已是 8 倍裕量, 而超时值直接决定坏标的的
                # 最坏拖尾 (并发化后不再阻塞全局, 但仍直接影响单批完成时间)。
                _ip = ipaddress.ip_address(_resolve_host_cached(_u.hostname))
                if _is_forbidden_ip(_ip):
                    raise ValueError(f'[Feed Watch] 解析到非公网地址, 拒绝请求: {_ip}')
                resp = requests.post(self.api_url, json=payload, timeout=8.0)
                if resp.status_code == 200:
                    raw_data = resp.json()
                    break
                if resp.status_code in (400, 404, 500):
                    logger.warning(f"[Feed Watch] HTTP {resp.status_code} for {symbol} (symbol unavailable, skip)")
                    break
                if resp.status_code == 429:
                    # T-OPS-40: 遇到 429 限流时大幅退避 5s/10s，等待 CloudFront 限流窗口解除，防止频繁打扰
                    logger.warning(f"[Feed Watch] HTTP 429 Rate Limited for {symbol} (attempt {attempt+1}/3, backing off {5.0 * (attempt + 1)}s)")
                    if attempt < 2:
                        time.sleep(5.0 * (attempt + 1))
                    continue
                logger.warning(f"[Feed Watch] HTTP {resp.status_code} for {symbol} (attempt {attempt+1}/3)")
                # T-31b: 非 200 (5xx 等) 指数退避
                if attempt < 2:
                    time.sleep(1.0 * (attempt + 1))
            except Exception as e:
                if attempt == 2:
                    raise
                time.sleep(1.0 * (attempt + 1))

        if raw_data is None:
            raise requests.HTTPError(f'[Feed Watch] HTTP requests exhausted for {symbol}')
        if not isinstance(raw_data, list):
            raise ValueError(f'[Feed Watch] Invalid candle response for {symbol}: expected list')

        import math
        candles = []
        for c in raw_data:
            try:
                open_time_ms = int(c['t'])
                values = [float(c[key]) for key in ('o', 'h', 'l', 'c', 'v')]
                op, high, low, close, volume = values
                if (open_time_ms < 0 or open_time_ms > now_ms or not all(math.isfinite(v) for v in values)
                        or min(op, high, low, close) <= 0 or volume < 0
                        or low > min(op, close) or high < max(op, close) or high < low):
                    raise ValueError('invalid OHLCV values')
                dt = datetime.fromtimestamp(open_time_ms / 1000, tz=timezone.utc)
                candles.append({
                    'ts': dt.strftime('%Y-%m-%d %H:%M:%S'), 'symbol': clean_symbol,
                    'open': op, 'high': high, 'low': low, 'close': close, 'volume': volume})
            except (KeyError, TypeError, ValueError, OverflowError, OSError) as exc:
                logger.warning('[Feed Watch] Rejected malformed candle for %s: %s', symbol, exc)

        candles.sort(key=lambda x: x["ts"])
        return candles

    def sync_candles_to_db(self, symbols: List[str], hours: int = 72, target_db: Optional[str] = None) -> int:
        """
        将指定标的的最新 K 线增量同步落库。
        
        :param symbols: 标的列表
        :param hours: 同步回溯时长
        :param target_db: 可选指定目标数据库路径
        :return: 成功写入的总行数
        """
        db_file = _resolve_db_path(self.db_path if target_db is None else target_db, _DEFAULT_DB_PATH)
        os.makedirs(os.path.dirname(os.path.abspath(db_file)), exist_ok=True)

        total_inserted = 0
        with sqlite3.connect(db_file) as conn:
            # 确保 ohlcv_1h 表存在
            conn.execute("""
                CREATE TABLE IF NOT EXISTS ohlcv_1h (
                    ts TEXT,
                    symbol TEXT,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    volume REAL,
                    PRIMARY KEY (ts, symbol)
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_ohlcv_1h_sym_ts ON ohlcv_1h (symbol, ts)")

            for sym in symbols:
                try:
                    candles = self.fetch_candles(sym, hours=hours)
                    if not candles:
                        continue

                    # 批量 upsert
                    rows = [(c["ts"], c["symbol"], c["open"], c["high"], c["low"], c["close"], c["volume"]) for c in candles]
                    conn.executemany("""
                        INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, rows)

                    total_inserted += len(rows)
                    logger.info(f"[Feed Watch] Synced {len(rows)} bars for {sym} (Latest: {candles[-1]['ts']})")
                except Exception as e:
                    logger.error(f"[Feed Watch] Failed to sync candles for {sym}: {e}")

            conn.commit()

        return total_inserted

    def check_candles_freshness(
        self, symbols: List[str], max_lag_hours: float = 2.0, target_db: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        核验数据库内标的 K 线的保鲜度。
        
        :param symbols: 待检查标的列表
        :param max_lag_hours: 允许的最大滞后小时数 (默认 2 小时)
        :param target_db: 数据库路径
        :return: 保鲜状态字典
        """
        db_file = _resolve_db_path(self.db_path if target_db is None else target_db, _DEFAULT_DB_PATH)
        if not os.path.exists(db_file):
            return {"is_fresh": False, "error": f"Database file not found: {db_file}", "details": {}}

        now_utc = datetime.now(timezone.utc)
        all_fresh = True
        details = {}

        try:
            with closing(sqlite3.connect(Path(db_file).as_uri() + '?mode=ro', uri=True)) as conn:
                for sym in symbols:
                    clean_sym = self.resolver.from_hl_symbol(sym)
                    # 支持查询 AAPL / XYZ-AAPL / AAPLUSDT
                    row = conn.execute("""
                        SELECT MAX(ts) FROM ohlcv_1h WHERE symbol = ? OR symbol = ? OR symbol = ?
                    """, (clean_sym, f"XYZ-{clean_sym}", f"{clean_sym}USDT")).fetchone()

                    last_ts_str = row[0] if row else None
                    if not last_ts_str:
                        all_fresh = False
                        details[clean_sym] = {"last_ts": None, "lag_hours": 9999.0, "status": "NO_DATA"}
                        continue

                    try:
                        last_dt = datetime.strptime(last_ts_str, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                        lag_hours = (now_utc - last_dt).total_seconds() / 3600.0
                        is_sym_fresh = lag_hours <= max_lag_hours
                        if not is_sym_fresh:
                            all_fresh = False

                        details[clean_sym] = {
                            "last_ts": last_ts_str,
                            "lag_hours": round(lag_hours, 2),
                            "status": "FRESH" if is_sym_fresh else f"STALE (lag={lag_hours:.1f}h > {max_lag_hours}h)",
                        }
                    except Exception as parse_err:
                        all_fresh = False
                        details[clean_sym] = {"last_ts": last_ts_str, "lag_hours": 9999.0, "status": f"PARSE_ERR: {parse_err}"}
        except sqlite3.Error as exc:
            return {"is_fresh": False, "error": f"Database unavailable: {db_file}: {exc}", "details": details}

        return {
            "is_fresh": all_fresh,
            "checked_at": now_utc.strftime("%Y-%m-%d %H:%M:%S"),
            "details": details,
        }


def main():
    parser = argparse.ArgumentParser(description="Hyperliquid 行情保鲜与同步守护工具")
    parser.add_argument("--symbols", type=str, default="AAPL,TSLA,BTC,ETH,SOXL", help="标的列表 (逗号分隔)")
    parser.add_argument("--sync", action="store_true", help="执行同步并入库")
    parser.add_argument("--check", action="store_true", help="仅检查保鲜度")
    parser.add_argument("--hours", type=int, default=72, help="回溯小时数 (默认 72)")
    parser.add_argument("--db", type=str, default=None, help="目标数据库路径 (默认 XNLH_DATA_DIR/alpha_os.db，未配置时使用历史布局)")
    args = parser.parse_args()

    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    watcher = FeedWatcher(db_path=args.db)
    args.db = watcher.db_path  # 后续检查、写入与打印必须使用同一已解析目标。

    if args.sync:
        print(f"[Feed Watch] 同步标的 {symbols} 到 {args.db} (最近 {args.hours} 小时)...")
        inserted = watcher.sync_candles_to_db(symbols, hours=args.hours)
        print(f"[Feed Watch] 同步完成: 成功写入/更新 {inserted} 根 Bar.")

    if args.check or not args.sync:
        res = watcher.check_candles_freshness(symbols, target_db=args.db)
        print("\n=== 行情保鲜状态报告 ===")
        print(f"数据库: {watcher.db_path}")
        if res.get("error"):
            print(f"错误: {res['error']}")
        print(f"检查时间 (UTC): {res.get('checked_at')}")
        print(f"整体保鲜合格: {'[PASS]' if res.get('is_fresh') else '[FAIL]'}")
        for sym, d in res.get("details", {}).items():
            print(f"  - {sym:<10}: 最新Bar = {d.get('last_ts') or 'None'} | 滞后 = {d.get('lag_hours')}h | 状态 = {d.get('status')}")


if __name__ == "__main__":
    main()
