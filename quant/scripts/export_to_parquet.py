"""
SQLite 到 Parquet 极速时序导出工具
==================================
将历史 SQLite 数据库 (如 hyperliquid_1h.db / alpha_os.db) 中的行情数据
批量转换并导出为标准 ZSTD 压缩的 Parquet 文件，存放于 data/parquet/ohlcv/。

用法:
    python quant/scripts/export_to_parquet.py [--db hyperliquid_1h.db] [--symbol BTC] [--freq 1h]
"""
import argparse
import os
import sqlite3
import sys
import time
from typing import List, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE) if os.path.basename(_HERE) == 'scripts' else _HERE
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)
for p in [_PROJECT_DIR, _QUANT_DIR]:
    if p not in sys.path:
        sys.path.insert(0, p)

import pandas as pd

from quant.config.paths import PROJECT_ROOT
from quant.backtest.pipeline.base import resolve_valid_db_path
from quant.backtest.adapter.duckdb_catalog import DuckDBCatalog


def export_sqlite_to_parquet(
    db_name: str = "hyperliquid_1h.db",
    symbols: Optional[List[str]] = None,
    freq: str = "1h",
) -> int:
    """批量从 SQLite 导出至 Parquet (附带前置表存在性核验与异常上下文追踪)"""
    db_path = resolve_valid_db_path(db_name)
    if not os.path.exists(db_path) or os.path.getsize(db_path) <= 1024:
        print(f"[Error] 数据库文件不存在或为空: {db_path}", file=sys.stderr)
        return 1

    table_name = f"ohlcv_{freq.lower()}"
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)

    try:
        # 卫语句: 核验 SQLite 物理表中是否存在目标周期表
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
        if not cur.fetchone():
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'ohlcv_%'")
            existing_tables = [r[0] for r in cur.fetchall()]
            print(
                f"[Error] 数据库 {db_name} 中不存在表 {table_name!r}。可用表: {existing_tables}",
                file=sys.stderr,
            )
            return 1

        # 获取目标标的列表
        if symbols:
            target_symbols = symbols
        else:
            cur.execute(f"SELECT DISTINCT symbol FROM {table_name}")
            rows = cur.fetchall()
            target_symbols = [r[0] for r in rows if r[0]]

        if not target_symbols:
            print(f"[Warn] 表 {table_name} 中未找到任何标的数据", file=sys.stderr)
            return 0

        catalog = DuckDBCatalog()
        total = len(target_symbols)
        print(f"开始导出 {total} 个标的从 {db_name} 到 Parquet ({freq})...")
        t_all = time.perf_counter()

        exported_count = 0
        failed_symbols = []

        for i, sym in enumerate(target_symbols, 1):
            t0 = time.perf_counter()
            df = pd.read_sql(
                f"SELECT ts, open, high, low, close, volume FROM {table_name} WHERE symbol=? ORDER BY ts",
                conn,
                params=(sym,),
            )
            if df.empty:
                continue

            try:
                out_path = catalog.export_df_to_parquet(df, sym, freq=freq)
                dt = time.perf_counter() - t0
                size_kb = os.path.getsize(out_path) / 1024
                exported_count += 1
                print(f"  [{i}/{total}] {sym:<12} -> {len(df):>6} 根 ({size_kb:>7.1f} KB, {dt*1000:>5.1f}ms)")
            except Exception as e:
                failed_symbols.append((sym, str(e)))
                print(f"  [{i}/{total}] {sym:<12} -> 导出失败: {e}", file=sys.stderr)

        total_elapsed = time.perf_counter() - t_all
        print(f"\n导出完成! 成功 {exported_count}/{total} 个标的，总耗时 {total_elapsed:.2f}s")
        if failed_symbols:
            print(f"[Warn] 失败标的: {failed_symbols}", file=sys.stderr)
            return 1

        return 0

    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="SQLite 到 Parquet 极速导出")
    parser.add_argument("--db", default="hyperliquid_1h.db", help="源数据库名称 (默认 hyperliquid_1h.db)")
    parser.add_argument("--symbol", help="指定单个标的代码 (如 BTC)")
    parser.add_argument("--freq", default="1h", help="K线周期 (默认 1h)")
    args = parser.parse_args()

    syms = [args.symbol] if args.symbol else None
    sys.exit(export_sqlite_to_parquet(args.db, syms, args.freq))


if __name__ == "__main__":
    main()
