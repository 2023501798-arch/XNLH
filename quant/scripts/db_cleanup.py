"""
数据库清理脚本 — 压缩 trading_log.db 和 alpha_os.db
====================================================
2026-08-16 重写 (R-6):
  - equity/event_log/data_snapshots 改为时间窗保留 (旧版"最近1000行"在 10s/60s
    写入节奏下只覆盖数小时, 会吃掉日损熔断的当日首行基线 → -5% 日损保护失真;
    event_log 1000 行也会毁掉故障复盘的审计链 — OI 事故的教训之一)
  - 保留策略: equity 保留 90 天 (基线行天然在内); event_log/data_snapshots 保留 90 天
  - alpha_os 清理段加表存在守卫 (open_interest/funding_rate 表已随 OI 弃用删除,
    旧版直接查会 OperationalError 崩溃, 导致 VACUUM 永远执行不到)
  - 路径尊重 XNLH_DATA_DIR, 默认服务器 /opt/xnlh/data (行为不变)

用法: python db_cleanup.py [--dry-run]
"""
import sqlite3
import os
import sys
import time

DATA_DIR = os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data')
KEEP_DAYS = 90
DRY_RUN = '--dry-run' in sys.argv


def _cutoff(days: str = None):
    cutoff = time.time() - KEEP_DAYS * 86400
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(cutoff))


def prune_time_window(conn, table, ts_col='ts', label=None):
    """按时间窗删除旧数据。表不存在时跳过 (本地/全新 DB 无此表)。返回删除行数。"""
    label = label or table
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    if not exists:
        print(f"  {label}: 表不存在, 跳过")
        return 0
    cutoff = _cutoff()
    n = conn.execute(
        f"SELECT COUNT(*) FROM {table} WHERE {ts_col} < ?", (cutoff,)).fetchone()[0]
    if n > 0:
        print(f"  {label}: 删除 {n} 行 (早于 {cutoff}, 保留 {KEEP_DAYS} 天)")
        if not DRY_RUN:
            conn.execute(f"DELETE FROM {table} WHERE {ts_col} < ?", (cutoff,))
    else:
        print(f"  {label}: {conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]} 行, 无需清理")
    return n


def vacuum_db(path, name):
    if DRY_RUN:
        print(f"\n  [dry-run] 跳过 VACUUM {name}")
        return
    print(f"\n  VACUUM {name}...")
    conn = sqlite3.connect(path)
    before = os.path.getsize(path) / 1024 / 1024
    print(f"    Before: {before:.1f} MB")
    conn.execute("VACUUM")
    conn.close()
    after = os.path.getsize(path) / 1024 / 1024
    print(f"    After:  {after:.1f} MB  (saved {before-after:.1f} MB)")


def clean_trading_log(path):
    print("=" * 60)
    print("  Cleaning trading_log.db")
    print("=" * 60)

    conn = sqlite3.connect(path)
    # R-6: equity 时间窗保留 — 当日首行基线 (日损熔断依赖) 天然保全
    prune_time_window(conn, 'equity')
    # R-6: event_log 审计链保留 90 天 (旧版 1000 行 ≈ 数天, 毁复盘能力)
    prune_time_window(conn, 'event_log', ts_col='timestamp')
    prune_time_window(conn, 'data_snapshots', ts_col='timestamp')

    if not DRY_RUN:
        conn.commit()
    conn.close()
    vacuum_db(path, 'trading_log.db')


def clean_alpha_os(path):
    print(f"\n{'='*60}")
    print("  Cleaning alpha_os.db")
    print("=" * 60)

    conn = sqlite3.connect(path)
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]

    # Drop redundant ohlcv_binance table (data is in ohlcv_1h)
    if 'ohlcv_binance' in tables:
        count = conn.execute("SELECT COUNT(*) FROM ohlcv_binance").fetchone()[0]
        print(f"\n  Dropping ohlcv_binance ({count} rows) - duplicate of ohlcv_1h")
        if not DRY_RUN:
            conn.execute("DROP TABLE ohlcv_binance")

    # R-6: 表存在守卫 — open_interest/funding_rate 已随 OI 模块弃用删除,
    # 旧版无条件查询会 OperationalError, 使整个 alpha_os 清理段中断
    for legacy in ('open_interest', 'funding_rate'):
        if legacy in tables:
            cutoff = _cutoff()
            n = conn.execute(
                f"SELECT COUNT(*) FROM {legacy} WHERE ts < ?", (cutoff,)).fetchone()[0]
            if n > 0:
                print(f"  删除 {legacy} 旧数据 {n} 行")
                if not DRY_RUN:
                    conn.execute(f"DELETE FROM {legacy} WHERE ts < ?", (cutoff,))
        else:
            print(f"  {legacy}: 表不存在 (已随 OI 弃用), 跳过")

    if not DRY_RUN:
        conn.commit()
    conn.close()
    vacuum_db(path, 'alpha_os.db')


def remove_old_files():
    print(f"\n{'='*60}")
    print("  Removing unused database and data files")
    print("=" * 60)

    old_files = [
        'alpha_os.db.bak_zec_fix_20260803_205522',  # 43MB backup
        'all_3_july.db',          # old july data
        'full_july_data.db',      # old july data
        'clean_data.db',
        'ohlcv_binance.db',
        'trading.db',
        'trading_log_shadow_bak.db',
        'funding_long.db',
        'binance_ohlcv.csv',
        'real.log',
        'ic_monitor.log',
    ]
    for name in old_files:
        f = os.path.join(DATA_DIR, name)
        if os.path.exists(f):
            sz = os.path.getsize(f) / 1024
            print(f"  Removing: {name} ({sz:.0f} KB)")
            if not DRY_RUN:
                os.remove(f)
        else:
            print(f"  Already gone: {name}")


def report_sizes():
    print(f"\n{'='*60}")
    print("  Final database sizes")
    print("=" * 60)
    for db_name in ['trading_log.db', 'alpha_os.db']:
        p = os.path.join(DATA_DIR, db_name)
        if os.path.exists(p):
            sz = os.path.getsize(p) / 1024 / 1024
            conn = sqlite3.connect(p)
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            total_rows = 0
            for (t,) in tables:
                try:
                    total_rows += conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                except Exception:
                    pass
            conn.close()
            print(f"  {db_name}: {sz:.1f} MB, {len(tables)} tables, {total_rows:,} rows")


if __name__ == '__main__':
    if DRY_RUN:
        print("*** DRY-RUN 模式 — 只打印, 不修改 ***")
    clean_trading_log(os.path.join(DATA_DIR, 'trading_log.db'))
    clean_alpha_os(os.path.join(DATA_DIR, 'alpha_os.db'))
    remove_old_files()
    report_sizes()
    print("\n  Done!")
