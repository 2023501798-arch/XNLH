#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 时段采样器 (l2_session_sampler)
==========================================
**目的**：验证 §二·J 时段修正所依赖的核心假设 —— **"L2 深度 ∝ 该时段成交额"**。

原理：`capacity_session_adjust.py` 把 13:38Z 的快照按 0.559× 外推到现役交易时段。
      但那个倍率来自"成交额占比之比"，**假设深度与成交额同比例变化**（未验证）。
      如果该假设不成立，整张容量表的修正就是错的。

做法：跨多个 UTC 小时重复采样 L2 → 得到"小时 → 全池深度"的实测曲线，
      再与 `hyperliquid_1h.db` 的"小时 → 成交额"曲线做对照。

    hl_depth_capacity.py 是薄封装：只负责按循环调用它并落盘分文件。

用法:
  python quant/research/lindongbao/l2_session_sampler.py --every-min 30 --until-hour 20
  python quant/research/lindongbao/l2_session_sampler.py --once      # 只采一次
"""
import argparse
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

_HERE = Path(__file__).resolve().parent
OUT_DIR = _HERE / "data" / "l2_sessions"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def take_one(extra_gap=0.2):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    name = f"l2cap_{now.strftime('%Y%m%dT%H%MZ')}.json"
    cmd = [sys.executable, str(_HERE / "hl_depth_capacity.py"),
           "--all-from-db", "--gap", str(extra_gap),
           "--out", str(OUT_DIR / name)]
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True)
    ok = r.returncode == 0 and (OUT_DIR / name).exists()
    print(f"[{now.strftime('%H:%M:%SZ')}] {name}  "
          f"{'✅' if ok else '❌'}  {time.time() - t0:.0f}s", flush=True)
    if not ok:
        print((r.stdout or "")[-500:], (r.stderr or "")[-500:], flush=True)
    return ok


def main():
    ap = argparse.ArgumentParser(description="L2 时段采样器")
    ap.add_argument("--every-min", type=float, default=30.0)
    ap.add_argument("--until-hour", type=int, default=20,
                    help="采样到该 UTC 小时结束 (默认 20 = 美股收盘)")
    ap.add_argument("--max-samples", type=int, default=0, help="0=不限")
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()

    print("=" * 80)
    print("凛冬堡 · L2 时段采样 (只读, 用于验证 深度∝成交额 假设)")
    print("=" * 80)
    print(f"  输出: {OUT_DIR}")
    print(f"  间隔 {args.every_min:.0f} 分钟 | 截止 UTC {args.until_hour:02d}:00"
          f" | now={datetime.now(timezone.utc).strftime('%H:%M:%SZ')}")

    n = 0
    while True:
        if args.max_samples and n >= args.max_samples:
            print("  达到 max-samples, 退出", flush=True)
            break
        take_one()
        n += 1
        if args.once:
            break
        now = datetime.now(timezone.utc)
        if now.hour >= args.until_hour:
            print(f"  已到截止小时 ({args.until_hour:02d}Z), 退出", flush=True)
            break
        time.sleep(max(args.every_min * 60, 60))
    print(f"完成: 共 {n} 次采样", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
