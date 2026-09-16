#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
空中花园 · L2 盘口快照质量诊断 (clean_l2)
==========================================
扫描 `data/l2_market/` 全量 .jsonl.gz 分片, 统计数据质量问题。
**只读, 不写** —— 诊断先行, 清洗策略由结果决定
(纪律: 盲目删行会杀掉真实信号, 先看清楚再动手)。

检查项 (13 类):
  [1]  bad_json           JSON 解析失败
  [2]  missing_field      必填字段缺失 (ts/sym/mid/sp_bps/bids/asks)
  [3]  bad_book_shape     bids/asks 空或非列表
  [4]  crossed_book       ★ 盘口交叉 best_bid >= best_ask (最严重)
  [5]  bad_price          价格 <=0 / NaN / Inf
  [6]  bad_size           数量 <=0 / NaN / Inf
  [7]  mid_mismatch       mid != (bid1+ask1)/2 (相对容差 1e-4)
  [8]  sp_mismatch        sp_bps 与重算值偏差 > 0.01 bp
  [9]  ts_nonmonotonic    同分片内 ts 回退
  [10] ts_out_of_shard    ts 落在分片小时窗之外
  [11] ts_dup             同分片内 ts 重复
  [12] sym_mismatch       记录 symbol 与目录名不符
  [13] levels_not_5       档位数 != 5 (提示性, 非错误)

用法:
  python3 quant/research/hanging_garden/clean_l2.py             # 全量诊断
  python3 quant/research/hanging_garden/clean_l2.py --jobs 4    # 指定并发
  python3 quant/research/hanging_garden/clean_l2.py --limit 40  # 只扫前 N 片
"""
import argparse
import gzip
import json
import math
import os
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
ROOT = _HERE / "data" / "l2_market"

REQUIRED = ("ts", "sym", "mid", "sp_bps", "bids", "asks")


def check_file(path_str: str):
    """扫描单个分片, 返回 (计数字典, 样例字典, 总行数)。"""
    path = Path(path_str)
    tag = path.name.split(".")[0]                 # 20260916_12
    expect_sym = path.parent.name
    try:
        exp = (int(tag[:4]), int(tag[4:6]), int(tag[6:8]), int(tag[9:11]))
    except Exception:
        exp = None

    c = Counter()
    samples = defaultdict(list)
    last_ts = None
    seen = set()
    n = 0

    def note(key, msg, limit=2):
        if len(samples[key]) < limit:
            samples[key].append(msg)

    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                n += 1
                try:
                    d = json.loads(line)
                except Exception:
                    c["bad_json"] += 1
                    note("bad_json", line[:100])
                    continue

                missing = [k for k in REQUIRED if k not in d]
                if missing:
                    c["missing_field"] += 1
                    note("missing_field", f"{tag} 缺 {missing}")
                    continue

                ts = d["ts"]
                if isinstance(ts, (int, float)):
                    if last_ts is not None and ts < last_ts:
                        c["ts_nonmonotonic"] += 1
                        note("ts_nonmonotonic", f"{tag} {last_ts} -> {ts}")
                    last_ts = ts
                    if ts in seen:
                        c["ts_dup"] += 1
                        note("ts_dup", f"{tag} ts={ts}")
                    seen.add(ts)
                    if exp is not None:
                        dt = datetime.fromtimestamp(ts / 1000, tz=timezone.utc)
                        if (dt.year, dt.month, dt.day, dt.hour) != exp:
                            c["ts_out_of_shard"] += 1
                            note("ts_out_of_shard", f"{tag} vs {dt:%Y%m%d_%H}")

                if d["sym"] != expect_sym:
                    c["sym_mismatch"] += 1
                    note("sym_mismatch", f"{expect_sym} vs {d['sym']}")

                bids, asks = d["bids"], d["asks"]
                if (not isinstance(bids, list) or not isinstance(asks, list)
                        or not bids or not asks):
                    c["bad_book_shape"] += 1
                    note("bad_book_shape",
                         f"{tag} bids={len(bids) if isinstance(bids, list) else type(bids).__name__}")
                    continue
                if len(bids) != 5 or len(asks) != 5:
                    c["levels_not_5"] += 1

                try:
                    bb, ba = float(bids[0][0]), float(asks[0][0])
                    bs, sa = float(bids[0][1]), float(asks[0][1])
                except Exception:
                    c["bad_level_value"] += 1
                    continue

                for v in (bb, ba):
                    if not math.isfinite(v) or v <= 0:
                        c["bad_price"] += 1
                        note("bad_price", f"{tag} px={v}")
                for lbl, v in (("bid1", bs), ("ask1", sa)):
                    if not math.isfinite(v) or v <= 0:
                        c["bad_size"] += 1
                        note("bad_size", f"{tag} {lbl}_sz={v} (bb={bb} ba={ba})")

                if bb >= ba:
                    c["crossed_book"] += 1
                    note("crossed_book", f"{tag} bid={bb} ask={ba}")

                mid = d["mid"]
                if isinstance(mid, (int, float)) and bb > 0 and ba > 0:
                    calc = (bb + ba) / 2.0
                    if calc > 0 and abs(mid - calc) / calc > 1e-4:
                        c["mid_mismatch"] += 1
                        note("mid_mismatch", f"{tag} rec={mid} calc={calc:.6f}")

                sp = d["sp_bps"]
                if isinstance(sp, (int, float)) and bb > 0 and ba > 0:
                    calc_sp = (ba - bb) / ((ba + bb) / 2.0) * 10000.0
                    if abs(sp - calc_sp) > 0.01:
                        c["sp_mismatch"] += 1
                        note("sp_mismatch", f"{tag} rec={sp:.4f} calc={calc_sp:.4f}")

    except Exception as e:
        c["file_error"] += 1
        note("file_error", f"{path.name}: {type(e).__name__}: {e}")

    return dict(c), {k: v for k, v in samples.items()}, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 4))
    ap.add_argument("--limit", type=int, default=0, help="只扫前 N 个分片 (调试)")
    args = ap.parse_args()

    if not ROOT.exists():
        print(f"❌ 数据目录不存在: {ROOT}")
        return 1

    files = sorted(str(p) for p in ROOT.rglob("*.jsonl.gz"))
    if args.limit:
        files = files[: args.limit]
    if not files:
        print(f"❌ 未找到 .jsonl.gz 分片: {ROOT}")
        return 1

    print("=" * 92)
    print(f"  空中花园 · L2 盘口质量诊断 — {len(files)} 分片 / jobs={args.jobs}")
    print("=" * 92)

    total = Counter()
    all_samples = defaultdict(list)
    n_records = 0

    with ProcessPoolExecutor(max_workers=args.jobs) as ex:
        for i, (c, s, n) in enumerate(ex.map(check_file, files, chunksize=8), 1):
            total.update(c)
            n_records += n
            for k, v in s.items():
                if len(all_samples[k]) < 3:
                    all_samples[k].extend(v[: 3 - len(all_samples[k])])
            if i % 400 == 0 or i == len(files):
                print(f"  ... {i}/{len(files)} 分片已扫 ({n_records:,} 条)", flush=True)

    print()
    print(f"  总记录数: {n_records:,}")
    print()
    print(f"  {'检查项':<18} {'计数':>11}  {'占比':>9}   判定")
    print("  " + "-" * 70)

    def row(key, label, warn_only=False):
        v = total.get(key, 0)
        pct = (v / n_records * 100) if n_records else 0.0
        if v == 0:
            mark = "✅"
        elif warn_only:
            mark = "提示"
        else:
            mark = "★ 需处理"
        print(f"  {label:<18} {v:>11,}  {pct:>8.4f}%   {mark}")

    row("bad_json", "JSON 解析失败")
    row("missing_field", "字段缺失")
    row("bad_book_shape", "盘口结构非法")
    row("crossed_book", "盘口交叉 ★")
    row("bad_price", "价格非法")
    row("bad_size", "数量非法")
    row("bad_level_value", "档位值非法")
    row("mid_mismatch", "mid 不一致")
    row("sp_mismatch", "sp_bps 不一致")
    row("ts_nonmonotonic", "ts 非单调")
    row("ts_out_of_shard", "ts 跨分片")
    row("ts_dup", "ts 重复")
    row("sym_mismatch", "标的不符")
    row("levels_not_5", "档位数≠5", warn_only=True)
    row("file_error", "文件读取错误")

    if all_samples:
        print()
        print("  样例:")
        for k, v in sorted(all_samples.items()):
            for s in v[:2]:
                print(f"    [{k}] {s}")

    print()
    fatal = sum(total.get(k, 0) for k in (
        "bad_json", "missing_field", "bad_book_shape", "crossed_book",
        "bad_price", "bad_size", "bad_level_value", "mid_mismatch",
        "sp_mismatch", "ts_nonmonotonic", "ts_out_of_shard", "ts_dup",
        "sym_mismatch", "file_error"))
    if fatal == 0:
        print("  🎉 全部检查通过 — 数据可直接用于研究, 无需清洗")
    else:
        print(f"  ⚠ 共 {fatal:,} 条记录命中问题项 ({fatal/n_records*100:.4f}%) — 需制定清洗策略")
    print("=" * 92)
    return 0


if __name__ == "__main__":
    sys.exit(main())
