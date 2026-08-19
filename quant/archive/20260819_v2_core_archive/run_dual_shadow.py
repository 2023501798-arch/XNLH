"""
双模态 1H 开盘系统 — Shadow 引擎入口 (SNDK 75% / SPCX 25%)
============================================================
用法:
    首次初始化 (归档 oiv 旧账本 + 全量同步):  python run_dual_shadow.py --init
    日常启动 (实时数据 + 引擎循环):           python run_dual_shadow.py
    手动拉最新币安数据 (T+1):                 python run_dual_shadow.py --update

数据流:
    历史回填: 币安 Vision (T+1) -> semiconductor_data.db
    实时增量: fapi.binance.com (腾讯云服务器 SSH 中继, 本机 451 封锁)
              -> semiconductor_data.db + alpha_os.db -> 引擎
    每周期 (5min) 拉最近 40 根 1H K线 upsert, 含未闭合 bar
    (forming bar close = 最新价, open = 本小时开盘 = 回测入场口径)
"""
import sys
import os
import time
import sqlite3
from datetime import datetime, timezone

# ── 操作红线物理硬门 (HANDOVER 红线 #1) ─────────────────────────────
# 本脚本的 sync_ledger_to_cloud() 每 5 分钟整文件覆盖服务器账本, 会冲掉
# 实盘引擎 (xnlh-real) 的全部写入。实盘上线后本机绝不能再启动本脚本。
# 必须显式设置 XNLH_ALLOW_LOCAL_SHADOW=1 才能运行 (CI/回放不需要)。
if os.environ.get('XNLH_ALLOW_LOCAL_SHADOW') != '1' and '--replay-only' not in sys.argv:
    print('CRITICAL: 本机 Shadow 引擎已被禁用 (操作红线 #1: sync_ledger_to_cloud')
    print('          会整文件覆盖服务器实盘账本)。如确需运行, 设置环境变量')
    print('          XNLH_ALLOW_LOCAL_SHADOW=1 并确认服务器 xnlh-real 已停。')
    sys.exit(1)

# 进程锁 — 单例运行
lock_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dual_shadow.lock')
try:
    lock_fd = open(lock_file_path, 'w')
    import msvcrt
    msvcrt.locking(lock_fd.fileno(), msvcrt.LK_NBLCK, 1)
except Exception as e:
    print(f"CRITICAL: 双模态 Shadow 引擎已在运行！获取进程锁失败: {e}")
    sys.exit(1)

cur_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, cur_dir)

# 必须在 import trading 之前显式指定本地数据目录
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

DATA_DIR = 'd:/XNLH/data'
SEMI_DB = f'{DATA_DIR}/semiconductor_data.db'
ALPHA_DB = f'{DATA_DIR}/alpha_os.db'
LOG_DB = f'{DATA_DIR}/trading_log.db'
SYMBOLS = ['SNDK', 'SPCX']


def archive_old_ledger():
    """归档 oiv_chg_6h 时代的旧账本, 双模态从 1000 USDT 全新开始"""
    if os.path.exists(LOG_DB):
        stamp = datetime.now().strftime('%Y%m%d')
        dst = f'{DATA_DIR}/trading_log_oiv_archive_{stamp}.db'
        # P2: 用 backup API 快照 — 自动 checkpoint WAL, 避免 copy2 拷出撕裂状态
        src = sqlite3.connect(LOG_DB)
        snap = sqlite3.connect(dst)
        src.backup(snap)
        snap.close()
        src.close()
        os.remove(LOG_DB)
        print(f'[init] 旧账本已归档 -> {dst}')
    # 附带清理 WAL 残留
    for ext in ['-wal', '-shm']:
        p = LOG_DB + ext
        if os.path.exists(p):
            os.remove(p)


def sync_market_data():
    """semiconductor_data.db -> alpha_os.db (SNDK/SPCX 1H, 全量覆盖式同步)"""
    import pandas as pd
    src = sqlite3.connect(SEMI_DB)
    frames = []
    for sym in SYMBOLS:
        df = pd.read_sql(
            f"SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h "
            f"WHERE symbol='{sym}' ORDER BY ts", src)
        # P2: 空 df 守卫 — 源库无该标的数据时跳过, 不让 iloc[0] 崩掉启动
        if df.empty:
            print(f'[sync] WARNING: {sym} 在 semiconductor_data.db 无数据, 跳过')
            continue
        frames.append(df)
    src.close()

    if not frames:
        print('[sync] 无数据! semiconductor_data.db 为空 — 先运行 --update 回填')
        return

    dst = sqlite3.connect(ALPHA_DB)
    dst.execute('''CREATE TABLE IF NOT EXISTS ohlcv_1h (
        ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL)''')
    total = 0
    for df in frames:
        sym = df['symbol'].iloc[0]
        dst.execute('DELETE FROM ohlcv_1h WHERE symbol=?', (sym,))
        df.to_sql('ohlcv_1h', dst, if_exists='append', index=False)
        total += len(df)
    dst.commit()
    dst.close()
    print(f'[sync] SNDK/SPCX -> alpha_os.db: {total} rows '
          f'({frames[0]["ts"].iloc[0]} ~ {frames[-1]["ts"].iloc[-1]})')


def update_from_vision():
    """从币安 Vision 拉最近几天日度 1H zip -> semiconductor_data.db"""
    sys.path.insert(0, 'd:/XNLH/quant/scripts')
    from shadow_dual_mode import update_market_data
    update_market_data(days_back=4)


# ===== 实时数据通道: 腾讯云服务器 SSH 中继币安合约 fapi =====
SSH_SERVER = 'root@43.160.193.84'
FAPI_KLINES = 'https://fapi.binance.com/fapi/v1/klines'


def fetch_realtime_klines(limit=40):
    """SSH 中继拉 SNDK/SPCX 实时 1H K线, upsert 到 semiconductor + alpha_os。
    失败不抛异常 — 引擎退回 alpha_os.db 现有数据 (T+1) 继续运行。"""
    import json
    import subprocess

    ok, updated = 0, []
    for sym in SYMBOLS:
        url = f'{FAPI_KLINES}?symbol={sym}USDT&interval=1h&limit={limit}'
        cmd = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
               SSH_SERVER, f"curl -s -m 25 '{url}'"]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True,
                                 timeout=45, encoding='utf-8').stdout
            rows = json.loads(out)
            if not isinstance(rows, list) or not rows:
                raise ValueError(f'bad response: {str(out)[:80]}')

            from datetime import datetime as _dt
            recs = []
            for k in rows:
                ts = _dt.fromtimestamp(k[0] / 1000, tz=timezone.utc)
                recs.append((ts.strftime('%Y-%m-%d %H:%M:%S'), sym,
                             float(k[1]), float(k[2]), float(k[3]),
                             float(k[4]), float(k[5])))

            for db in (SEMI_DB, ALPHA_DB):
                conn = sqlite3.connect(db)
                conn.execute('''CREATE TABLE IF NOT EXISTS ohlcv_1h (
                    ts TEXT, symbol TEXT, open REAL, high REAL, low REAL,
                    close REAL, volume REAL)''')
                conn.executemany(
                    'INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', recs)
                conn.commit()
                conn.close()
            ok += 1
            updated.append(f'{sym}~{recs[-1][0][11:16]}UTC')
        except Exception as e:
            print(f'[realtime] {sym} FAILED ({type(e).__name__}: {str(e)[:60]}) — fallback T+1')

    if ok:
        print(f'[realtime] {ok}/{len(SYMBOLS)} updated: {", ".join(updated)}')
    return ok


def sync_ledger_to_cloud():
    """账本同步: backup API 导出快照 -> scp 云端面板 DB (每周期上传上一状态)。
    云端需 chown ubuntu 并清掉旧 WAL, 否则 dashboard 无法写 WAL 读取出错。"""
    import subprocess
    snap = LOG_DB + '.sync'
    try:
        src = sqlite3.connect(LOG_DB)
        dst = sqlite3.connect(snap)
        src.backup(dst)
        dst.close()
        src.close()
        subprocess.run(
            ['scp', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10',
             snap, f'{SSH_SERVER}:/opt/xnlh/data/trading_log.db.incoming'],
            capture_output=True, timeout=60, check=True)
        subprocess.run(
            ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', SSH_SERVER,
             'mv /opt/xnlh/data/trading_log.db.incoming /opt/xnlh/data/trading_log.db && '
             'chown ubuntu:ubuntu /opt/xnlh/data/trading_log.db && '
             'rm -f /opt/xnlh/data/trading_log.db-wal /opt/xnlh/data/trading_log.db-shm'],
            capture_output=True, timeout=45, check=True)
        print('[ledger-sync] cloud dashboard DB updated')
    except Exception as e:
        print(f'[ledger-sync] FAILED ({type(e).__name__}: {str(e)[:70]})')
    finally:
        if os.path.exists(snap):
            os.remove(snap)


def cycle_hook():
    sync_ledger_to_cloud()      # 先上传上一周期账本
    fetch_realtime_klines()     # 再拉本周期实时数据


if __name__ == '__main__':
    args = sys.argv[1:]

    if '--init' in args:
        archive_old_ledger()

    if '--update' in args:
        update_from_vision()

    if '--realtime' in args:          # 单测: 只拉实时数据不开引擎
        fetch_realtime_klines()
        sys.exit(0)

    sync_market_data()
    fetch_realtime_klines()           # 启动即拉一次, 之后每周期前置钩子刷新

    from trading.engine import TradingEngine

    print(f"[{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC] "
          f"启动双模态 Shadow 引擎 (dual_mode_1h, SNDK 75% / SPCX 25%)...")
    engine = TradingEngine(mode='shadow')
    engine.pre_cycle_hook = cycle_hook
    engine.run(interval=300)
