#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 资金规模 → 现役衰减曲线 (funding_scale_curve)
========================================================
**回答**：本金做大之后，现役该部署多少？什么时候必须停手？

**正确口径（v1 曾错，见下）**：
    现役的净收益随**它自己的部署额**衰减，而不是随总资金：

        净(A) = 毛 5.66 − 摩擦 2.65 − 1.5 × (A / C_inc)
              = 3.00 − 1.5 × (A / C_inc)              [bp/笔]
        A = 现役部署额,  C_inc = 让滑点达 1.5bp 的部署额

    ⇒ 理性操作者会**把 A 封顶**（不会让超容量的资金去跑），剩余资金进底仓。
    ⇒ 总资金 C 只决定**配比**（A/C），不决定现役自身的净收益。

    🔴 v1 错误：让净收益随**总资金 C** 线性衰减到负 ⇒ 组合年化出现 −9.6% 的假象。
       那不是"策略变差"，是"让人拿超过容量的钱硬跑"。

**数据来源**（本目录既有实测）：
    毛 +5.66bp / 摩擦 2.65bp  ← `friction_eval.py`（§二·G 摩擦账）
    滑点斜率 1.5bp @ C_inc    ← `hl_depth_capacity.py` 冲击曲线（书内近似线性）

用法:
  python quant/research/lindongbao/studies/funding_scale_curve.py
  python quant/research/lindongbao/studies/funding_scale_curve.py --c-inc 5000,25000,100000
"""
import argparse
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

GROSS_BP = 5.66
FRICTION_BP = 2.65
SLIP_AT_CINC = 1.5
NET0 = GROSS_BP - FRICTION_BP          # 3.00 bp @ A→0

B_ANNUAL = 0.162                        # 底仓 (核心资产10 · 10 年 · 事前可执行)
B_MDD = 0.230
INC_MDD = 0.065                         # 现役代理 MDD (HL 场地)


def net_bp(a, c_inc):
    """部署额 a 时的每笔净收益 (bp)"""
    return NET0 - SLIP_AT_CINC * (a / c_inc)


def dollar_profit(a, c_inc):
    """相对美元利润 ∝ 部署额 × 净收益 (归一化到 C_inc)"""
    return (a / c_inc) * max(net_bp(a, c_inc), 0.0)


def main():
    ap = argparse.ArgumentParser(description="资金规模 → 现役衰减")
    ap.add_argument("--c-inc", default="5000,25000,100000")
    args = ap.parse_args()
    cincs = [float(x) for x in args.c_inc.split(",") if x.strip()]

    print("=" * 100)
    print("凛冬堡 · 资金规模 → 现役衰减曲线")
    print("=" * 100)
    print(f"  净(A) = {NET0:.2f}bp − {SLIP_AT_CINC}bp × (A / C_inc)   [A = 现役部署额]")
    print("  ⚠️ 唯一未知量是 **C_inc**（待 L2 实测标定）；下面所有**结构性结论与其取值无关**。")

    # ---- 【1】净收益 vs 部署额 ----
    print("\n" + "=" * 100)
    print("【1】现役每笔净收益 vs 自身部署额 (以 C_inc 为单位, 与具体金额无关)")
    print("=" * 100)
    print(f"  {'A / C_inc':>12}{'净收益 bp':>12}{'相对美元利润':>14}{'判定':>14}")
    print("  " + "-" * 54)
    for mult in (0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0):
        a = mult
        nb = net_bp(a, 1.0)
        dp = dollar_profit(a, 1.0)
        tag = ""
        if abs(mult - 1.0) < 1e-9:
            tag = "⭐ 利润最大"
        elif abs(mult - 2.0) < 1e-9:
            tag = "☠️ 归零/停手线"
        elif mult > 2.0:
            tag = "❌ 净亏"
        print(f"  {mult:>12.2f}{nb:>12.2f}{dp:>14.3f}{tag:>14}")

    print("\n" + "=" * 100)
    print("【2】结构性天花板 (与收益假设、样本窗口都无关)")
    print("=" * 100)
    print("  ⭐ **美元利润在 A = C_inc 处最大**（而不是 A 越大越好）:")
    print("       A = C_inc : 净 1.50bp × 1.0  = 1.500")
    print("       A = 2C_inc: 净 0.00bp × 2.0  = 0.000   ← 归零")
    print("       A = 0.5C_inc: 净 2.25bp × 0.5 = 1.125   ← 也没更好")
    print("  ⇒ **现役最优部署额 = C_inc**；超过它，美元利润反而下降。")
    print("  ⇒ **停手线 = 2 × C_inc**（再往上每笔净亏）。")

    # ---- 【3】组合特征 ----
    print("\n" + "=" * 100)
    print("【3】组合特征随资金 C (现役部署额封顶在 C_inc；其余进底仓)")
    print("=" * 100)
    inc_ann = 0.096
    print(f"  ⚠️ 现役年化 +{inc_ann:.1%} 系代理口径 (HL 场地, 7.4 个月, CI 跨 0) —— **仅供看趋势**。")
    print(f"  ⚠️ 底仓年化 +{B_ANNUAL:.1%} / 真MDD −{B_MDD:.1%} (核心资产10, 10 年, 事前可执行)。")
    for ci in cincs:
        print(f"\n  ── C_inc = ${ci:,.0f}  (⇒ 现役最优部署 ${ci:,.0f}，停手线 ${2 * ci:,.0f}) ──")
        print(f"  {'总资金 C':>14}{'现役部署':>12}{'占比':>8}{'现役净bp':>10}"
              f"{'组合年化':>11}{'组合真MDD≈':>13}")
        print("  " + "-" * 70)
        for mult in (1, 2, 5, 10, 50, 100, 1000):
            c = ci * mult
            a = min(c, ci)
            w = a / c
            nb = net_bp(a, ci)
            ia = inc_ann * (nb / NET0)
            comb = w * ia + (1 - w) * B_ANNUAL
            mdd = w * INC_MDD + (1 - w) * B_MDD
            print(f"  {c:>14,.0f}{a:>12,.0f}{w:>8.1%}{nb:>10.2f}"
                  f"{comb:>11.1%}{-mdd:>13.1%}")
    print("\n  ⭐ 组合年化随资金**收敛到底仓的 +16.2%**；alpha 被容量稀释成零头。")
    print("=" * 100)
    return 0


if __name__ == "__main__":
    sys.exit(main())
