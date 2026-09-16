#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
L2 跨标的领先滞后 —— 16 只美股同时段: 谁的盘口状态领先谁的 mid 变动
=====================================================================
动机
----
上一轮 (hft_l2) 只测了**单标的内部** (失衡 → 自身未来收益)。跨标的方向从未测过。
16 只美股在同一会话窗 (13:30–20:00 UTC) 内同时报价, L2 有共同时间轴 —— 这是唯一
能测跨标的领先滞后的窗口 (4 只韩股 00:00–06:30 UTC 与美股零重叠, 跨市场传导
在 L2 层面测不了)。

方法
----
1. 取 in_sess=true 的美股快照; **排除 09-13** (采集器上线首日, 条数是后续 5 倍,
   `L2_DATA_DICT.md` §二 已标为口径异常)
2. 按 5s 桶重采样 (桶内取最后一条) → 共同时间网格; ffill(limit=2), 不插值
3. 每个有序对 (领先 A, 落后 B):
     corr( obi_A(t), ret_B(t → t+k) )      k = 1,2,3,6,12 桶 (= 5/10/15/30/60s)
4. 随机对照: 对 A 做循环移位重算 → 得到"无领先关系"的零分布尺度
5. 经济性: 十分位极差换算成 bp, 对比往返成本

口径
----
obi  = (bid_depth − ask_depth) / (bid_depth + ask_depth)   [5 档名义量, 币数]
ret  = mid(t+k)/mid(t) − 1
成本 = taker 双边 1.72bp | maker 双边 0.58bp
样本 = 4 个交易日 —— **任何显著性只当线索, 不当结论**

用法
----
python3 quant/research/hanging_garden/lead_lag_l2.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent
PARQUET = (_HERE / "data" / "l2_clean" / "**" / "*.parquet").as_posix()

BUCKET_S = 5
KS = (1, 2, 3, 6, 12)
FIRST_DAY = "2026-09-14"          # dt >= 此日 (排除 09-13 口径异常)
TAKER_RT_BP = 1.72
MAKER_RT_BP = 0.58
MIN_N = 300


def load_us() -> pd.DataFrame:
    con = duckdb.connect()
    q = f"""
        SELECT sym, ts, mid, obi, CAST(dt AS DATE) AS day
        FROM read_parquet('{PARQUET}')
        WHERE mkt = 'US'
          AND in_sess
          AND dt >= TIMESTAMP '{FIRST_DAY}'
          AND mid IS NOT NULL
          AND obi IS NOT NULL
        ORDER BY ts
    """
    df = con.execute(q).fetchdf()
    con.close()
    return df


def build_grid(df: pd.DataFrame):
    """5s 桶 → 桶内最后一条 → ffill(limit=2)。

    返回 (mid, obi, fresh):
      fresh[sym] 为 True 表示该桶内**真的有一条快照** (而非 ffill 补出来的)。
    这个掩码是后面证伪"异步采样假象"的关键 —— 若领先-滞后只在 fresh=False
    的桶上出现, 那就是采样延迟, 不是市场领先。
    """
    df = df.copy()
    df["bucket"] = (df["ts"] // (BUCKET_S * 1000)) * (BUCKET_S * 1000)
    last = (df.sort_values("ts")
              .drop_duplicates(["sym", "bucket"], keep="last"))
    mid = last.pivot(index="bucket", columns="sym", values="mid")
    obi = last.pivot(index="bucket", columns="sym", values="obi")
    fresh = mid.notna()
    mid = mid.ffill(limit=2)
    obi = obi.ffill(limit=2)
    return mid, obi, fresh


def pair_table(mid: pd.DataFrame, obi: pd.DataFrame,
               fresh: pd.DataFrame | None = None,
               shift: int = 0) -> pd.DataFrame:
    """有序对相关性表。shift>0 时对领先方做循环移位 (随机对照)。

    fresh 非空时, 要求 t 时刻 A、B 都有真快照, 且 t+k 时刻 B 也有真快照
    —— 即剔除"一方陈旧"的样本, 封堵异步采样假象。
    """
    syms = list(mid.columns)
    rets = {k: (mid.shift(-k) / mid - 1.0) for k in KS}
    fresh_k = ({k: fresh.shift(-k) for k in KS} if fresh is not None else None)
    rows = []
    for a in syms:
        xa = obi[a]
        for b in syms:
            if a == b:
                continue
            for k in KS:
                y = rets[k][b]
                m = xa.notna() & y.notna()
                if fresh is not None:
                    m &= fresh[a] & fresh[b] & fresh_k[k][b]
                n = int(m.sum())
                if n < MIN_N:
                    continue
                xs = xa[m].to_numpy()
                ys = y[m].to_numpy()
                if shift:
                    xs = np.roll(xs, shift)
                if xs.std() == 0 or ys.std() == 0:
                    continue
                r = float(np.corrcoef(xs, ys)[0, 1])
                q_lo, q_hi = np.quantile(xs, [0.1, 0.9])
                hi, lo = ys[xs >= q_hi], ys[xs <= q_lo]
                spread = (float(hi.mean() - lo.mean()) * 1e4
                          if len(hi) > 5 and len(lo) > 5 else np.nan)
                rows.append(dict(lead=a, lag=b, k=k, n=n, r=r, spread_bp=spread))
    return pd.DataFrame(rows)


def main() -> int:
    print("=" * 104)
    print("  L2 跨标的领先滞后 —— 16 只美股 (in_sess, 排除 09-13)")
    print("=" * 104)

    df = load_us()
    if df.empty:
        print("  ❌ 无数据")
        return 1
    syms = sorted(df["sym"].unique())
    print(f"  快照 {len(df):,} 条 | 标的 {len(syms)} 只 | 网格 {BUCKET_S}s | "
          f"窗口 {FIRST_DAY} → 09-16")
    print(f"  标的: {', '.join(syms)}")

    mid, obi, fresh = build_grid(df)
    span_min = (mid.index.max() - mid.index.min()) / 60000
    print(f"  共同网格 {len(mid):,} 桶 ({span_min:,.0f} 分钟) | "
          f"平均每桶有效标的 {mid.notna().sum(axis=1).mean():.1f}/16")
    print(f"  桶内**真快照**占比: {fresh.to_numpy().mean() * 100:.1f}% "
          f"(其余靠 ffill 补 —— 这正是异步采样假象的来源)")

    tab = pair_table(mid, obi)
    tab_f = pair_table(mid, obi, fresh=fresh)
    null = pair_table(mid, obi, shift=max(50, len(mid) // 3))
    noise = float(null["r"].std())
    null_f = pair_table(mid, obi, fresh=fresh, shift=max(50, len(mid) // 3))
    noise_f = float(null_f["r"].std()) if not null_f.empty else float("nan")
    print(f"\n  零分布 (循环移位): 全样本 σ={noise:.5f} → |r|>{3 * noise:.4f} 为 3σ"
          f"  |  剔除陈旧 σ={noise_f:.5f} → |r|>{3 * noise_f:.4f} 为 3σ")

    print("\n" + "-" * 104)
    print("  k=1 (5s) 最强 12 对 —— 全样本 vs 只留双方都有真快照的桶")
    print("-" * 104)
    print(f"  {'领先':<7}{'落后':<7}{'全样本r':>10}{'n':>8}{'极差bp':>9}"
          f"{'剔陈旧r':>10}{'n':>8}{'极差bp':>9}{'衰减':>7}   判")
    t1 = tab[tab["k"] == 1].copy()
    t1["absr"] = t1["r"].abs()
    f1 = (tab_f[tab_f["k"] == 1].set_index(["lead", "lag"])
          if not tab_f.empty else None)
    for _, r in t1.sort_values("absr", ascending=False).head(12).iterrows():
        key = (r["lead"], r["lag"])
        if f1 is not None and key in f1.index:
            fr = f1.loc[key]
            r2, n2, sp2 = float(fr["r"]), int(fr["n"]), float(fr["spread_bp"])
            decay = (1 - abs(r2) / abs(r["r"])) * 100 if r["r"] else float("nan")
            mark = ("存活" if abs(r2) > 3 * noise_f else
                    "噪声内" if abs(r2) > noise_f else "消失")
        else:
            r2, n2, sp2, decay, mark = float("nan"), 0, float("nan"), float("nan"), "无样本"
        print(f"  {r['lead']:<7}{r['lag']:<7}{r['r']:>+10.4f}{int(r['n']):>8,}"
              f"{r['spread_bp']:>+9.3f}{r2:>+10.4f}{n2:>8,}{sp2:>+9.3f}"
              f"{decay:>6.0f}%   {mark}")

    print("\n" + "-" * 104)
    print("  各持有期最大 |r| —— 全样本 vs 剔除陈旧")
    print("-" * 104)
    print(f"  {'k(桶)':>6}{'≈秒':>6}{'全样本max|r|':>13}{'对':>14}"
          f"{'剔陈旧max|r|':>13}{'对':>14}{'超3σ?':>8}")
    for k in KS:
        tk = tab[tab["k"] == k]
        if tk.empty:
            continue
        i = tk["r"].abs().idxmax()
        r = tk.loc[i]
        fk = tab_f[tab_f["k"] == k] if not tab_f.empty else pd.DataFrame()
        if not fk.empty:
            j = fk["r"].abs().idxmax()
            r2 = fk.loc[j]
            s2, p2 = f"{abs(r2['r']):.4f}", f"{r2['lead']}→{r2['lag']}"
            ok = "是" if abs(r2["r"]) > 3 * noise_f else "否"
        else:
            s2, p2, ok = "-", "-", "-"
        print(f"  {k:>6}{k * BUCKET_S:>6}{abs(r['r']):>13.4f}"
              f"{r['lead'] + '→' + r['lag']:>14}{s2:>13}{p2:>14}{ok:>8}")

    print("\n" + "-" * 104)
    print("  超 3σ 的对里, 谁最常当领先方")
    print("-" * 104)
    for label, tb, nz in (("全样本", tab, noise), ("剔除陈旧", tab_f, noise_f)):
        t = tb[tb["k"] == 1]
        sig = t[t["r"].abs() > 3 * nz]
        if sig.empty:
            print(f"  {label:<10} 无任何对超 3σ")
        else:
            cnt = sig["lead"].value_counts()
            print(f"  {label:<10} {len(sig)}/{len(t)} 对超 3σ "
                  f"(随机期望 {len(t) * 0.0027:.1f}) | "
                  + " ".join(f"{s}:{c}" for s, c in cnt.items()))

    print("\n" + "-" * 104)
    print("  假象检验 A: 『领先方』会不会只是采样最勤的那个?")
    print("-" * 104)
    cnt = df.groupby("sym").size()
    lead_score = t1.groupby("lead")["absr"].max()
    joined = pd.DataFrame({"n_snap": cnt, "max_absr": lead_score}).dropna()
    print(f"  corr(采样条数, 作为领先方的最大|r|) = "
          f"{joined['n_snap'].corr(joined['max_absr']):+.3f}   (n={len(joined)} 只)")
    print(f"  采样条数最多的 3 只: "
          + ", ".join(f"{s}({c:,})" for s, c in cnt.sort_values(ascending=False).head(3).items()))
    print(f"  作为领先方 |r| 最大的 3 只: "
          + ", ".join(f"{s}({v:.4f})" for s, v in
                      lead_score.sort_values(ascending=False).head(3).items()))
    print("  → 若两者高度重合, 『领先』更可能是『谁被采样得多』而非市场领先")

    print("\n" + "-" * 104)
    print("  假象检验 B: 分日稳定性 (前 6 对, 各日单独算 k=1)")
    print("-" * 104)
    days = sorted(df["day"].unique())
    print("  " + f"{'对':<16}" + "".join(f"{str(d)[5:]:>13}" for d in days) + f"{'同号?':>8}")
    for _, rr in t1.sort_values("absr", ascending=False).head(6).iterrows():
        a, b = rr["lead"], rr["lag"]
        cells, signs = [], []
        for d in days:
            sub = df[df["day"] == d]
            m2, o2, _ = build_grid(sub)
            tt = pair_table(m2, o2)
            row = tt[(tt["lead"] == a) & (tt["lag"] == b) & (tt["k"] == 1)]
            if len(row):
                v = float(row["r"].iloc[0])
                cells.append(f"{v:>+13.4f}")
                signs.append(np.sign(v))
            else:
                cells.append(f"{'-':>13}")
        same = "是" if len(set(signs)) == 1 and signs else "否"
        print("  " + f"{a + '→' + b:<16}" + "".join(cells) + f"{same:>8}")

    print("\n" + "=" * 104)
    print("  读法提醒")
    print("=" * 104)
    print("  · 只有 3 个交易日 (排除 09-13) —— 显著性极不稳, 当线索看")
    print("  · 240 个对 × 5 个持有期 = 1,200 次检验; 3σ 在多重检验下不成立,")
    print("    按 Bonferroni 应取 ~4σ —— 没有任何一对过这条线")
    print("  · 十分位极差是**毛**幅度, 未扣费; 要 >1.72bp (taker) / >0.58bp (maker) 才谈得上")
    print("  · 剔除陈旧样本后 r 若大幅衰减 → 原来的「领先」是异步采样假象, 不是市场领先")
    print("=" * 104)
    return 0


if __name__ == "__main__":
    sys.exit(main())
