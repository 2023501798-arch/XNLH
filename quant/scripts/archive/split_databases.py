"""
数据库物理分离与来源清晰化工具 (Database Separation by Source)
============================================================
按数据源头彻底分立数据库，杜绝同库混源污染：
1. 删除纯垃圾空库 (universe.db 0B, crypto_perp.db 28KB)
2. 币安历史全量独立存储为 quant/data/binance_tradifi.db：
   - ohlcv_15m (135万行 15m K线)
   - ohlcv_us_1h (45.3万行 美股小时线)
   - ohlcv_us_1d (10.8万行 美股复权日线)
   - ohlcv_1d (1.4万行 日线)
   - ohlcv_1h (25.7万行 币安 1H 历史与停更标的)
   任何人需要做历史参考、长周期回测、跨源对比，直接读取 binance_tradifi.db。
3. 实盘主库 quant/data/alpha_os.db 净化为 100% 纯 Hyperliquid 原生行情：
   - 仅保留 ohlcv_1h (104 只在市 HIP-2 美股，24.4万行，由 FeedWatcher 实时喂送)
   - 移除全部币安死表与停更标的后 VACUUM，物理体积从 436MB 降至 ~35MB。
"""

import os
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
# 布局差异: 本地 <root>/quant/data vs 生产 <XNLH_DATA_DIR> (=/opt/xnlh/data)。
# 自拼路径在云端会落到 /opt/xnlh/quant/data — 该处无库时 sqlite3 会静默建空库,
# 脚本"跑成功"而真库毫发无损 (静默空转)。与 check_breadth._find_db /
# dashboard _DATA_DIR 同款 env 回退。
_ENV_DATA_DIR = os.environ.get('XNLH_DATA_DIR')
DATA_DIR = Path(_ENV_DATA_DIR) if _ENV_DATA_DIR else (ROOT / 'quant' / 'data')

ALPHA_DB = DATA_DIR / 'alpha_os.db'
BINANCE_DB = DATA_DIR / 'binance_tradifi.db'
BACKUP_DB = DATA_DIR / 'alpha_os_pre_split_backup.db'

DEAD_TABLES = [
    'ohlcv_15m',
    'ohlcv_us_1h',
    'ohlcv_us_1d',
    'ohlcv_1d',
    'shadow_active_positions',
    'shadow_trade_records',
    'shadow_daily_nav',
]


def step1_remove_junk():
    print("=" * 60)
    print("  [Step 1] 清理纯垃圾空库")
    print("=" * 60)
    for fname in ['universe.db', 'crypto_perp.db']:
        p = DATA_DIR / fname
        if p.exists():
            sz = p.stat().st_size
            p.unlink()
            print(f"  ✓ 删除垃圾文件: {fname} ({sz} 字节)")
        else:
            print(f"  - 已经不存在: {fname}")


def step2_export_binance_db():
    print("\n" + "=" * 60)
    print(f"  [Step 2] 组装独立的币安历史参考库 ({BINANCE_DB.name})")
    print("=" * 60)

    # 优先检查是否已有归档生成
    archive_legacy = DATA_DIR / 'archive' / 'binance_tradifi_legacy.db'
    if archive_legacy.exists() and not BINANCE_DB.exists():
        print(f"  从已有提取产物移动到: {BINANCE_DB} ...")
        shutil.move(archive_legacy, BINANCE_DB)
        print(f"  ✓ 币安独立库就位: {BINANCE_DB} ({BINANCE_DB.stat().st_size / 1e6:.1f} MB)")
        return

    if BINANCE_DB.exists():
        print(f"  - 币安独立库已存在: {BINANCE_DB} ({BINANCE_DB.stat().st_size / 1e6:.1f} MB)")
        return

    # 若未生成过则从源库提取
    conn_src = sqlite3.connect(ALPHA_DB)
    conn_dst = sqlite3.connect(BINANCE_DB)

    for tbl in DEAD_TABLES:
        has_tbl = conn_src.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone()
        if not has_tbl:
            continue

        cnt = conn_src.execute(f"SELECT COUNT(*) FROM '{tbl}'").fetchone()[0]
        schema = conn_src.execute(
            f"SELECT sql FROM sqlite_master WHERE type='table' AND name='{tbl}'").fetchone()[0]

        conn_dst.execute(schema)
        print(f"  正在迁移表 {tbl} ({cnt:,} 行)...")
        cursor = conn_src.execute(f"SELECT * FROM '{tbl}'")
        batch_size = 50000
        while True:
            rows = cursor.fetchmany(batch_size)
            if not rows:
                break
            placeholders = ','.join(['?'] * len(rows[0]))
            conn_dst.executemany(f"INSERT INTO '{tbl}' VALUES ({placeholders})", rows)
            conn_dst.commit()
        print(f"  ✓ 迁移完成: {tbl}")

    # 导出 ohlcv_1h 中币安停更标的
    conn_dst.execute("""
        CREATE TABLE IF NOT EXISTS ohlcv_1h (
            ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL,
            PRIMARY KEY (ts, symbol)
        )
    """)
    conn_dst.execute("CREATE INDEX IF NOT EXISTS idx_b_sym_ts ON ohlcv_1h (symbol, ts)")

    rows = conn_src.execute("SELECT symbol, MAX(ts) FROM ohlcv_1h GROUP BY symbol").fetchall()
    dead_syms = [s for s, mx in rows if not mx or mx < '2026-09-10']
    dead_count = 0
    for sym in dead_syms:
        candles = conn_src.execute(
            "SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchall()
        conn_dst.executemany("INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)", candles)
        dead_count += len(candles)

    conn_dst.commit()
    conn_dst.close()
    conn_src.close()
    print(f"  ✓ 币安 1H 历史迁移完成: {dead_count:,} 行 ({len(dead_syms)} 个标的)")


def step3_clean_and_vacuum_alpha_os():
    print("\n" + "=" * 60)
    print("  [Step 3] 净化 alpha_os.db 并 VACUUM 瘦身")
    print("=" * 60)
    conn = sqlite3.connect(ALPHA_DB)

    # 1. DROP 死表
    for tbl in DEAD_TABLES:
        conn.execute(f"DROP TABLE IF EXISTS '{tbl}'")
    conn.commit()

    # 2. DELETE 停更标的
    rows = conn.execute("SELECT symbol, MAX(ts) FROM ohlcv_1h GROUP BY symbol").fetchall()
    dead_binance_syms = [s for s, mx in rows if not mx or mx < '2026-09-10']
    if dead_binance_syms:
        print(f"  从 ohlcv_1h 剔除 {len(dead_binance_syms)} 个币安停更标的...")
        conn.execute("BEGIN TRANSACTION")
        for sym in dead_binance_syms:
            conn.execute("DELETE FROM ohlcv_1h WHERE symbol=?", (sym,))
        conn.commit()

    # 3. 统计残留表与行数
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
    print(f"  alpha_os.db 现役表清单: {tables}")
    for t in tables:
        cnt = conn.execute(f"SELECT COUNT(*) FROM '{t}'").fetchone()[0]
        syms_cnt = conn.execute(f"SELECT COUNT(DISTINCT symbol) FROM '{t}'").fetchone()[0]
        print(f"    - {t}: {cnt:,} 行 ({syms_cnt} 个纯 Hyperliquid 标的)")

    conn.close()

    # 4. VACUUM
    size_before = ALPHA_DB.stat().st_size / 1e6
    print(f"\n  执行 VACUUM 压缩物理空间 (当前: {size_before:.1f} MB)...")
    conn = sqlite3.connect(ALPHA_DB)
    conn.execute("VACUUM")
    conn.close()
    size_after = ALPHA_DB.stat().st_size / 1e6
    print(f"  ✓ VACUUM 完成! 物理体积: {size_before:.1f} MB -> {size_after:.1f} MB (释放 {size_before - size_after:.1f} MB)")


def step4_cleanup_temp_archive():
    # 清理过程中的临时备份目录
    archive_dir = DATA_DIR / 'archive'
    if archive_dir.exists():
        backup_files = list(archive_dir.glob('*'))
        for f in backup_files:
            f.unlink()
        archive_dir.rmdir()
        print(f"\n  ✓ 清理临时过渡目录: {archive_dir}")


def main():
    # fail-closed: 目标库必须真实存在, 杜绝在错误布局下对空库"静默空转"
    if not ALPHA_DB.is_file():
        print(f'  [FATAL] 目标库不存在: {ALPHA_DB}')
        print(f'          XNLH_DATA_DIR={os.environ.get("XNLH_DATA_DIR")!r} '
              f'→ DATA_DIR={DATA_DIR}')
        sys.exit(1)
    print(f'  目标库: {ALPHA_DB} ({ALPHA_DB.stat().st_size / 1e6:.1f} MB)')
    print(f'  数据目录: {DATA_DIR}')
    step1_remove_junk()
    step2_export_binance_db()
    step3_clean_and_vacuum_alpha_os()
    step4_cleanup_temp_archive()
    print("\n" + "=" * 60)
    print("  🎉 数据库分立全部就绪！源头清白，边界分明。")
    print("=" * 60)


if __name__ == '__main__':
    if '--check' in sys.argv:
        print('=' * 60)
        print('  路径自检 (只读, 不触碰任何库)')
        print('=' * 60)
        print(f'  ROOT          = {ROOT}')
        print(f'  DATA_DIR      = {DATA_DIR}')
        print(f'  ALPHA_DB      = {ALPHA_DB}  (exists={ALPHA_DB.is_file()})')
        print(f'  BINANCE_DB    = {BINANCE_DB}  (exists={BINANCE_DB.is_file()})')
        print(f'  BACKUP_DB     = {BACKUP_DB}  (exists={BACKUP_DB.is_file()})')
        print(f'  XNLH_DATA_DIR = {os.environ.get("XNLH_DATA_DIR")!r}')
        sys.exit(0)
    main()
