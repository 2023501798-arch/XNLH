#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
select_ablation_study.py — 选股层贡献度拆解 + ATR 重排急坠反事实 (ZCode 线方向一)
================================================================================
问题: AssetScore v2 三层 (LongTerm 质量 rank / Recent Health 门禁 / ATR 链式重排)
     各自贡献多少? 特别是 ATR 重排——IC 层研究 (vol_tilt_study) 发现高波动偏好在
     急坠期截面 IC 硬反号 (-0.15~-0.26), 它嵌在生产选股机制里是加分还是减分?

方法: 同引擎同数据 A/B — 生产同源 select_pool_v2 生成变体池 JSON (进程内 cfg
     补丁, 零文件改动), 喂官方 Rust rolling 引擎, 逐期按 regime 归因。

变体:
  V0 全管线 (复刻 — 与官方 universe_rolling_v2.json 对照做忠实性验证)
  V1 关 ATR 重排   (context_pct_diff 20→200, 交换条件永不触发)
  V2 关健康门禁    (进程内包装 _check_recent_health → 恒 PASS)
  V3 纯质量排序    (V1+V2, 只剩 LongTerm L_score)

口径 (全部只读消费, 进程内补丁不落盘):
  - 选择数据: quant/universe/universe.db (rolling_eval/context_features 冻结于 2026-08-26)
  - 回测数据: quant/data/alpha_os.db (1h 至 2026-09-10 11:00 UTC)
  - 评估日网格: 沿用官方 universe_rolling_v2.json 的 keys (Rust 侧再做 14d 贪心间隔过滤)
  - 引擎: run_rust_rolling_backtest(pool_size=5, days=14, capital=500,
          mode='benchmark', breadth_gate=True) — 生产标准口径
  - regime: build_regime_frame(alpha_os.db) 全市场等权日线 ER 口径 (事后标签, 条件归因合法)

阶段: --stage pools (生成 4 变体池 JSON + 忠实性验证)
      --stage report (跑引擎 + regime 归因 + 写报告)
产物: quant/research/_ablation_out/pools_v{0..3}.json + summary_v{0..3}.json
      quant/research/SELECT_ABLATION_STUDY_20260912.md
"""
import argparse
import contextlib
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent            # quant/research/lindongbao
_RESEARCH = _HERE.parent                           # quant/research (公共层)
_QUANT_DIR = _HERE.parents[1]                      # quant
_ROOT = _HERE.parents[2]                           # 工作区根
for p in (str(_ROOT), str(_QUANT_DIR), str(_RESEARCH), str(_HERE)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from quant.universe.rolling_backtest import select_pool_v2
from quant.universe import asset_score_v2 as asv2
from quant.core.rust_accel import is_rust_available, run_rust_rolling_backtest
from regime_factor_lab import build_regime_frame  # 同目录 (2026-09-13 迁移后)

OFFICIAL_POOLS = _QUANT_DIR / "data" / "universe_rolling_v2.json"
ALPHA_DB = str(_QUANT_DIR / "data" / "alpha_os.db")
OUT_DIR = _HERE / "_ablation_out"
REPORT = _HERE / "SELECT_ABLATION_STUDY_20260912.md"

VARIANTS = ["v0", "v1", "v2", "v3"]
V_LABEL = {"v0": "V0 全管线", "v1": "V1 关ATR重排", "v2": "V2 关健康门禁", "v3": "V3 纯质量"}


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


def _jsonable(entry):
    out = {}
    for k, v in entry.items():
        if isinstance(v, (np.floating, np.integer)):
            out[k] = v.item()
        elif isinstance(v, float) and not np.isfinite(v):
            out[k] = 0.0
        else:
            out[k] = v
    return out


@contextlib.contextmanager
def variant_ctx(name):
    """进程内补丁: 按变体切换选股行为, 退出时恢复原状 (零文件改动)"""
    saved_pct = asv2.ASSET_SCORE_V2.get("context_pct_diff")
    saved_health = asv2._check_recent_health

    def fake_health(symbol, eval_date, conn, cfg, vol_percentile_map=None):
        return {"pass": True, "exp_30d": 0.0, "pf_30d": 1.0, "trend": 0.0,
                "reason": "PATCHED_OFF"}

    try:
        if name in ("v1", "v3"):
            asv2.ASSET_SCORE_V2["context_pct_diff"] = 200.0  # 交换条件永不触发
        if name in ("v2", "v3"):
            asv2._check_recent_health = fake_health
        yield
    finally:
        if saved_pct is not None:
            asv2.ASSET_SCORE_V2["context_pct_diff"] = saved_pct
        asv2._check_recent_health = saved_health


def gen_pools(grid):
    """{variant: {ed_str: pool_list}}"""
    pools = {}
    for name in VARIANTS:
        cur = {}
        with variant_ctx(name):
            for ed in grid:
                pool = select_pool_v2(ed, None, pool_size=5, min_evals=2)
                cur[ed] = [_jsonable(e) for e in pool]
        pools[name] = cur
        n_filled = sum(1 for v in cur.values() if v)
        print(f"  {V_LABEL[name]:<12} 生成完成: {n_filled}/{len(grid)} 期非空池")
    return pools


def fidelity_check(pools_v0, official):
    """V0 复刻 vs 官方池 JSON: 逐期前 5 标的序列对照"""
    ok, bad = 0, []
    for ed in sorted(official.keys()):
        off_syms = [e["symbol"] for e in official.get(ed, [])][:5]
        my_syms = [e["symbol"] for e in pools_v0.get(ed, [])][:5]
        if off_syms == my_syms:
            ok += 1
        else:
            bad.append((ed, off_syms, my_syms))
    return ok, bad


def run_engine(pools_path):
    with muted():
        s = run_rust_rolling_backtest(
            db_path=ALPHA_DB, pools_json_path=str(pools_path),
            pool_size=5, days=14, capital=500.0, mode="benchmark",
            daily_bucket=False, breadth_gate=True)
    return s


def regime_buckets(periods, regime_df):
    """逐期 regime 桶: 含急坠 (窗内任意急坠日) / 否则取主导状态"""
    rows = []
    for p in periods:
        ed = pd.Timestamp(str(p["eval_date"])[:10])
        win = regime_df[(regime_df.index >= ed) & (regime_df.index < ed + pd.Timedelta(days=14))]
        regs = win["regime"].values
        n_crash = int((regs == "单边急跌").sum())
        if n_crash > 0:
            bucket = "含急坠"
        elif len(regs):
            bucket = pd.Series(regs).mode().iloc[0]
        else:
            bucket = "未知"
        rows.append({"eval_date": str(p["eval_date"])[:10], "bucket": bucket,
                     "n_crash": n_crash, "n_days": int(len(regs))})
    return pd.DataFrame(rows)


def stage_pools():
    official = json.loads(OFFICIAL_POOLS.read_text(encoding="utf-8"))
    grid = sorted(official.keys())
    print(f"评估日网格: {len(grid)} 期 ({grid[0]} ~ {grid[-1]}, 官方 JSON keys)")
    OUT_DIR.mkdir(exist_ok=True)
    pools = gen_pools(grid)
    ok, bad = fidelity_check(pools["v0"], official)
    print(f"\n忠实性验证 (V0 复刻 vs 官方 JSON, 前5标的序列): {ok}/{ok + len(bad)} 期一致")
    for ed, off, mine in bad[:8]:
        print(f"  ✗ {ed}\n    官方 {off}\n    复刻 {mine}")
    if len(bad) > 8:
        print(f"  ... 另有 {len(bad) - 8} 期不一致")
    for name in VARIANTS:
        (OUT_DIR / f"pools_{name}.json").write_text(
            json.dumps(pools[name], ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n池 JSON 已落盘: {OUT_DIR}/pools_v{{0..3}}.json")
    return 0


def stage_report():
    if not is_rust_available():
        print("quant_rs 不可用")
        return 1
    official = json.loads(OFFICIAL_POOLS.read_text(encoding="utf-8"))
    pools_v0 = json.loads((OUT_DIR / "pools_v0.json").read_text(encoding="utf-8"))
    ok, bad = fidelity_check(pools_v0, official)
    print(f"忠实性验证 (V0 复刻 vs 官方池 JSON): {ok}/{ok + len(bad)} 期一致")
    summaries, periods_map = {}, {}
    for name in VARIANTS:
        s = run_engine(OUT_DIR / f"pools_{name}.json")
        summaries[name] = {k: s[k] for k in ("final_equity", "total_ret_pct", "mdd_pct",
                                             "sharpe", "n_periods", "total_trades")}
        periods_map[name] = {str(p["eval_date"])[:10]: p for p in s["periods"]}
        (OUT_DIR / f"summary_{name}.json").write_text(
            json.dumps({"summary": summaries[name],
                        "periods": [{"eval_date": str(p["eval_date"])[:10],
                                     "week_ret": p["week_ret"],
                                     "n_assets": p["n_assets"],
                                     "total_trades": p["total_trades"]}
                                    for p in s["periods"]]},
                       ensure_ascii=False, indent=1), encoding="utf-8")

    regime_df = build_regime_frame(ALPHA_DB, 2000)
    base_name = "v0"
    ed_list = sorted(periods_map[base_name].keys())
    bk = regime_buckets([periods_map[base_name][ed] for ed in ed_list], regime_df)

    # ── 引擎级汇总表 ──
    print("\n" + "=" * 100)
    print("【一】引擎级汇总 (同引擎同数据, breadth_gate=ON, Top5 / 14D / $500 / 2x)")
    print("=" * 100)
    print(f"  {'变体':<14} {'终值(U)':>9} {'总收益':>9} {'MDD':>8} {'Sharpe':>8} {'期数':>5} {'笔数':>6}")
    for name in VARIANTS:
        s = summaries[name]
        print(f"  {V_LABEL[name]:<14} {s['final_equity']:>9.2f} {s['total_ret_pct']:>+8.2f}% "
              f"{s['mdd_pct']:>7.2f}% {s['sharpe']:>8.3f} {s['n_periods']:>5} {s['total_trades']:>6}")

    # ── 逐期差值 ──
    print("\n" + "=" * 100)
    print("【二】逐期差值 (变体 − V0, week_ret 差 ×1e4 = bp/期)")
    print("=" * 100)
    print(f"  {'评估日':<12} {'桶':<8} {'急坠日':>5} " +
          " ".join(f"{V_LABEL[v]:>13}" for v in VARIANTS) +
          f" {'V1−V0':>9} {'V3−V0':>9}")
    diff_rows = []
    for ed in ed_list:
        rets = {v: periods_map[v][ed]["week_ret"] * 1e4 for v in VARIANTS}
        row = bk[bk["eval_date"] == ed].iloc[0]
        d1 = rets["v1"] - rets["v0"]
        d3 = rets["v3"] - rets["v0"]
        diff_rows.append({**row.to_dict(), **{f"ret_{v}": rets[v] for v in VARIANTS},
                          "d1": d1, "d3": d3})
        print(f"  {ed:<12} {row['bucket']:<8} {row['n_crash']:>5} " +
              " ".join(f"{rets[v]:>+13.1f}" for v in VARIANTS) +
              f" {d1:>+9.1f} {d3:>+9.1f}")

    df = pd.DataFrame(diff_rows)
    print("\n" + "=" * 100)
    print("【三】桶归因 (期均差值 bp, 变体 − V0)")
    print("=" * 100)
    print(f"  {'桶':<10} {'期数':>4} " +
          " ".join(f"{c:>16}" for c in ["V1−V0 期均", "V1更优期", "V3−V0 期均", "V3更优期"]))
    agg_lines = []
    for bucket, g in df.groupby("bucket"):
        line = (f"  {bucket:<10} {len(g):>4} "
                f"{g['d1'].mean():>+16.1f} {int((g['d1'] > 0).sum()):>10}/{len(g)} "
                f"{g['d3'].mean():>+16.1f} {int((g['d3'] > 0).sum()):>10}/{len(g)}")
        print(line)
        agg_lines.append((bucket, len(g), g["d1"].mean(), int((g["d1"] > 0).sum()),
                          g["d3"].mean(), int((g["d3"] > 0).sum())))
    crash = df[df["bucket"] == "含急坠"]
    if len(crash):
        print(f"\n  ★ 急坠反事实: 含急坠 {len(crash)} 期中, 关 ATR 重排 (V1) 期均 "
              f"{crash['d1'].mean():+.1f} bp, 更优 {int((crash['d1'] > 0).sum())}/{len(crash)} 期")

    # ── 报告 ──
    lines = [
        "# XNLH 选股层消融与 ATR 重排急坠反事实报告 (ZCode 线方向一)", "",
        "- **脚本**: `quant/research/select_ablation_study.py`",
        "- **命令**: `python quant/research/select_ablation_study.py --stage pools` 然后 `--stage report`",
        "- **选择数据**: `quant/universe/universe.db` (rolling_eval/context_features 冻结于 2026-08-26)",
        "- **回测数据**: `quant/data/alpha_os.db` (1h, 截止 2026-09-10 11:00 UTC)",
        "- **评估网格**: 官方 `universe_rolling_v2.json` keys (生成于 09-07)",
        "- **引擎**: Rust PyO3 rolling, Top5 / 14D / $500 / 2x / breadth_gate=ON (生产标准口径)",
        "- **补丁方式**: 进程内 cfg 补丁 (context_pct_diff / _check_recent_health), 零文件改动",
        "- **变体**: V0 全管线 | V1 关ATR重排 (pct_diff 20→200) | V2 关健康门禁 | V3 纯质量排序",
        "- **研究边界**: 只读沙盒研究, 不构成生产变更指令 (Do-not-change 适用)", "",
        "## 一、忠实性验证", "",
        f"- V0 复刻 vs 官方池 JSON (前5标的序列): **{ok}/{ok + len(bad)} 期一致**"
        f"{' (数据态冻结于 08-26 vs 官方文件 09-07, 晚期差异属预期)' if bad else ''}",
        "", "## 二、引擎级汇总", "",
        "| 变体 | 终值(U) | 总收益 | MDD | Sharpe | 期数 | 笔数 |",
        "|:---|---:|---:|---:|---:|---:|---:|",
    ]
    for name in VARIANTS:
        s = summaries[name]
        lines.append(f"| {V_LABEL[name]} | {s['final_equity']:.2f} | {s['total_ret_pct']:+.2f}% | "
                     f"{s['mdd_pct']:.2f}% | {s['sharpe']:.3f} | {s['n_periods']} | {s['total_trades']} |")
    lines += ["", "## 三、桶归因 (期均差值 bp, 变体 − V0)", "",
              "| 桶 | 期数 | V1−V0 期均 | V1 更优 | V3−V0 期均 | V3 更优 |",
              "|:---|---:|---:|:---:|---:|:---:|"]
    for bucket, n, m1, w1, m3, w3 in agg_lines:
        lines.append(f"| {bucket} | {n} | {m1:+.1f} | {w1}/{n} | {m3:+.1f} | {w3}/{n} |")
    if len(crash):
        lines += ["", f"**★ 急坠反事实**: 含急坠 {len(crash)} 期中, V1 (关 ATR 重排) 期均 "
                  f"{crash['d1'].mean():+.1f} bp, 更优 {int((crash['d1'] > 0).sum())}/{len(crash)} 期; "
                  f"V3 期均 {crash['d3'].mean():+.1f} bp, 更优 {int((crash['d3'] > 0).sum())}/{len(crash)} 期。"]
    lines += ["", "## 四、逐期明细 (week_ret, bp)", "",
              "| 评估日 | 桶 | 急坠日 | " + " | ".join(V_LABEL[v] for v in VARIANTS) + " | V1−V0 | V3−V0 |",
              "|:---|:---|---:|" + "---:|" * 6]
    for r in diff_rows:
        lines.append(f"| {r['eval_date']} | {r['bucket']} | {r['n_crash']} | " +
                     " | ".join(f"{r[f'ret_{v}']:+.1f}" for v in VARIANTS) +
                     f" | {r['d1']:+.1f} | {r['d3']:+.1f} |")
    lines += ["", "## 五、边界与注意", "",
              "- 同引擎同数据内部 A/B, 相对比较有效; **不冒充官方基准数字** (09-06 起满池准入后与 +9.07% 不逐位可比)。",
              "- 选择库 universe.db 冻结于 08-26 → 评估日 09-01+ 的池由同一冻结评估史推导, 四变体同数据态, 内部一致。",
              "- regime 标签事后计算 (条件归因合法), 实盘接入需无前视判定器。",
              "- 单期样本少 (n≈10~12), 桶归因结论以方向性证据为度。", ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n📄 报告已导出: {REPORT}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["pools", "report"], required=True)
    args = ap.parse_args()
    return stage_pools() if args.stage == "pools" else stage_report()


if __name__ == "__main__":
    sys.exit(main())
