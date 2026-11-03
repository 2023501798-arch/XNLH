"""
quant/research/sync_subhourly.py
================================
同步 Hyperliquid 官方公共接口可得的全部亚小时（5m 与 15m）K 线数据。
受交易所 candleSnapshot 5000 根硬顶约束：
- 5m: 覆盖约 17.3 天（从 ~2026-10-16 22:10 UTC 至今）
- 15m: 覆盖约 52 天（从 ~2026-09-12 至今，包含 09-12 至 09-29 盲测前窗口）
"""

import sys
import os
import json
import time
import sqlite3
import argparse
from datetime import datetime, timezone
import urllib.request
import urllib.error

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)

for p in [_PROJECT_DIR, _QUANT_DIR]:
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from quant.config.paths import DATA_DIR
    DEFAULT_DB_PATH = os.path.join(str(DATA_DIR), "hyperliquid_subhourly.db")
except Exception:
    DEFAULT_DB_PATH = os.path.join(_PROJECT_DIR, "data", "hyperliquid_subhourly.db")

HL_INFO_URL = "https://api.hyperliquid.xyz/info"
DEFAULT_META_PATH = os.path.join(_QUANT_DIR, "data", "hl_meta.json")


def load_target_symbols(meta_path: str):
    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)
    symbols = []
    for name, item in meta.get("symbols", {}).items():
        if item.get("is_delisted"):
            continue
        if item.get("category") == "hip2_stock" or item.get("dex") == "xyz":
            api_coin = item.get("api_name") or f"xyz:{name.replace('XYZ-', '')}"
            symbols.append((name, api_coin))
    return sorted(symbols)


def fetch_candle_snapshot(api_coin: str, interval: str, max_retries: int = 5):
    now_ms = int(time.time() * 1000)
    req_body = {
        "type": "candleSnapshot",
        "req": {
            "coin": api_coin,
            "interval": interval,
            "startTime": 0,
            "endTime": now_ms,
        }
    }
    data = json.dumps(req_body).encode("utf-8")
    req = urllib.request.Request(
        HL_INFO_URL,
        data=data,
        headers={"Content-Type": "application/json"}
    )
    for attempt in range(max_retries):
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                res = json.loads(resp.read().decode("utf-8"))
                if isinstance(res, list):
                    return res
                return []
        except urllib.error.HTTPError as e:
            if e.code == 429:
                # 遇到 429 指数退避，给交易所限流窗口留出冷却时间
                sleep_sec = 2.0 * (attempt + 1)
                time.sleep(sleep_sec)
                continue
            if attempt == max_retries - 1:
                print(f"  [ERROR] {api_coin} ({interval}) HTTP 错误 {e.code}: {e.reason}", flush=True)
                return []
            time.sleep(1.0)
        except Exception as e:
            if attempt == max_retries - 1:
                print(f"  [ERROR] {api_coin} ({interval}) 抓取失败: {e}", flush=True)
                return []
            time.sleep(1.0)
    return []


def init_db(db_path: str):
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ohlcv_5m (
                symbol TEXT NOT NULL,
                ts TEXT NOT NULL,
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume REAL NOT NULL,
                PRIMARY KEY (symbol, ts)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ohlcv_15m (
                symbol TEXT NOT NULL,
                ts TEXT NOT NULL,
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume REAL NOT NULL,
                PRIMARY KEY (symbol, ts)
            )
        """)
        conn.commit()


def check_existing_count(db_path: str, table_name: str, symbol: str) -> int:
    try:
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as conn:
            row = conn.execute(f"SELECT count(*) FROM {table_name} WHERE symbol=?", (symbol,)).fetchone()
            return row[0] if row else 0
    except Exception:
        return 0


def save_candles(db_path: str, table_name: str, symbol: str, candles: list):
    if not candles:
        return 0
    records = []
    for c in candles:
        dt = datetime.fromtimestamp(c["t"] / 1000.0, tz=timezone.utc)
        ts_str = dt.strftime("%Y-%m-%d %H:%M:%S")
        records.append((
            symbol,
            ts_str,
            float(c.get("o", 0.0)),
            float(c.get("h", 0.0)),
            float(c.get("l", 0.0)),
            float(c.get("c", 0.0)),
            float(c.get("v", 0.0)),
        ))
    with sqlite3.connect(db_path) as conn:
        conn.executemany(f"""
            INSERT OR REPLACE INTO {table_name} (symbol, ts, open, high, low, close, volume)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, records)
        conn.commit()
    return len(records)


def main():
    parser = argparse.ArgumentParser(description="Hyperliquid 亚小时 K 线同步工具")
    parser.add_argument("--db-path", default=DEFAULT_DB_PATH, help="SQLite 目标存储路径")
    parser.add_argument("--meta-path", default=DEFAULT_META_PATH, help="元数据文件路径")
    parser.add_argument("--intervals", default="5m,15m", help="需同步的周期 (逗号分隔)")
    parser.add_argument("--pace-sec", type=float, default=0.2, help="单次请求间隔节拍（秒，防 429）")
    args = parser.parse_args()

    intervals = [i.strip() for i in args.intervals.split(",") if i.strip()]
    symbols = load_target_symbols(args.meta_path)
    init_db(args.db_path)

    print("=" * 80, flush=True)
    print(f"  [XNLH] 亚小时行情同步启动", flush=True)
    print(f"  目标数据库: {args.db_path}", flush=True)
    print(f"  同步标的数: {len(symbols)} (HIP-2/xyz)", flush=True)
    print(f"  同步周期: {intervals}", flush=True)
    print(f"  请求节拍: {args.pace_sec}s / 请求", flush=True)
    print("=" * 80, flush=True)

    start_t = time.time()
    total_saved = {i: 0 for i in intervals}

    for idx, (sym, coin) in enumerate(symbols, 1):
        stat_parts = []
        for interval in intervals:
            table_name = f"ohlcv_{interval}"
            existing = check_existing_count(args.db_path, table_name, sym)
            if existing >= 4900:
                stat_parts.append(f"{interval}: 已有{existing}根(跳过)")
                total_saved[interval] += existing
                continue

            time.sleep(args.pace_sec)
            candles = fetch_candle_snapshot(coin, interval)
            saved = save_candles(args.db_path, table_name, sym, candles)
            total_saved[interval] += saved
            t0 = datetime.fromtimestamp(candles[0]["t"] / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M") if candles else "N/A"
            t1 = datetime.fromtimestamp(candles[-1]["t"] / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M") if candles else "N/A"
            stat_parts.append(f"{interval}: +{saved}根 ({t0} ~ {t1})")

        print(f"[{idx:3d}/{len(symbols):3d}] {sym:<12} | " + " | ".join(stat_parts), flush=True)

    cost = time.time() - start_t
    print("=" * 80, flush=True)
    print(f"  同步完成! 耗时: {cost:.2f}s", flush=True)
    for interval, cnt in total_saved.items():
        print(f"  {interval} 累计入库: {cnt:,} 根 K 线", flush=True)
    print("=" * 80, flush=True)


if __name__ == "__main__":
    main()
