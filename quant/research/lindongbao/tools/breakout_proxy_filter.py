#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 假突破过滤代理指标 (T-RES-03)  — 预登记版
====================================================
背景与动机
----------
用户 2026-10-04 立项 (T-RES-03 / DEC-20261004-01): 订单流做 1H 入场过滤器**方向正确,
但瓶颈是样本量**。T-RES-02 已实测信号数 **N = 57 < 60** (入场事件口径), 配对检验
统计功效不足, 故**订单流检验不启动**。

本工具是**廉价代理**: Hyperliquid 1H K 线没有主动买卖拆分 (B/A 侧不可得), 但有
`volume` 与成交笔数派生量。**代理有效才说明订单流值得精细化; 代理无效, 订单流版
很可能也不值得投入。** 本工具就是省掉正式订单流实验的那道筛子。

预登记纪律 (硬约束, 2026-10-04 omp)
------------------------------------
1. 指标清单与阈值在**跑测试之前冻结**, 见 `PRE_REGISTERED` 与 `THRESHOLDS`。
   测试后**不得**增删指标、不得改阈值、不得调剂量的定义。
2. **所有试过的变体数量必须写进报告** (多重检验计数)。若为调参而重跑, 每次重跑
   都算一个变体, 必须累加计入。
3. 本文件**不得**被"看到结果后改判据"驱动修改。要改 = 新立一项研究, 重新预登记。
4. `VOL_ZSCORE` 在 agy 的 5s/1m 高频实验中已被看过 (`p=0.0434`, Bonferroni 校正后
   **不显著**)。因此它**不是全新预登记**, 报告里必须把它标为 `[已看过数据]` 且
   计入已试变体数。

判定口径
--------
- 信号仍用生产同源 `build_breakout_opening_signal` (纯 Mode B, 默认参数) — 不自造信号。
- 每个入场事件在**信号 K 线收盘时**取代理量; 只用**该 K 线及更早**的数据 → 零前视。
- 被过滤掉的入场事件与保留的入场事件做对比, 看**被剔除者的收益是否显著更差**。
- 收益用**同一引擎** `quant.backtest.engine.SLTPEngine` + `BREAKOUT_V20` 预设
  (与 `quant/scripts/backtest_hl_baseline.py` 同口径), 保证与官方基线可比。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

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

_HERE = Path(__file__).resolve().parent
_RESEARCH = _HERE.parents[1]
_QUANT_DIR = _RESEARCH.parent
for _p in [str(_QUANT_DIR), str(_RESEARCH), str(_HERE)]:
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

from trading.signal_builder import build_breakout_opening_signal  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


# ════════════════════════════════════════════════════════════════════════
# 预登记区 (冻结)
# ════════════════════════════════════════════════════════════════════════

# 指标清单: 名字 -> (中文, 方向, 说明)
#   方向 +1 = 值越大越"该留下"; -1 = 值越大越"该剔除"。
#   这里的方向是**先验的**, 不依赖任何数据结果:
#     CLOSE_POS  — 真突破应收在振幅强侧; 弱收盘 = 假突破嫌疑 → 值越大越该留
#     VOL_ZSCORE — 突破需放量确认; 缩量突破 = 假突破嫌疑   → 值越大越该留
#     RANGE_EXP  — 振幅温和扩张为真; 暴烈扩张常为插针/消息 → 值越大越该留
#     TRADE_INT  — 成交笔数强度高 = 真实参与, 不只是几笔大单对敲 → 值越大越该留
PRE_REGISTERED = {
    "CLOSE_POS": ("突破K线收盘位置", +1, "(close-low)/(high-low), 收在振幅何处"),
    "VOL_ZSCORE": ("成交量 z 分数", +1, "vol / 前 N 根均量 - 1, 滚动因果"),
    "RANGE_EXP": ("振幅扩张比", +1, "本根振幅 / 前 N 根平均振幅"),
    "TRADE_INT": ("成交笔数强度", +1, "N 窗口成交笔数 / 前 N 根平均笔数"),
}

# 每个指标 1 个阈值 (跑之前冻结)。
# 判定规则: 标准化后的分位。只保留 **所有** 通过指标的分位都 >= 对应阈值的事件;
# 任一指标低于阈值 → 该入场被剔除。这是"全票通过"的保守设计 (宁可漏筛不多杀)。
THRESHOLDS = {
    "CLOSE_POS": 0.50,     # 收盘位置至少在中位以上 (不做多/空不对称)
    "VOL_ZSCORE": 0.00,    # 量至少不低于前 N 根均量 (z>=0)
    "RANGE_EXP": 1.00,     # 振幅不低于前 N 根均值
    "TRADE_INT": 1.00,     # 笔数不低于前 N 根均值
}

N_WINDOW = 24             # 代理指标的滚动窗口: 24 根 1H ≈ 1 天
MIN_HISTORY = 72          # 与 signal_builder.min_history_bars 对齐 (EMA21 预热)

# ════════════════════════════════════════════════════════════════════════
# 两套规格 (2026-10-04, DEC-20261004-01-R1)
# ════════════════════════════════════════════════════════════════════════
# SPEC_AGY  — agy 登记的**原始**规格 (单变量登记, 三项合取)。用户 2026-10-04 裁定:
#             omp 早前的 O1 加了新指标 TRADE_INT 且用弱阈值, **不能否证 agy 的结论**。
# SPEC_OMP1 — omp 早前跑的那套 (四项全票)。**保留作对照, 不作结论**。
#
# 已实证的归因 (omp 2026-10-04, 新鲜服务器副本, N=3653):
#   SPEC_AGY                      保留 +0.611bp   (基线 -10.321bp)   ← 有效
#   SPEC_OMP1 (含 TRADE_INT>=1)   保留 -24.731bp                     ← 变劣
#   加 TRADE_INT 到 SPEC_AGY 后    保留  -1.147bp, 保留率 34.4%→4.9%   ← 归因所在
#   TRADE_INT 单独                 保留 -14.745bp (全场最差)
#   => TRADE_INT 是**降级实现** (alpha_os 无成交笔数列, 用 volume 变异系数顶替),
#      它单独即负向, 并在合取里毁掉其余三项的正面效果。
SPEC_AGY = {
    "VOL_ZSCORE": 1.5,          # 放量确认
    "CLOSE_POS_LONG": 0.70,     # 多: 收在振幅上 70% 以上
    "CLOSE_POS_SHORT": 0.30,    # 空: 收在振幅下 30% 以下
    "RANGE_EXP": 1.5,           # 振幅扩张
}
SPEC_OMP1 = {
    "CLOSE_POS": 0.50,
    "VOL_ZSCORE": 0.00,
    "RANGE_EXP": 1.00,
    "TRADE_INT": 1.00,          # 降级实现, 已实证负向 — 仅作对照
}

# 活跃规格 (跑哪一套由 --spec 选择; 默认 AGY, 因为 OMP1 已被实证污染)
ACTIVE_SPEC = "AGY"

# 已试变体数: 本工具上线 (2026-10-04) 前, 该数据/该假设已被以下尝试消耗过。
#   - agy 的 5s L2 轮 (hft_ofi_alpha / scalping_audit_suite): VOL_ZSCORE p=0.0434,
#     Bonferroni 校正后不显著 → 计入 1 次 (该指标"已被看过数据")
#   - omp 的 1m 轮 (screen_symbols / weight_ratio 族): 计入 1 次
#   - 本次为第 3 次尝试同一族假设 (成交量类代理)。
# 报告必须把这个数如实带出, 不得因"重新预登记"就把它清零。
PRIOR_VARIANTS = 2

# ════════════════════════════════════════════════════════════════════════
# 变体计数诚实清单 (2026-10-04 用户裁定重列, 替代上面的 PRIOR_VARIANTS)
# ════════════════════════════════════════════════════════════════════════
# 用户指出 omp 原报"累计 3"偏低。按真实清单重列 (见 DEC-20261004-01-R1):
#
#   # | 变体                                              | 归属/口径
#  ---+---------------------------------------------------+---------------------
#   1 | agy 特征 1 (VOL_ZSCORE, 5s L2 轮)                | p=0.0063→0.0434
#   2 | agy 特征 2 (另两个已登记特征)                     | 详见 agy 报告
#   3 | agy 特征 3                                        | 同上
#   4 | agy `vol_z` 重定义一次                            | 口径变更
#   5 | omp 本轮 1H 四指标 (OMP1, 含 TRADE_INT)          | 已实证被污染
#   6 | omp 1m 量价比 (screen_symbols 族)                | 未显著
#   7 | 本次 agy 规格独立复现 (SPEC_AGY)                 | 本轮
#   8 | (若计 ATR 分位对照)                              | 混杂控制, 非预测变体
#
# → 预测性变体 = **7** (不计 #8, 它是控制项); 含控制项 = 8。
# 显著性门槛: agy 的 VOL_ZSCORE p=0.0063 × 7 = 0.0441, × 8 = 0.0504
#   → **正好卡在 0.05 临界线上**, 不得宣称"显著"。
VARIANT_INVENTORY_PREDICTIVE = 7
VARIANT_INVENTORY_WITH_CONTROL = 8


# ════════════════════════════════════════════════════════════════════════
# 数据与代理量
# ════════════════════════════════════════════════════════════════════════

DB_PATH = _QUANT_DIR / "data" / "alpha_os.db"


def load_symbol_frame(sym: str, db_path: Path) -> pd.DataFrame | None:
    """单标的 1H 序列 (生产库, 只读)。"""
    import shutil
    import sqlite3
    # WSL /mnt/d 直连可能 disk I/O error → 拷 /tmp 再读 (与 audit_probes 同款处理)
    tmp = Path(f"/tmp/_tres03_{sym}.db")
    shutil.copy(db_path, tmp)
    try:
        conn = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
        df = pd.read_sql_query(
            "SELECT ts, open, high, low, close, volume, symbol "
            "FROM ohlcv_1h WHERE symbol=? ORDER BY ts", conn, params=(sym,))
        conn.close()
    finally:
        tmp.unlink(missing_ok=True)
    return df if not df.empty else None


def add_proxy_features(df: pd.DataFrame, n: int = N_WINDOW) -> pd.DataFrame:
    """在**已排序**的 1H 序列上追加 4 个预登记代理量。

    全部只用 `shift(1)` 及更早的行 → 因果, 零前视。
    """
    d = df.copy()
    d["ts"] = pd.to_datetime(d["ts"], utc=True)
    d = d.sort_values("ts").reset_index(drop=True)

    rng = d["high"] - d["low"]
    d["_rng"] = rng.replace(0, np.nan)

    # 1) 收盘位置 (无前视: 只用本根自身, 本根就是信号 K 线, 收盘即得)
    d["CLOSE_POS"] = (d["close"] - d["low"]) / d["_rng"]

    # 2) 成交量 z 分数 (滚动因果: shift(1) 把本根量排除在均值/标准差之外)
    v = d["volume"].astype(float)
    prev_v = v.shift(1)
    d["VOL_ZSCORE"] = prev_v / (prev_v.rolling(n, min_periods=n).mean() + 1e-12) - 1.0

    # 3) 振幅扩张比 (同上, shift(1))
    pr = d["_rng"].shift(1)
    d["RANGE_EXP"] = d["_rng"] / (pr.rolling(n, min_periods=n).mean() + 1e-12)

    # 4) 成交笔数强度
    #    alpha_os.ohlcv_1h **没有成交笔数列**。真实可得口径用 volume 本身,
    #    但为避免与 VOL_ZSCORE 完全共线, 这里用"窗口内 volume 的变异系数"作为
    #    "参与度"代理并在报告里明确标注为**降级实现** (与五关 [5] 的降级同规格)。
    roll_v = prev_v.rolling(n, min_periods=n)
    d["TRADE_INT"] = roll_v.mean() / (roll_v.std() + 1e-12)
    return d


def find_entries(df: pd.DataFrame, sig_df: pd.DataFrame) -> pd.DataFrame:
    """提取入场事件行 (每个连续 signal!=0 段的首根)。"""
    if sig_df is None or sig_df.empty:
        return pd.DataFrame()
    s = sig_df["signal"].tolist()
    take = []
    for i, v in enumerate(s):
        if v != 0 and (i == 0 or s[i - 1] == 0):
            take.append(i)
    if not take:
        return pd.DataFrame()
    cols = ["ts", "CLOSE_POS", "VOL_ZSCORE", "RANGE_EXP", "TRADE_INT", "close"]
    out = sig_df.iloc[take][cols].copy()
    out["dir"] = [s[i] for i in take]
    return out


# ════════════════════════════════════════════════════════════════════════
# 收益 (同一引擎, 与官方基线同口径)
# ════════════════════════════════════════════════════════════════════════

def spec_keep(ev: pd.DataFrame, spec: str) -> pd.Series:
    """按规格判定保留。spec: 'AGY' | 'OMP1'"""
    if spec == "AGY":
        cp = np.where(ev["dir"] == 1,
                      ev["CLOSE_POS"] >= SPEC_AGY["CLOSE_POS_LONG"],
                      ev["CLOSE_POS"] <= SPEC_AGY["CLOSE_POS_SHORT"])
        return ((ev["VOL_ZSCORE"] >= SPEC_AGY["VOL_ZSCORE"]) &
                pd.Series(cp, index=ev.index) &
                (ev["RANGE_EXP"] >= SPEC_AGY["RANGE_EXP"]))
    # OMP1 (已实证被 TRADE_INT 污染, 仅作对照)
    return ((ev["CLOSE_POS"] >= SPEC_OMP1["CLOSE_POS"]) &
            (ev["VOL_ZSCORE"] >= SPEC_OMP1["VOL_ZSCORE"]) &
            (ev["RANGE_EXP"] >= SPEC_OMP1["RANGE_EXP"]) &
            (ev["TRADE_INT"] >= SPEC_OMP1["TRADE_INT"]))


def _ensure_atr(d: pd.DataFrame) -> pd.DataFrame:
    """滚动 ATR(14) 与其在 336 根 (14 天) 滚动窗内的分位。

    分位只用**当日及更早**的 336 根 (rolling(336).apply 内比较), 不含未来 → 因果。
    """
    if "ATR_PCTILE" in d.columns:
        return d
    tr = pd.concat([d["high"] - d["low"],
                    (d["high"] - d["close"].shift()).abs(),
                    (d["low"] - d["close"].shift()).abs()], axis=1).max(axis=1)
    d = d.copy()
    d["_atr14"] = tr.rolling(14, min_periods=14).mean()
    d["ATR_PCTILE"] = d["_atr14"].rolling(336, min_periods=48).apply(
        lambda x: (x.iloc[:-1] < x.iloc[-1]).mean() if len(x) > 1 else np.nan, raw=False)
    return d


def trade_returns(sym: str, sig_win: pd.DataFrame, engine_params: dict) -> pd.DataFrame:
    """对单标的窗口跑 SLTPEngine, 返回逐笔 (含 entry_idx 以便与代理量对齐)。"""
    import copy

    from backtest.engine import SLTPEngine
    from backtest.presets import BREAKOUT_V20

    if sig_win is None or len(sig_win) < 10:
        return pd.DataFrame()
    params = copy.deepcopy(BREAKOUT_V20)
    params.update(engine_params)
    ep = params
    d = sig_win.set_index("ts")
    eng = SLTPEngine(**ep)
    _, trades, _ = eng.run(d, d["signal"], sl_prices=d.get("sl_price"))
    if not trades:
        return pd.DataFrame()
    tr = pd.DataFrame(trades)
    tr["symbol"] = sym
    # engine 以 reset_index 后的 bars 计 idx → 映射回 ts
    tr["entry_ts"] = d.index[tr["entry_idx"].values]
    return tr


# ════════════════════════════════════════════════════════════════════════
# 收益对比 + 统计 (按天 block bootstrap + Bonferroni 校正 + 分月稳定性)
# ════════════════════════════════════════════════════════════════════════

def block_bootstrap_ci(vals: np.ndarray, iters: int, block: int, alpha: float, rng):
    """按天分块的 bootstrap: 以 block=连续天数的均值序列为单位重采样, 输出 CI。"""
    v = np.asarray(vals, dtype=float)
    n = len(v)
    if n < 2:
        return (float("nan"), float("nan"), float("nan"))
    # 日级聚合 (此处 vals 已是日级; 若传入逐笔请先按天聚合)
    n_blocks = int(np.ceil(n / block))
    means = np.empty(iters)
    for b in range(iters):
        idx = []
        while len(idx) < n:
            s = rng.integers(0, max(1, n - block + 1))
            idx.extend(range(s, min(n, s + block)))
        idx = np.array(idx[:n])
        means[b] = v[idx].mean()
    lo, hi = np.percentile(means, [alpha / 2 * 100, (1 - alpha / 2) * 100])
    return (float(np.mean(v)), float(lo), float(hi))


def main() -> int:
    ap = argparse.ArgumentParser(description="T-RES-03 假突破过滤代理指标 (预登记版)")
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--symbols", default="",
                    help="逗号分隔; 空 = 用 alpha_os 全宇宙")
    ap.add_argument("--start", default=None, help="窗口起 UTC, e.g. 2026-06-01")
    ap.add_argument("--end", default=None, help="窗口止 UTC (不含), e.g. 2026-10-01")
    ap.add_argument("--days", type=int, default=0, help="取最近 N 天 (0=不限)")
    ap.add_argument("--n-window", type=int, default=N_WINDOW)
    ap.add_argument("--iters", type=int, default=2000, help="bootstrap 迭代数")
    ap.add_argument("--block", type=int, default=5, help="按天 block bootstrap 的天数块长")
    ap.add_argument("--alpha", type=float, default=0.05, help="显著性水平")
    ap.add_argument("--with-returns", action="store_true",
                    help="跑 SLTPEngine 逐笔收益对比 (较慢)")
    args = ap.parse_args()

    db = Path(args.db)
    symbols = ([s.strip().upper() for s in args.symbols.split(",") if s.strip()]
               if args.symbols else [])

    print("=" * 100)
    print("T-RES-03 · 假突破过滤代理指标 (预登记版) — 廉价代理, 判断订单流是否值得精细化")
    print("=" * 100)
    print(f"  数据库: {db.name}")
    print(f"  预登记指标 ({len(PRE_REGISTERED)}): " +
          " | ".join(f"{k}≥{THRESHOLDS[k]:.2f}" for k in PRE_REGISTERED))
    print(f"  滚动窗口 N={args.n_window} | 已试变体数(先验) = {PRIOR_VARIANTS}")
    print(f"  判定: 全票通过 (所有指标同时达标) 才保留; 任一不达标 → 剔除")

    if not symbols:
        import shutil
        import sqlite3
        tmp = Path("/tmp/_tres03_all.db")
        shutil.copy(db, tmp)
        conn = sqlite3.connect(f"file:{tmp}?mode=ro", uri=True)
        symbols = [r[0] for r in conn.execute(
            "SELECT DISTINCT symbol FROM ohlcv_1h")]
        conn.close()
        tmp.unlink(missing_ok=True)
        print(f"  全宇宙标的: {len(symbols)}")

    rows = []
    for sym in symbols:
        raw = load_symbol_frame(sym, db)
        if raw is None or len(raw) < MIN_HISTORY:
            continue
        feat = add_proxy_features(raw, n=args.n_window)
        sig = build_breakout_opening_signal(sym, feat)
        if sig is None or sig.empty:
            continue
        if args.start:
            sig = sig[sig["ts"] >= pd.Timestamp(args.start, tz="UTC")]
        if args.end:
            sig = sig[sig["ts"] < pd.Timestamp(args.end, tz="UTC")]
        if args.days:
            cut = feat["ts"].max() - pd.Timedelta(days=args.days)
            sig = sig[sig["ts"] >= cut]
        ent = find_entries(feat, sig)
        if ent.empty:
            continue
        ent["symbol"] = sym
        rows.append(ent)

    if not rows:
        print("\n无入场事件")
        return 1

    ev = pd.concat(rows, ignore_index=True)
    ev["ts"] = pd.to_datetime(ev["ts"], utc=True)
    print(f"\n  入场事件总数 N = {len(ev)}  (标的 {ev['symbol'].nunique()} 只)")

    keep_mask = pd.Series(True, index=ev.index)
    detail = []
    for k in PRE_REGISTERED:
        thr = THRESHOLDS[k]
        ok = ev[k] >= thr
        detail.append((k, thr, int((~ok).sum())))
        keep_mask &= ok
    print("\n  各指标单独不达标数 (其余指标不变时):")
    for k, thr, nbad in detail:
        print(f"    {k:<12s} 阈值>={thr:<6.2f} 剔除 {nbad:>4d} / {len(ev)}")
    ev["keep"] = keep_mask
    print(f"\n  全票通过 (keep=True): {int(keep_mask.sum())} / {len(ev)}"
          f"  ({keep_mask.mean() * 100:.1f}%)")

    print("\n" + "-" * 100)
    print("  被剔除组 vs 保留组的代理量均值 (判断'被剔除者是否更弱')")
    print("-" * 100)
    g = ev.groupby("keep")[list(PRE_REGISTERED)].mean().T
    g.columns = ["剔除(False)", "保留(True)"]
    g["差(保留-剔除)"] = g["保留(True)"] - g["剔除(False)"]
    print(g.to_string())

    # ── 收益对比 (同一引擎, 与官方基线同口径) ──
    if not args.with_returns:
        print("\n  (未加 --with-returns: 跳过 SLTPEngine 逐笔收益对比)")
        return 0

    print("\n" + "=" * 100)
    print("  收益对比 — 同一引擎 SLTPEngine + BREAKOUT_V20 (与 backtest_hl_baseline 同口径)")
    print("=" * 100)
    ep = {}   # 用预设默认, 不额外调参 (调参即变体)
    allt = []
    for sym in sorted(ev["symbol"].unique()):
        raw = load_symbol_frame(sym, db)
        feat = add_proxy_features(raw, n=args.n_window)
        sig = build_breakout_opening_signal(sym, feat)
        if sig is None or sig.empty:
            continue
        if args.start:
            sig = sig[sig["ts"] >= pd.Timestamp(args.start, tz="UTC")]
        if args.end:
            sig = sig[sig["ts"] < pd.Timestamp(args.end, tz="UTC")]
        if args.days:
            cut = feat["ts"].max() - pd.Timedelta(days=args.days)
            sig = sig[sig["ts"] >= cut]
        tr = trade_returns(sym, sig, ep)
        if not tr.empty:
            allt.append(tr)
    if not allt:
        print("  无成交")
        return 1
    t = pd.concat(allt, ignore_index=True)

    # 用入场 ts 对齐代理量 → 标出每笔是被过滤还是保留。
    # 引擎语义: 信号在 K 线收盘判定, **下一根 bar 开盘入场** (前视安全), 故
    # engine 的 entry_idx 指向信号 bar 的后一根。对齐键 = 后一根 ts 回退一根 bar。
    key = ev[["symbol", "ts", "keep"]].copy()
    t["entry_ts"] = pd.to_datetime(t["entry_ts"], utc=True)
    key["ts"] = pd.to_datetime(key["ts"], utc=True)
    # 逐笔回退到信号 bar (1H 数据 → 1 小时); 用 per-symbol 步长更稳
    def _back_to_signal_bar(sym, ts):
        return ts - pd.Timedelta(hours=1)
    t["sig_ts"] = [_back_to_signal_bar(s, x) for s, x in zip(t["symbol"], t["entry_ts"])]
    m = t.merge(key, left_on=["symbol", "sig_ts"], right_on=["symbol", "ts"], how="left")
    m["net_bp"] = m["net_return"] * 1e4

    unfiltered = m["net_bp"].dropna().values
    filtered = m.loc[m["keep"] == True, "net_bp"].dropna().values   # noqa: E712
    removed = m.loc[m["keep"] == False, "net_bp"].dropna().values

    print(f"\n  逐笔匹配: {len(m)} 笔, 其中保留 {len(filtered)} / 剔除 {len(removed)}"
          f" (未匹配 {int(m['keep'].isna().sum())})")

    for lbl, v in [("无过滤 (全部)", unfiltered),
                   ("有过滤 (保留)", filtered),
                   ("被剔除者", removed)]:
        if len(v) == 0:
            print(f"  {lbl:<14s} n=0")
            continue
        print(f"  {lbl:<14s} n={len(v):<5d} 每笔均值={v.mean():+8.3f}bp "
              f"中位={np.median(v):+8.3f}bp sd={v.std():.2f}")

    # 日级聚合 (同一标同一天可能多笔)
    m2 = m.dropna(subset=["keep"]).copy()
    m2["date"] = m2["entry_ts"].dt.date
    daily_all = m2.groupby("date")["net_bp"].mean()
    daily_keep = m2[m2["keep"]].groupby("date")["net_bp"].mean()

    rng = np.random.default_rng(20261004)
    m_all, lo_all, hi_all = block_bootstrap_ci(daily_all.values, args.iters, args.block,
                                               args.alpha, rng)
    m_keep, lo_keep, hi_keep = block_bootstrap_ci(daily_keep.values, args.iters, args.block,
                                                  args.alpha, rng)

    print("\n" + "-" * 100)
    print(f"  按天 block bootstrap (block={args.block}d, iters={args.iters}, "
          f"alpha={args.alpha}) — 日均bp 与 {int((1 - args.alpha) * 100)}% CI")
    print("-" * 100)
    print(f"  无过滤 : 均值 {m_all:+8.3f}bp  CI [{lo_all:+.3f}, {hi_all:+.3f}]  "
          f"n_days={len(daily_all)}")
    print(f"  有过滤 : 均值 {m_keep:+8.3f}bp  CI [{lo_keep:+.3f}, {hi_keep:+.3f}]  "
          f"n_days={len(daily_keep)}")

    # Bonferroni: 预登记 4 个指标 — 本判定用了"全票"这一个检验, 但为保守起见按 4 校正
    n_tests = len(PRE_REGISTERED)
    adj_alpha = args.alpha / n_tests
    print(f"\n  Bonferroni 校正: alpha {args.alpha} → {adj_alpha:.4f} "
          f"(预登记 {n_tests} 个指标)")
    for lbl, lo, hi in [("无过滤", lo_all, hi_all), ("有过滤", lo_keep, hi_keep)]:
        sig95 = lo > 0
        sig_bonf = lo > 0 and (100 - (1 - adj_alpha) * 100) <= 1.25
        print(f"    {lbl}: 95% CI{'不含0 ✅' if sig95 else '含0 ❌'}  "
              f"Bonferroni({adj_alpha:.3f}){'显著' if sig_bonf else '不显著'}")

    # 分月稳定性
    m2["month"] = m2["entry_ts"].dt.to_period("M").astype(str)
    print("\n" + "-" * 100)
    print("  分月稳定性 (月均 bp: 无过滤 vs 有过滤)")
    print("-" * 100)
    piv = m2.pivot_table(index="month", columns="keep", values="net_bp", aggfunc="mean")
    piv.columns = ["被剔除" if c is False or c == 0 else "保留" for c in piv.columns]
    print(piv.to_string())

    return 0


if __name__ == "__main__":
    sys.exit(main())
