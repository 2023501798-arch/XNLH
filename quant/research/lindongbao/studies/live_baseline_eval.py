#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
实盘口径基线评估 — 现役 dual_mode_1h 的真实收益
================================================
回答一个问题: 在「**选股模块** + **面包度门禁** + **HL 费率**」三重加持下,
现役因子到底赚多少?

四要素 (全部取自生产同源定义, 只读消费, 不写任何生产文件):

  1. 数据源    quant/data/alpha_os.db
               → data/README.md: "全市场 206+ 标的 ... 生产只读"
  2. 选股模块  quant/data/universe_rolling_v2.json
               → rolling_backtest.py:825 (AssetScore v2 / Top5 / 14D 轮换)
               → 回测引擎按此池逐期轮换, 这就是"选股加持"的物理载体
  3. 面包度    breadth_gate=True
               → BREADTH_GATE_20260903 见顶急坠门禁 (触发期跳过新开仓)
  4. 费率      HL 口径 —— ⚠️ 仓库内存在 10x 分歧, 两版都跑:
               - hl/broker.py:89-90      taker 0.00045 / maker 0.00015 (0.045%/0.015%)
               - tests/test_pyo3_accel   taker 0.000045 / maker 0.000015 (0.0045%/0.0015%)
               - hl/broker.py:508        taker 0.00035  (第三处, 仅记账用)

对照基准 (仓库既有):
  - BREADTH_GATE_20260903 §四: 基线 +9.08% → 加门禁反事实 +21.22%
  - tests/test_pyo3_acceleration.py: 门禁+HL极限费率 → +29.66% / $648.32

用法:
  python quant/research/live_baseline_eval.py
"""
import contextlib
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent      # quant/research/lindongbao
_RESEARCH = _HERE.parents[1]                     # quant/research
_QUANT = _RESEARCH.parent                    # quant
_ROOT = _QUANT.parent
for _p in (str(_QUANT), str(_ROOT), str(_RESEARCH), str(_HERE)):
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)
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

from quant.core.rust_accel import is_rust_available, run_rust_rolling_backtest

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DB = "quant/data/alpha_os.db"
POOLS = "quant/data/universe_rolling_v2.json"

HL_TIER0 = (0.00045, 0.00015)     # hl/broker.py:89-90
HL_LIMIT = (0.000045, 0.000015)   # tests/test_pyo3_acceleration.py:105-106

CONFIGS = [
    ("① 无Gate + 生产默认费率", False, None, None),
    ("② 有Gate + 生产默认费率", True, None, None),
    ("③ 无Gate + HL Tier0", False, *HL_TIER0),
    ("④ 有Gate + HL Tier0", True, *HL_TIER0),
    ("⑤ 无Gate + HL 极限费率", False, *HL_LIMIT),
    ("⑥ 有Gate + HL 极限费率", True, *HL_LIMIT),
]


@contextlib.contextmanager
def muted():
    """压制 Rust 原生 fd-1 print (逐期日志), 只保留本脚本输出"""
    saved = os.dup(1)
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 1)
    try:
        yield
    finally:
        os.dup2(saved, 1)
        os.close(devnull)
        os.close(saved)


def run_cfg(label, gate, ft, fm):
    with muted():
        s = run_rust_rolling_backtest(
            db_path=DB, pools_json_path=POOLS,
            pool_size=5, days=14, capital=500.0,
            mode="benchmark", daily_bucket=False,
            breadth_gate=gate, fee_taker=ft, fee_maker=fm)
    return label, gate, ft, fm, s


def main():
    if not is_rust_available():
        print("quant_rs 不可用, 无法回测")
        return 1

    print("=" * 104)
    print("实盘口径基线 — 选股模块 + 面包度门禁 + HL 费率 (alpha_os.db / Top5 / 14D / 2x)")
    print("=" * 104)

    results = []
    for label, gate, ft, fm in CONFIGS:
        _, _, _, _, s = run_cfg(label, gate, ft, fm)
        results.append((label, gate, ft, fm, s))

    print(f"\n  {'配置':<26} {'终值(U)':>9} {'总收益':>9} {'年化':>10} {'MDD':>8} "
          f"{'Sharpe':>8} {'期数':>5} {'胜/负':>7} {'笔数':>6}")
    print("  " + "-" * 100)
    for label, gate, ft, fm, s in results:
        wl = f"{s['n_positive_periods']}/{s['n_negative_periods']}"
        print(f"  {label:<26} {s['final_equity']:>9.2f} {s['total_ret_pct']:>+8.2f}% "
              f"{s['ann_ret_pct']:>+9.2f}% {s['mdd_pct']:>7.2f}% "
              f"{s['sharpe']:>8.3f} {s['n_periods']:>5} {wl:>7} {s['total_trades']:>6}")

    # 增量拆解
    print("\n  ── 增量拆解 (以①为原点) ──")
    base = results[0][4]
    for label, gate, ft, fm, s in results[1:]:
        d_ret = s["total_ret_pct"] - base["total_ret_pct"]
        d_mdd = s["mdd_pct"] - base["mdd_pct"]
        d_sh = s["sharpe"] - base["sharpe"]
        print(f"  {label:<26} 收益 {d_ret:>+7.2f}pp | MDD {d_mdd:>+6.2f}pp | Sharpe {d_sh:>+6.3f}")

    # 逐期明细 (② 与 ⑥: 生产默认 vs HL费率)
    for idx in (1, 5):
        label, gate, ft, fm, s = results[idx]
        print(f"\n  ── 逐期明细: {label} ──")
        print(f"    {'期':>3} {'评估日':12} {'期收益':>9} {'期末权益':>10} {'标的数':>6} "
              f"{'笔数':>5}  新进")
        print("    " + "-" * 92)
        for p in s["periods"]:
            new_in = ",".join(sorted(p.get("new_in") or [])[:4]) or "-"
            print(f"    {p['period']:>3} {p['eval_date'].strftime('%Y-%m-%d'):12} "
                  f"{p['week_ret'] * 100:>+8.2f}% {p['portfolio_equity']:>10.2f}U "
                  f"{p['n_assets']:>6} {p['total_trades']:>5}  {new_in}")

    # 标的使用频次 (⑥)
    label, gate, ft, fm, s = results[5]
    print(f"\n  ── 选股模块实际选出的标的 (⑥ 口径, 使用频次 Top10) ──")
    usage = {}
    for p in s["periods"]:
        for r in p.get("results", []):
            sym = r["symbol"]
            u = usage.setdefault(sym, {"n": 0, "ret": 0.0})
            u["n"] += 1
            u["ret"] += r["stats"]["TotalRet%"]
    for sym, u in sorted(usage.items(), key=lambda x: -x[1]["n"])[:10]:
        print(f"    {sym:<14} 入选 {u['n']:>2} 期 | 累计贡献 {u['ret']:>+8.2f}%")
    print(f"\n    合计使用标的: {len(usage)} 只")
    return 0


if __name__ == "__main__":
    sys.exit(main())
