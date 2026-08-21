"""
双模态 1H 开盘系统 — Real 引擎入口 (SNDK 75% / SPCX 25%)
============================================================
部署: 腾讯云服务器 /opt/xnlh/quant/ (systemd: xnlh-real)
数据: 每周期直连 fapi.binance.com 拉最近 40 根 1H K线 (含未闭合 bar)
      upsert 到 alpha_os.db, 引擎从中读取; 拉取失败退回现有数据继续运行
说明: 服务器可直连币安, 无需 SSH 中继; 本机 (451 封锁) 仅作代码开发
"""
import sys
import os

# ---------------------------------------------------------
# 进程锁：确保 Real 引擎单例运行，防止重复启动导致双倍仓位
# ---------------------------------------------------------
lock_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'real_engine.lock')
try:
    lock_fd = open(lock_file_path, 'w')
    if os.name == 'posix':
        import fcntl
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    else:
        import msvcrt
        msvcrt.locking(lock_fd.fileno(), msvcrt.LK_NBLCK, 1)
except Exception as e:
    print(f"CRITICAL: 另一个 Real 引擎进程正在运行中！获取进程锁失败: {e}")
    sys.exit(1)

cur_dir = os.path.dirname(os.path.abspath(__file__))
# cur_dir 必须排在 /opt/xnlh 之前 — 否则 import trading 会命中
# 顶层旧包 /opt/xnlh/trading 而不是本目录的 quant/trading
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, cur_dir)

from dotenv import load_dotenv
load_dotenv(os.path.join(cur_dir, '.env'))
load_dotenv('/opt/xnlh/.env')

if 'XNLH_DATA_DIR' not in os.environ:
    os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

SYMBOLS = ['SNDK', 'SPCX']
FAPI_KLINES = 'https://fapi.binance.com/fapi/v1/klines'


def fetch_realtime_klines(limit=40):
    """直连 fapi 拉 SNDK/SPCX 1H K线 (含 forming bar), upsert 到 alpha_os.db。
    ts 统一 T 格式 ('%Y-%m-%dT%H:%M:%S') 与库内现有行一致, 保证字符串排序正确。
    失败不抛异常 — 引擎退回 alpha_os.db 现有数据继续运行。"""
    import json
    import sqlite3
    import requests
    from datetime import datetime, timezone

    db_path = os.path.join(os.environ['XNLH_DATA_DIR'], 'alpha_os.db')
    ok = 0
    for sym in SYMBOLS:
        url = f'{FAPI_KLINES}?symbol={sym}USDT&interval=1h&limit={limit}'
        try:
            resp = requests.get(url, timeout=15)
            rows = resp.json()
            if not isinstance(rows, list) or not rows:
                raise ValueError(f'bad response: {str(rows)[:80]}')

            recs = []
            for k in rows:
                ts = datetime.fromtimestamp(k[0] / 1000, tz=timezone.utc)
                # P1 修复 (2026-08-22): 统一空格分隔格式 — 旧 T 格式与库内空格行混存,
                # 字符串排序 'T' > ' ' 会导致 ORDER BY ts 取错最新 bar (METHODOLOGY 规范 = 空格)
                recs.append((ts.strftime('%Y-%m-%d %H:%M:%S'), sym,
                             float(k[1]), float(k[2]), float(k[3]),
                             float(k[4]), float(k[5])))

            conn = sqlite3.connect(db_path, timeout=30)
            conn.execute('''CREATE TABLE IF NOT EXISTS ohlcv_1h (
                ts TEXT, symbol TEXT, open REAL, high REAL, low REAL,
                close REAL, volume REAL, PRIMARY KEY (ts, symbol))''')
            conn.executemany(
                'INSERT OR REPLACE INTO ohlcv_1h (ts, symbol, open, high, low, close, volume) '
                'VALUES (?,?,?,?,?,?,?)', recs)
            conn.commit()
            conn.close()
            ok += 1
        except Exception as e:
            print(f'[realtime] {sym} FAILED ({type(e).__name__}: {str(e)[:70]}) — fallback existing data')

    if ok:
        print(f'[realtime] {ok}/{len(SYMBOLS)} symbols updated (limit={limit})')
    return ok


def cycle_hook():
    fetch_realtime_klines(limit=40)


if __name__ == '__main__':
    from trading.engine import TradingEngine

    api_key = os.getenv('BINANCE_API_KEY')
    api_secret = os.getenv('BINANCE_API_SECRET')

    if not api_key or not api_secret:
        print("CRITICAL: BINANCE_API_KEY or BINANCE_API_SECRET not found in environment!")
        sys.exit(1)

    # 启动即回填 200 根 (~8天), 之后每周期增量刷新 40 根
    fetch_realtime_klines(limit=200)

    print("Starting REAL Trading Engine (Binance Futures, dual_mode_1h)...")
    engine = TradingEngine(mode='real', api_key=api_key, api_secret=api_secret)
    engine.pre_cycle_hook = cycle_hook
    engine.run(interval=10)  # 10秒轮询 — bar 闭合后尽快评估信号
