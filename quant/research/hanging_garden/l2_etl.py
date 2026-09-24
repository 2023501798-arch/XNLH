#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
空中花园 · L2 快照 → 列式表 (l2_etl)
=====================================
把 `data/l2_market/` 的 1,620 个 .jsonl.gz 展平成 Parquet, 按标的 hive 分区。

**诊断前置** (`clean_l2.py`, 2026-09-16):
    1,646,904 条中 13 项检查全零 (JSON/字段/结构/交叉/价格/档位/mid/sp_bps/单调/重复/标的/文件读取)
    仅两类边界问题:
      · bad_size         994 条 (0.0608%)  best 档挂单量为 0   → 标记列
      · ts_out_of_shard  876 条 (0.0535%)  ts 落在分片小时窗外 → 按 ts 重新分桶即可

**gzip 归一化 (必须)**: 采集器是「10s 缓冲批量 gzip **追加**」, 故每个分片含数百个
    gzip 成员 (实测 55~360 个)。DuckDB `read_json_auto` 在多成员 gzip 上**会漏读尾部**:
    实测 5/1620 分片受影响 (漏 1,551 条 = 0.095%), 缺失段恒在每小时 43~59 分 (文件尾)。
    而 `zcat` / Python `gzip` / `gzip -t` 三者均读到完整行数且校验通过 —— **文件本身完整**,
    是 DuckDB 读取端的问题。重写为单成员 gzip 后 100% 读全 (已验证)。
    → 本脚本先归一化再转换, 归一等价于"解压重压", 不改动任何内容。

**清洗纪律**: 不删行 —— 只加标记列 (`flag_zero_size`), 由下游自行决定是否过滤。

产物:
    `data/.l2_norm/`    归一化后的单成员 gzip (中间产物, 可删; 保留可加速重跑)
    `data/l2_clean/`    Parquet 主产物 (按 sym 分区, ZSTD)

用法:
  python3 quant/research/hanging_garden/l2_etl.py               # 全流程
  python3 quant/research/hanging_garden/l2_etl.py --skip-norm   # 跳过归一化 (已有产物时)
  python3 quant/research/hanging_garden/l2_etl.py --verify-only # 只校验
"""
import argparse
import gzip
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb

_HERE = Path(__file__).resolve().parent
SRC = _HERE / "data" / "l2_market"
NORM = _HERE / "data" / ".l2_norm"
DST = _HERE / "data" / "l2_clean"

_EXPECT_TOTAL = 3_035_114          # clean_l2.py 实测 (python 逐行计数)
# 变更史:
#   2026-09-16  1,635,896 → 1,646,904  hft_l2/ 并入 (20 个更完整的 _12 + 20 个 _13)
#   2026-09-18  1,646,904 → 2,171,457  L2 拉到 09-18 06:00 (1,640 → 2,460 分片)
#   2026-09-21  2,171,457 → 3,035,114  全量镜像拉到 09-21 10:00 (2,460 → 3,980 分片 / 20 标的 × 199)
#              同时把 ORCL 游离单片 (75 行) 移出面板至 data/_stray/, 不计入真值
# 注意: 这个常量是**会动的** —— 每次从云端拉新数据后都要重跑并更新,
#       否则 verify 必然报 ❌。它是「与 python 逐行真值一致」的断言, 不是固定基线。

_FLATTEN = """
SELECT
    ts,
    to_timestamp(ts / 1000.0)                       AS dt,
    sym, mkt, in_sess, mid, sp_bps,
    bids[1][1] AS bid1_px, bids[1][2] AS bid1_sz,
    bids[2][1] AS bid2_px, bids[2][2] AS bid2_sz,
    bids[3][1] AS bid3_px, bids[3][2] AS bid3_sz,
    bids[4][1] AS bid4_px, bids[4][2] AS bid4_sz,
    bids[5][1] AS bid5_px, bids[5][2] AS bid5_sz,
    asks[1][1] AS ask1_px, asks[1][2] AS ask1_sz,
    asks[2][1] AS ask2_px, asks[2][2] AS ask2_sz,
    asks[3][1] AS ask3_px, asks[3][2] AS ask3_sz,
    asks[4][1] AS ask4_px, asks[4][2] AS ask4_sz,
    asks[5][1] AS ask5_px, asks[5][2] AS ask5_sz,
    list_sum([bids[i][2] FOR i IN [1, 2, 3, 4, 5]]) AS bid_depth,
    list_sum([asks[i][2] FOR i IN [1, 2, 3, 4, 5]]) AS ask_depth,
    -- ★ 原始档位深度 (采集器 5→20 档切换于 2026-09-21, 见 L2_DATA_DICT 档位断点表)
    --   上面 bid/ask 1~5 只保 Top5, 不加这两列则「深档 era」在下游完全不可见
    len(bids)                                       AS n_bids,
    len(asks)                                       AS n_asks,
    CASE
        WHEN list_sum([bids[i][2] FOR i IN [1, 2, 3, 4, 5]])
           + list_sum([asks[i][2] FOR i IN [1, 2, 3, 4, 5]]) > 0
        THEN (list_sum([bids[i][2] FOR i IN [1, 2, 3, 4, 5]])
            - list_sum([asks[i][2] FOR i IN [1, 2, 3, 4, 5]]))
           / (list_sum([bids[i][2] FOR i IN [1, 2, 3, 4, 5]])
            + list_sum([asks[i][2] FOR i IN [1, 2, 3, 4, 5]]))
        ELSE NULL
    END                                             AS obi,
    (bids[1][2] <= 0 OR asks[1][2] <= 0)            AS flag_zero_size,
    -- ★ 来源代次追溯: A 代分片 (2026-09-13 早批, 仅 8 键) 无这三字段 → 自动 NULL
    --   不带出来则三代 schema 在 Parquet 层完全不可见, 无法区分采集器代次
    venue, data_kind, feed,
    event_time, recv_time_ms, request_time_ms,
    regexp_extract(filename, '[^/]+$')              AS source_shard
FROM read_json_auto('{pattern}', filename = true, union_by_name = true)
"""


def _norm_one(pair):
    """把多成员 gzip 重写为单成员 gzip (内容逐字节等价)。"""
    src, dst = pair
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with gzip.open(src, "rt", encoding="utf-8") as fi, \
         gzip.open(dst, "wt", encoding="utf-8", compresslevel=6) as fo:
        for line in fi:
            fo.write(line)
            n += 1
    return n


def normalize(jobs: int):
    files = sorted(SRC.glob("*/*.jsonl.gz"))
    pairs = [(str(p), str(NORM / p.parent.name / p.name)) for p in files]
    print(f"\n  [1/3] gzip 归一化: {len(pairs)} 分片 (多成员 → 单成员)")
    t0 = time.time()
    total = 0
    with ProcessPoolExecutor(max_workers=jobs) as ex:
        for i, n in enumerate(ex.map(_norm_one, pairs, chunksize=8), 1):
            total += n
            if i % 400 == 0 or i == len(pairs):
                print(f"        ... {i}/{len(pairs)}  ({total:,} 行)", flush=True)
    print(f"        ✅ 归一化完成 {total:,} 行, 耗时 {time.time() - t0:.1f} 秒")
    return total


def verify(con):
    if not DST.exists():
        print(f"❌ 产物不存在: {DST}")
        return 1
    print("\n" + "=" * 84)
    print("  产物校验")
    print("=" * 84)
    total = con.execute(f"SELECT count(*) FROM read_parquet('{DST}/**/*.parquet')").fetchone()[0]
    npart = len(list(DST.glob("sym=*")))
    size_mb = sum(f.stat().st_size for f in DST.rglob("*.parquet")) / 1048576
    print(f"  分区数: {npart}    总记录: {total:,}    体积: {size_mb:.1f} MB")

    if total == _EXPECT_TOTAL:
        print(f"  ✅ 与 python 逐行真值一致 ({_EXPECT_TOTAL:,})")
    else:
        print(f"  ❌ 与真值不符! 期望 {_EXPECT_TOTAL:,}, 实得 {total:,}, 差 {_EXPECT_TOTAL - total:,}")

    fz = con.execute(
        f"SELECT count(*) FROM read_parquet('{DST}/**/*.parquet') WHERE flag_zero_size"
    ).fetchone()[0]
    print(f"  flag_zero_size: {fz:,} ({fz / total * 100:.4f}%)")

    print("\n  [会话分布]")
    for in_sess, n, avg_sp, med_sp in con.execute(f"""
        SELECT in_sess, count(*), round(avg(sp_bps), 4),
               round(median(sp_bps), 4)
        FROM read_parquet('{DST}/**/*.parquet')
        GROUP BY in_sess ORDER BY in_sess DESC
    """).fetchall():
        print(f"    in_sess={in_sess!s:<5} n={n:>10,}  avg_sp={avg_sp:>7} bp  med_sp={med_sp:>7} bp")
    print("=" * 84)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify-only", action="store_true")
    ap.add_argument("--skip-norm", action="store_true")
    ap.add_argument("--threads", type=int, default=8)
    args = ap.parse_args()

    if not SRC.exists():
        print(f"❌ 源目录不存在: {SRC}")
        return 1

    con = duckdb.connect()
    con.execute(f"SET threads TO {args.threads}")
    con.execute("SET preserve_insertion_order TO false")
    con.execute("SET timezone TO 'UTC'")          # ★ dt 列以 UTC 呈现

    if args.verify_only:
        return verify(con)

    print("=" * 84)
    print("  空中花园 · L2 → Parquet ETL (含 gzip 归一化)")
    print("=" * 84)
    print(f"  源:   {SRC}")
    print(f"  归一: {NORM}")
    print(f"  产物: {DST}")

    if not args.skip_norm or not NORM.exists():
        if NORM.exists():
            shutil.rmtree(NORM)
        normalize(args.threads)
    else:
        print("\n  [1/3] 跳过归一化 (复用既有产物)")

    print("\n  [2/3] DuckDB 展平 + 写 Parquet ...")
    if DST.exists():
        shutil.rmtree(DST)
    DST.mkdir(parents=True, exist_ok=True)
    pattern = str(NORM / "*" / "*.jsonl.gz")
    t0 = time.time()
    con.execute(
        f"COPY ({_FLATTEN.format(pattern=pattern)}) TO '{DST}' "
        f"(FORMAT PARQUET, PARTITION_BY (sym), COMPRESSION ZSTD, OVERWRITE_OR_IGNORE)"
    )
    print(f"        ✅ 完成, 耗时 {time.time() - t0:.1f} 秒")

    print("\n  [3/3] 校验")
    return verify(con)


if __name__ == "__main__":
    sys.exit(main() or 0)
