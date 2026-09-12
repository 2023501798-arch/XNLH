#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""batch_eval.py — 批量驱动 standby_eval, 对多个候选因子跑同一套评估

动机: wsl.exe 内联 bash -c 循环会丢引号/提前展开 $var (2026-09-12 实测),
     故按脚本文件模式在沙盒内驱动, 只读消费 standby_eval.py stdout。

用法: python quant/research/lindongbao/batch_eval.py
"""
import os
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
FACTORS = ["vol_breakout_20", "reversal_12h", "rsi_14", "range_pos_24", "ret_z_24"]


def extract(lines):
    keep, n = [], len(lines)
    try:
        s = next(k for k, l in enumerate(lines) if "【1】" in l)
        e = next(k for k, l in enumerate(lines) if "【4】" in l)
        keep += lines[s:e]
    except StopIteration:
        pass
    for k, l in enumerate(lines):
        if "稳健性汇总" in l:
            keep += lines[k:k + 5]
            break
    for l in lines:
        if ("叠加 vs 现役" in l or "Gate ON  (实盘现役停手)" in l
                or "备用因子: 日均" in l or "② vs 现状" in l or "③ vs 现状" in l):
            keep.append(l)
    return keep


def main():
    for f in FACTORS:
        print("#" * 100)
        print(f"### FACTOR: {f}")
        r = subprocess.run(
            [sys.executable, os.path.join(HERE, "standby_eval.py"), "--factor", f],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            cwd=os.path.dirname(os.path.dirname(HERE)))  # 项目根
        if r.returncode != 0:
            print(f"  RETURN CODE: {r.returncode}")
            print("  STDOUT tail:", r.stdout[-1500:])
            print("  STDERR tail:", r.stderr[-1500:])
            continue
        for l in extract(r.stdout.splitlines()):
            print(l)
    print("#" * 100)


if __name__ == "__main__":
    main()
