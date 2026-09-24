#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""XNLH 因子真伪扫描 (中间价检验)
====================================
对因子库中每个因子, 分别用 close 价与中间价 mid=(high+low)/2 评估。
- IC 保留率 = mid_IC / close_IC
- 通过标准: 保留率 >= 阈值 AND mid 下 LS 净收益 > 0

用途: 剔除"预测力来自报价跳动 (bid-ask bounce)"的伪因子。

用法:
  python auth_scan.py --min-keep 0.7
  python auth_scan.py --min-keep 0.7 --report ../reports/factor_auth_scan.md
"""
import argparse
import sys
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from factor_miner import (
    FACTOR_REGISTRY, load_universe, load_ohlcv, evaluate_factor,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

_QUANT_DIR = Path(__file__).resolve().parents[3]  # lindongbao → research → quant
# ── research 结构层垫片 (2026-09-21 分层搬迁注入): 跨目录兄弟模块裸名可解析 ──
import pathlib as _pl
_RSEARCH = _pl.Path(__file__).resolve().parent
while _RSEARCH.name != "research" and _RSEARCH != _RSEARCH.parent:
    _RSEARCH = _RSEARCH.parent
for _sub in ("", "lindongbao", "hanging_garden", "lindongbao/tools", "lindongbao/studies",
             "hanging_garden/tools", "hanging_garden/studies"):
    _cand = (_RSEARCH / _sub) if _sub else _RSEARCH
    _sp = str(_cand)
    if _cand.is_dir() and _sp not in sys.path:
        sys.path.insert(0, _sp)
# ── 垫片结束 ──
DATA_DIR = _QUANT_DIR / "data"
HL_DB = DATA_DIR / "hyperliquid_1h.db"


def to_mid_price(data: Dict[str, pd.DataFrame]) -> Dict[str, pd.DataFrame]:
    """生成中间价数据集: close -> (high+low)/2"""
    out = {}
    for sym, df in data.items():
        d2 = df.copy()
        d2["close"] = (df["high"] + df["low"]) / 2.0
        out[sym] = d2
    return out


def scan(data, data_mid, h: int, min_cross: int = 5) -> pd.DataFrame:
    rows = []
    total = len(FACTOR_REGISTRY)
    for i, (name, (func, params)) in enumerate(FACTOR_REGISTRY.items(), 1):
        rc = evaluate_factor(name, func, params, data, [h], min_cross)
        rm = evaluate_factor(name, func, params, data_mid, [h], min_cross)
        if not rc or not rm:
            continue
        ic_c, ic_m = rc["cs_ic"], rm["cs_ic"]
        keep = ic_m / ic_c if abs(ic_c) > 1e-9 else np.nan
        rows.append({
            "factor": name,
            "ic_close": ic_c, "ic_mid": ic_m, "keep": keep,
            "t_close": rc["cs_t"], "t_mid": rm["cs_t"],
            "ls_close": rc["ls_ret"], "ls_mid": rm["ls_ret"],
            "turn": rc["ls_turn"],
        })
        if i % 40 == 0:
            print(f"    ... {i}/{total}")
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(description="因子真伪扫描 (中间价检验)")
    ap.add_argument("--horizon", type=int, default=3, help="前向周期 (主 h=3)")
    ap.add_argument("--min-keep", type=float, default=0.7,
                    help="IC 保留率阈值 (mid_IC/close_IC)")
    ap.add_argument("--min-cross", type=int, default=5)
    ap.add_argument("--report", type=str, default=None)
    args = ap.parse_args()

    print("🔬 XNLH 因子真伪扫描 (close vs 中间价)")
    print(f"  数据源: {HL_DB}")
    print(f"  前向周期: h={args.horizon}")
    print(f"  通过标准: IC保留率>={args.min_keep} 且 mid下LS净>0")

    data = {}
    for sym in load_universe():
        df = load_ohlcv(sym)
        if not df.empty:
            data[sym] = df
    print(f"  有效标的: {len(data)} 只\n")
    data_mid = to_mid_price(data)

    print(f"  扫描 {len(FACTOR_REGISTRY)} 个因子 (每个评估两遍) ...")
    df = scan(data, data_mid, args.horizon, args.min_cross)
    if df.empty:
        print("❌ 无结果")
        sys.exit(1)

    df["abs_ic"] = df["ic_close"].abs()
    df["pass"] = (df["keep"] >= args.min_keep) & (df["ls_mid"] > 0)
    df = df.sort_values("abs_ic", ascending=False).reset_index(drop=True)

    passed = df[df["pass"]]
    # 显著但未通过 (伪因子)
    sig = df[df["abs_ic"] >= 0.005]
    fake = sig[~sig["pass"]]

    print(f"\n{'='*96}")
    print(f"✅ 通过真伪检验的因子 ({len(passed)} 个)")
    print(f"{'='*96}")
    print(f"  {'因子':<20} {'close_IC':>10} {'mid_IC':>10} {'保留':>7} "
          f"{'t_mid':>7} {'close_LS':>10} {'mid_LS':>10} {'换手':>7}")
    print("  " + "-" * 90)
    for _, r in passed.iterrows():
        print(f"  {r['factor']:<20} {r['ic_close']:>+10.4f} {r['ic_mid']:>+10.4f} "
              f"{r['keep']:>6.0%} {r['t_mid']:>+7.1f} {r['ls_close']:>+10.5f} "
              f"{r['ls_mid']:>+10.5f} {r['turn']:>7.3f}")

    print(f"\n{'='*96}")
    print(f"❌ 被判定为伪因子 (|close_IC|>=0.005 但未通过, 共 {len(fake)} 个, 显示前25)")
    print(f"{'='*96}")
    print(f"  {'因子':<20} {'close_IC':>10} {'mid_IC':>10} {'保留':>7} "
          f"{'close_LS':>10} {'mid_LS':>10}")
    print("  " + "-" * 76)
    for _, r in fake.head(25).iterrows():
        print(f"  {r['factor']:<20} {r['ic_close']:>+10.4f} {r['ic_mid']:>+10.4f} "
              f"{r['keep']:>6.0%} {r['ls_close']:>+10.5f} {r['ls_mid']:>+10.5f}")

    if args.report:
        p = Path(args.report)
        p.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            "# XNLH 因子真伪扫描报告 (中间价检验)",
            "",
            f"- **前向周期**: `h={args.horizon}`",
            f"- **通过标准**: IC 保留率 >= `{args.min_keep}` 且 mid 下 LS 净收益 > 0",
            f"- **因子总数**: `{len(df)}`",
            f"- **通过**: `{len(passed)}` 个",
            "",
            "## 通过真伪检验的因子",
            "",
            "| 因子 | close_IC | mid_IC | IC保留 | t_mid | close_LS净 | mid_LS净 | 换手 |",
            "|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|",
        ]
        for _, r in passed.iterrows():
            lines.append(
                f"| `{r['factor']}` | `{r['ic_close']:+.4f}` | `{r['ic_mid']:+.4f}` | "
                f"`{r['keep']:.0%}` | `{r['t_mid']:+.1f}` | `{r['ls_close']:+.5f}` | "
                f"`{r['ls_mid']:+.5f}` | `{r['turn']:.3f}` |")
        lines += ["", "## 伪因子 (close 显著但未通过)", "",
                  "| 因子 | close_IC | mid_IC | IC保留 | close_LS净 | mid_LS净 |",
                  "|:---|:---:|:---:|:---:|:---:|:---:|"]
        for _, r in fake.iterrows():
            lines.append(
                f"| `{r['factor']}` | `{r['ic_close']:+.4f}` | `{r['ic_mid']:+.4f}` | "
                f"`{r['keep']:.0%}` | `{r['ls_close']:+.5f}` | `{r['ls_mid']:+.5f}` |")
        p.write_text("\n".join(lines), encoding="utf-8")
        print(f"\n📄 报告已导出: {p}")


if __name__ == "__main__":
    main()