#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
交易流侦察 —— 回答「这份 trades 数据有什么、能不能支撑做市研究」
=====================================================================
背景: 上一轮 (hft_l2) 的结论是「maker 方向不可测」, 根因是采集器只订了 l2Book、
      没有成交流 —— 无法分辨「被主动成交」与「价格穿透」。trades 流补上了这一块:
      `side` (A=主动卖 / B=主动买) + `users` [买方, 卖方] + `hash`。

本脚本只做**侦察**, 不下研究结论。回答五个问题:
  Q1 覆盖    每标的记录数 / 时间跨度 / 分片数
  Q2 流量    名义额 / 单笔规模分位 / 主动方 A:B 平衡
  Q3 采集健康 `recv_time_ms − ts` 分布 —— 滞后过大意味着采集端积压
  Q4 地址     唯一地址数 / 集中度 / 双向地址 (潜在做市商)
  Q5 可对齐性 与 L2 快照的时间重叠

口径
----
- `ts` = 交易所成交时间 (毫秒, UTC); `recv_time_ms` = 本机收到时间
- `side` = **主动方 (taker) 方向**: "B" = 主动买, "A" = 主动卖 (见 TRADES_DATA_DICT.md)
- `users` = [buyer, seller], 买方在前 —— **不是** maker/taker 顺序
- gzip 是多成员追加写 (同 L2 的坑), 故**不用 duckdb 读**, 走 Python 逐行

用法
----
python3 quant/research/hanging_garden/probe_trades.py
"""
from __future__ import annotations

import gzip
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

_HERE = Path(__file__).resolve().parent
TRADES = _HERE / "data" / "trades"
L2 = _HERE / "data" / "l2_market"


def iter_files(root: Path):
    for sym_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        for f in sorted(sym_dir.glob("*.jsonl.gz")):
            yield sym_dir.name, f


def main() -> int:
    if not TRADES.exists():
        print(f"❌ 目录不存在: {TRADES}")
        return 1

    print("=" * 108)
    print("  交易流侦察 (trades) —— 只做侦察, 不下结论")
    print("=" * 108)

    per_sym = defaultdict(lambda: {"n": 0, "ntl": 0.0, "shards": 0,
                                   "lo": None, "hi": None})
    ntls = defaultdict(list)          # 名义额 (美元), 不是 sz (股数)
    side_cnt = defaultdict(Counter)
    lag_ms = []
    buyer_ntl = defaultdict(float)
    seller_ntl = defaultdict(float)
    addr_n = Counter()
    n_total = 0

    files = list(iter_files(TRADES))
    for i, (sym, f) in enumerate(files, 1):
        st = per_sym[sym]
        st["shards"] += 1
        try:
            with gzip.open(f, "rt", encoding="utf-8") as fh:
                for line in fh:
                    if not line.strip():
                        continue
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if r.get("data_kind") != "trade":
                        continue
                    ts = r.get("ts")
                    if not isinstance(ts, int):
                        continue
                    ntl = r.get("notional") or 0.0
                    st["n"] += 1
                    st["ntl"] += ntl
                    st["lo"] = ts if st["lo"] is None else min(st["lo"], ts)
                    st["hi"] = ts if st["hi"] is None else max(st["hi"], ts)
                    ntls[sym].append(ntl)
                    side_cnt[sym][r.get("side")] += 1
                    rt = r.get("recv_time_ms")
                    if isinstance(rt, int):
                        lag_ms.append(rt - ts)
                    us = r.get("users") or []
                    if len(us) == 2:
                        buyer_ntl[us[0]] += ntl
                        seller_ntl[us[1]] += ntl
                        addr_n[us[0]] += 1
                        addr_n[us[1]] += 1
                    n_total += 1
        except OSError as e:
            print(f"  ⚠ 读取失败 {f}: {e}")
        if i % 200 == 0:
            print(f"    ... {i}/{len(files)} 分片  ({n_total:,} 笔)", flush=True)

    print(f"\n  分片 {len(files)} 个 | 标的 {len(per_sym)} 只 | 成交 {n_total:,} 笔")

    # ---------------- Q1 覆盖 ----------------
    print("\n" + "-" * 108)
    print("  Q1 覆盖")
    print("-" * 108)
    print(f"  {'标的':<7}{'市场':<5}{'笔数':>10}{'名义额($)':>16}{'分片':>6}"
          f"{'起(UTC)':>18}{'止(UTC)':>18}")
    from datetime import datetime, timezone

    def fmt(ms):
        return (datetime.fromtimestamp(ms / 1000, tz=timezone.utc)
                .strftime("%m-%d %H:%M") if ms else "-")

    for sym in sorted(per_sym, key=lambda s: -per_sym[s]["ntl"]):
        st = per_sym[sym]
        print(f"  {sym:<7}{'':<5}{st['n']:>10,}{st['ntl']:>16,.0f}{st['shards']:>6}"
              f"{fmt(st['lo']):>18}{fmt(st['hi']):>18}")

    # ---------------- Q2 流量 ----------------
    print("\n" + "-" * 108)
    print("  Q2 流量结构")
    print("-" * 108)
    print(f"  {'标的':<7}{'笔均$':>10}{'中位$':>10}{'P90$':>10}{'P99$':>11}"
          f"{'主动买%':>9}{'主动卖%':>9}   判")
    for sym in sorted(per_sym, key=lambda s: -per_sym[s]["ntl"]):
        st = per_sym[sym]
        a = np.array(ntls[sym], dtype=float)
        c = side_cnt[sym]
        tot = c["A"] + c["B"]
        pb = c["B"] / tot * 100 if tot else float("nan")
        pa = c["A"] / tot * 100 if tot else float("nan")
        mark = "偏买" if pb > 53 else "偏卖" if pa > 53 else "均衡"
        print(f"  {sym:<7}{st['ntl'] / max(st['n'], 1):>10,.0f}"
              f"{np.median(a):>10,.0f}{np.percentile(a, 90):>10,.0f}"
              f"{np.percentile(a, 99):>11,.0f}{pb:>9.1f}{pa:>9.1f}   {mark}")

    # ---------------- Q3 采集健康 ----------------
    print("\n" + "-" * 108)
    print("  Q3 采集健康: recv_time_ms − ts (本机收到 − 交易所成交)")
    print("-" * 108)
    if lag_ms:
        lg = np.array(lag_ms, dtype=float)
        print(f"  P10 {np.percentile(lg, 10):>10,.0f} ms | "
              f"P50 {np.percentile(lg, 50):>10,.0f} ms | "
              f"P90 {np.percentile(lg, 90):>10,.0f} ms | "
              f"P99 {np.percentile(lg, 99):>10,.0f} ms | max {lg.max():>12,.0f} ms")
        print(f"  负值 (收到早于成交, 时钟偏差): {(lg < 0).sum():,} 笔 "
              f"({(lg < 0).mean() * 100:.3f}%)")
        print("  → 若 P50 达数十秒, 说明采集端有缓冲/积压; 研究用 `ts` 不受影响,")
        print("    但**实时性**不可信 —— 做市决策不能依赖这条链路")

    # ---------------- Q4 地址 ----------------
    print("\n" + "-" * 108)
    print("  Q4 地址结构")
    print("-" * 108)
    n_addr = len(addr_n)
    tot_ntl = sum(per_sym[s]["ntl"] for s in per_sym)
    print(f"  唯一地址 {n_addr:,} 个 | 总名义额 ${tot_ntl:,.0f}")
    print()
    print(f"  {'排名':>4}{'地址':<46}{'笔数':>10}{'名义额($)':>16}{'占比':>8}  双向")
    top = sorted(addr_n.items(), key=lambda kv: -(buyer_ntl[kv[0]] + seller_ntl[kv[0]]))
    for i, (addr, _) in enumerate(top[:15], 1):
        ntl = buyer_ntl[addr] + seller_ntl[addr]
        both = "是" if buyer_ntl[addr] > 0 and seller_ntl[addr] > 0 else "否"
        print(f"  {i:>4}{addr:<46}{addr_n[addr]:>10,}{ntl:>16,.0f}"
              f"{ntl / tot_ntl * 100:>7.2f}%  {both}")
    top10 = sum(buyer_ntl[a] + seller_ntl[a] for a, _ in top[:10])
    print(f"\n  前 10 地址名义额占比: {top10 / tot_ntl * 100:.2f}%")
    print("  → 占比极高 = 有主导做市商; 双向都做 = 典型做市形态")

    # ---------------- Q5 可对齐性 ----------------
    print("\n" + "-" * 108)
    print("  Q5 与 L2 快照的可对齐性")
    print("-" * 108)
    if L2.exists():
        l2_shards = set()
        for sym_dir in (p for p in L2.iterdir() if p.is_dir()):
            for f in sym_dir.glob("*.jsonl.gz"):
                l2_shards.add(f.name)
        tr_shards = {f.name for _, f in files}
        both = l2_shards & tr_shards
        print(f"  L2 分片 {len(l2_shards)} 个 | trades 分片 {len(tr_shards)} 个 | "
              f"**同名重叠 {len(both)} 个**")
        if both:
            s = sorted(both)
            print(f"  重叠窗口: {s[0]} → {s[-1]}")
        else:
            print("  ⚠ 无重叠 —— 无法把成交对到当时的盘口")

    print("\n" + "=" * 108)
    print("  提醒: 本脚本只描述数据, 不构成任何「能不能做」的结论。")
    print("        多成员 gzip 是已知坑 (L2_DATA_DICT §三), 本脚本走 Python 逐行规避。")
    print("=" * 108)
    return 0


if __name__ == "__main__":
    sys.exit(main())
