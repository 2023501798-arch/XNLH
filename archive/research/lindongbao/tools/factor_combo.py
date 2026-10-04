#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
XNLH 因子组合流水线 (研究沙盒内, 只读)
========================================
对有效同向因子做相关性去重, 再等权合成组合因子, 评估组合的预测力与可交易性。

流程:
  1. 筛选有效同向因子: |t|>=2 且 时序同向率达标 (同向标的占比 >= 阈值)
  2. 相关性去重: 计算两两截面IC序列的 Pearson 相关, 贪心剔除 |corr|>阈值 的冗余因子
  3. 等权合成: 对去重后因子做截面 rank 标准化后等权平均, 得到组合因子
  4. 组合评估: 截面IC/ICIR/t值/胜率, 分层单调, Long-Short 收益(扣费), 换手, 衰减

用法:
  python quant/research/factor_combo.py --top 30
  python quant/research/factor_combo.py --corr-thresh 0.7 --report quant/reports/factor_combo_hl_20260911.md
"""
import argparse
import math
import sys
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

# 复用 factor_miner 的评估函数与因子库
from factor_miner import (
    FACTOR_REGISTRY, TAKER_FEE, FUNDING_RATE_PER_BAR,
    load_universe, load_ohlcv,
    evaluate_factor, cross_sectional_ic, ic_stats,
    layer_test, long_short_returns, turnover,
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


# =====================================================================
# 1. 有效同向因子筛选
# =====================================================================

def select_valid_factors(results: List[Dict], min_t: float = 2.0,
                         min_same_dir: float = 0.55) -> List[Dict]:
    """筛选有效同向因子:
    - |t| >= min_t (统计显著)
    - 同向率 = 时序IC>0 的标的占比 >= min_same_dir
    - 分层单调性 |mono| >= 0.5 (结构有效)
    返回按 |IC| 排序的因子结果列表。
    """
    valid = []
    for r in results:
        t = r["cs_t"]
        if abs(t) < min_t:
            continue
        same_dir = r["ts_positive"] / max(r["ts_n"], 1)
        if same_dir < min_same_dir:
            continue
        mono = r["layer_mono"]
        if not np.isfinite(mono) or abs(mono) < 0.5:
            continue
        valid.append(r)
    valid.sort(key=lambda r: abs(r["cs_ic"]), reverse=True)
    return valid


# =====================================================================
# 1b. 真伪检验 (中间价过滤)
# =====================================================================

def to_mid_price(data: Dict[str, pd.DataFrame]) -> Dict[str, pd.DataFrame]:
    """生成中间价数据集: close -> (high+low)/2, 用于剔除报价跳动假象"""
    out = {}
    for sym, df in data.items():
        d2 = df.copy()
        d2["close"] = (df["high"] + df["low"]) / 2.0
        out[sym] = d2
    return out


def authenticity_filter(valid: List[Dict], data_mid: Dict[str, pd.DataFrame],
                        h: int, min_keep: float = 0.7, min_cross: int = 5) -> List[Dict]:
    """真伪过滤: 用中间价重算因子, 剔除预测力依赖 close 报价跳动的伪因子。
    保留条件: IC 保留率 = mid_IC/close_IC >= min_keep  且  mid 下 LS 净收益 > 0
    """
    kept = []
    for r in valid:
        name = r["factor"]
        func, params = FACTOR_REGISTRY[name]
        rm = evaluate_factor(name, func, params, data_mid, [h], min_cross)
        if not rm:
            continue
        ic_c, ic_m = r["cs_ic"], rm["cs_ic"]
        keep = ic_m / ic_c if abs(ic_c) > 1e-9 else np.nan
        if np.isfinite(keep) and keep >= min_keep and rm["ls_ret"] > 0:
            rr = dict(r)
            rr["mid_ic"] = ic_m
            rr["mid_keep"] = keep
            rr["mid_ls"] = rm["ls_ret"]
            kept.append(rr)
    return kept


# =====================================================================
# 2. 相关性去重 (基于截面 IC 序列)
# =====================================================================

def build_ic_series(data: Dict[str, pd.DataFrame], name: str,
                    func, params, h: int, min_cross=5) -> pd.Series:
    """计算单个因子的截面 IC 序列 (用于相关性矩阵)"""
    factor_series = {}
    for sym, df in data.items():
        try:
            f = func(df) if params is None else func(df, params)
        except Exception:
            continue
        if f is None or f.isna().all():
            continue
        factor_series[sym] = f
    if not factor_series:
        return pd.Series(dtype=float)
    records = []
    for sym, df in data.items():
        if sym not in factor_series:
            continue
        fwd = df["close"].shift(-h) / df["close"] - 1.0
        records.append(pd.DataFrame({
            "ts": df["ts"], "symbol": sym,
            "factor": factor_series[sym], "fwd": fwd}))
    panel = pd.concat(records, ignore_index=True)
    panel = panel.dropna(subset=["factor", "fwd"])
    if panel.empty:
        return pd.Series(dtype=float)
    return cross_sectional_ic(panel, min_cross)


def dedup_by_corr(valid: List[Dict], data: Dict[str, pd.DataFrame],
                  h: int, corr_thresh: float = 0.7, min_cross=5) -> List[Dict]:
    """贪心相关性去重:
    按 |IC| 从强到弱, 保留当前因子, 剔除与其截面IC序列 |corr|>thresh 的后续因子。
    返回去重后的因子列表 (保持强度排序)。
    """
    # 预计算每个因子的 IC 序列
    ic_map = {}
    for r in valid:
        name = r["factor"]
        func, params = FACTOR_REGISTRY[name]
        ic_map[name] = build_ic_series(data, name, func, params, h, min_cross)

    kept = []
    for r in valid:
        name = r["factor"]
        ic = ic_map[name]
        if len(ic) < 20:
            continue
        # 与已保留因子比较相关性
        redundant = False
        for k in kept:
            kic = ic_map[k]
            common = ic.index.intersection(kic.index)
            if len(common) < 20:
                continue
            corr = ic.loc[common].corr(kic.loc[common])
            if not np.isfinite(corr):
                continue
            if abs(corr) > corr_thresh:
                redundant = True
                break
        if not redundant:
            kept.append(name)
    return [r for r in valid if r["factor"] in kept]


# =====================================================================
# 3. 等权合成组合因子
# =====================================================================

def build_combo_panel(data: Dict[str, pd.DataFrame], factor_names: List[str],
                      h: int, weights: Optional[Dict[str, float]] = None,
                      smooth: int = 1) -> pd.DataFrame:
    """对每个标的, 将多个因子逐期 rank 标准化后加权平均, 得到组合因子面板。
    weights: {因子名: 权重}, 为 None 时等权。
    smooth: 组合因子平滑窗口 (N 期移动平均, 只含当期及过去, 无未来函数)。
            平滑可降低相邻两期排序变化, 从而降低换手。
    返回 panel: ts, symbol, factor(合成), fwd。
    """
    if weights is None:
        weights = {n: 1.0 for n in factor_names}
    # 归一化权重
    wsum = sum(abs(weights.get(n, 0.0)) for n in factor_names)
    if wsum <= 0:
        return pd.DataFrame()
    records = []
    for sym, df in data.items():
        vals = []
        wts = []
        ok = True
        for name in factor_names:
            func, params = FACTOR_REGISTRY[name]
            try:
                f = func(df) if params is None else func(df, params)
            except Exception:
                ok = False
                break
            if f is None or f.isna().all():
                ok = False
                break
            # 逐期截面 rank 标准化 (0..1), 消除量纲差异
            f_rank = f.rank(pct=True)
            vals.append(f_rank)
            wts.append(weights.get(name, 0.0))
        if not ok or not vals:
            continue
        combo = pd.concat(vals, axis=1).mul(wts, axis=1).sum(axis=1) / wsum
        # 平滑: N 期移动平均 (含当期及过去, 无未来函数), 降低换手
        if smooth and smooth > 1:
            combo = combo.rolling(smooth, min_periods=1).mean()
        fwd = df["close"].shift(-h) / df["close"] - 1.0
        records.append(pd.DataFrame({
            "ts": df["ts"], "symbol": sym, "factor": combo, "fwd": fwd}))
    if not records:
        return pd.DataFrame()
    panel = pd.concat(records, ignore_index=True)
    panel = panel.dropna(subset=["factor", "fwd"])
    return panel


# =====================================================================
# 4. 组合评估
# =====================================================================

def evaluate_combo(panel: pd.DataFrame, min_cross=5) -> Dict:
    """评估组合因子面板 (复用 factor_miner 的统计函数)"""
    cs_ic = cross_sectional_ic(panel, min_cross)
    if len(cs_ic) < 20:
        return {"n": 0}
    ic = cs_ic.dropna()
    mean = float(ic.mean())
    std = float(ic.std()) if len(ic) > 1 else 1e-6
    ir = mean / (std + 1e-12)
    tval = mean / (std + 1e-12) * math.sqrt(len(ic))
    win = float((ic > 0).mean())

    layer = layer_test(panel)
    ls = long_short_returns(panel)
    if len(ls):
        ls_gross = float(ls["gross"].mean())
        ls_net = float(ls["net"].mean())
        ls_turn = float(ls["turn"].mean())
    else:
        ls_gross = ls_net = ls_turn = np.nan

    return {
        "n": len(ic),
        "ic_mean": mean,
        "icir": ir,
        "t": tval,
        "win_rate": win,
        "layer_mono": layer["monotonic_ic"],
        "layer_spread": layer["spread"],
        "ls_gross": ls_gross,
        "ls_net": ls_net,
        "ls_turn": ls_turn,
    }


# =====================================================================
# 4b. OOS 样本外验证 (前70%训练选因子, 后30%验证组合)
# =====================================================================

def oos_validate(data: Dict[str, pd.DataFrame], results: List[Dict],
                 horizons: List[int], min_t=2.0, min_same_dir=0.55,
                 corr_thresh=0.7, min_cross=5, train_frac=0.7,
                 top: Optional[int] = None, smooth: int = 1,
                 mid_filter: bool = False, min_keep: float = 0.7,
                 only: Optional[List[str]] = None) -> Dict:
    """样本外验证:
    1. 用前 train_frac 时间段的因子评估结果筛选+去重 (训练集)
    2. 用训练集选出的因子, 在后 1-train_frac 时间段构建组合并评估 (验证集)
    返回 {train: {...}, oos: {...}, names: [...]}
    """
    primary_h = 3 if 3 in horizons else horizons[0]

    # 切分时间: 用所有标的 ts 的并集, 按分位数切分
    all_ts = sorted(set().union(*[set(df["ts"]) for df in data.values()]))
    if len(all_ts) < 200:
        return {}
    cut = all_ts[int(len(all_ts) * train_frac)]
    train_data = {s: df[df["ts"] < cut] for s, df in data.items() if (df["ts"] < cut).any()}
    oos_data = {s: df[df["ts"] >= cut] for s, df in data.items() if (df["ts"] >= cut).any()}

    # 训练集: 评估因子 -> 筛选 -> 去重
    reg = FACTOR_REGISTRY
    if only:
        wl = set(only)
        reg = {k: v for k, v in FACTOR_REGISTRY.items() if k in wl}
    train_results = []
    for name, (func, params) in reg.items():
        res = evaluate_factor(name, func, params, train_data, horizons, min_cross)
        if res:
            train_results.append(res)
    train_valid = select_valid_factors(train_results, min_t, min_same_dir)
    if mid_filter:
        train_mid = to_mid_price(train_data)
        train_valid = authenticity_filter(train_valid, train_mid, primary_h,
                                          min_keep, min_cross)
    train_dedup = dedup_by_corr(train_valid, train_data, primary_h, corr_thresh, min_cross)
    if top and len(train_dedup) > top:
        train_dedup = train_dedup[:top]
    names = [r["factor"] for r in train_dedup]

    # 训练集组合评估
    train_panel = build_combo_panel(train_data, names, primary_h, smooth=smooth)
    train_eval = evaluate_combo(train_panel, min_cross) if not train_panel.empty else {"n": 0}

    # OOS 验证集: 用训练集选出的因子, 在 OOS 数据上合成并评估
    oos_panel = build_combo_panel(oos_data, names, primary_h, smooth=smooth)
    oos_eval = evaluate_combo(oos_panel, min_cross) if not oos_panel.empty else {"n": 0}

    return {
        "train": train_eval,
        "oos": oos_eval,
        "names": names,
        "train_n": len(train_valid),
        "dedup_n": len(names),
        "cut": cut,
        "train_bars": len(all_ts[:all_ts.index(cut)]),
        "oos_bars": len(all_ts[all_ts.index(cut):]),
    }


# =====================================================================
# 5. 主流程
# =====================================================================

def main():
    parser = argparse.ArgumentParser(description="XNLH 因子组合流水线")
    parser.add_argument("--horizons", type=str, default="1,3,6,12,24")
    parser.add_argument("--min-cross", type=int, default=5)
    parser.add_argument("--min-t", type=float, default=2.0)
    parser.add_argument("--min-same-dir", type=float, default=0.55)
    parser.add_argument("--corr-thresh", type=float, default=0.7)
    parser.add_argument("--top", type=int, default=None,
                        help="精简: 去重后只保留 |IC| 最强的前 N 个因子")
    parser.add_argument("--smooth", type=int, default=1,
                        help="组合因子平滑窗口 (N 期移动平均, 降换手; 默认 1=不平滑)")
    parser.add_argument("--mid-filter", action="store_true",
                        help="真伪过滤: 用中间价 (high+low)/2 检验, 剔除报价跳动伪因子")
    parser.add_argument("--min-keep", type=float, default=0.7,
                        help="真伪过滤: IC 保留率阈值 mid_IC/close_IC (默认 0.7)")
    parser.add_argument("--only", type=str, default=None,
                        help="因子白名单 (逗号分隔), 只评估这些因子")
    parser.add_argument("--weight", type=str, default="equal",
                        choices=["equal", "ic"], help="组合权重: equal=等权, ic=IC加权")
    parser.add_argument("--oos", action="store_true",
                        help="执行 OOS 样本外验证 (前70%训练选因子, 后30%验证)")
    parser.add_argument("--train-frac", type=float, default=0.7)
    parser.add_argument("--report", type=str, default=None)
    parser.add_argument("--symbols", type=str, default=None)
    args = parser.parse_args()

    horizons = [int(h) for h in args.horizons.split(",") if h.strip()]
    primary_h = 3 if 3 in horizons else horizons[0]

    if args.symbols:
        symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    else:
        symbols = load_universe()

    print("🚀 XNLH 因子组合流水线")
    print(f"  数据源: {HL_DB}")
    print(f"  标的池: {len(symbols)} 个")
    print(f"  前向周期: {horizons} bars (主周期 h={primary_h})")
    print(f"  筛选: |t|>={args.min_t}, 同向率>={args.min_same_dir}")
    print(f"  去重: |corr|>{args.corr_thresh} 剔除")

    data = {}
    for sym in symbols:
        df = load_ohlcv(sym)
        if not df.empty:
            data[sym] = df
    print(f"  有效数据: {len(data)} 只")
    if not data:
        print("❌ 无有效数据")
        sys.exit(1)

    # 1. 评估因子 (复用 factor_miner)
    registry = FACTOR_REGISTRY
    if args.only:
        wl = {s.strip() for s in args.only.split(",") if s.strip()}
        registry = {k: v for k, v in FACTOR_REGISTRY.items() if k in wl}
        print(f"\n[1/4] 评估因子 (白名单限定 {len(registry)} 个) ...")
    else:
        print("\n[1/4] 评估全部因子 ...")
    results = []
    for name, (func, params) in registry.items():
        res = evaluate_factor(name, func, params, data, horizons, args.min_cross)
        if res:
            results.append(res)

    # 2. 筛选有效同向因子
    valid = select_valid_factors(results, args.min_t, args.min_same_dir)
    print(f"\n[2/4] 有效同向因子: {len(valid)} 个")
    for r in valid:
        same = r["ts_positive"] / max(r["ts_n"], 1)
        print(f"    {r['factor']:<20} IC={r['cs_ic']:+.4f} t={r['cs_t']:+.1f} "
              f"同向={same:.2f} 单调={r['layer_mono']:+.2f}")

    # 2b. 真伪检验 (中间价过滤)
    if args.mid_filter:
        print(f"\n[2b] 真伪检验 (中间价, IC保留率>={args.min_keep}, mid LS净>0) ...")
        before = len(valid)
        data_mid = to_mid_price(data)
        valid = authenticity_filter(valid, data_mid, primary_h,
                                    args.min_keep, args.min_cross)
        print(f"    通过: {len(valid)}/{before} 个")
        for r in valid:
            print(f"    {r['factor']:<20} close_IC={r['cs_ic']:+.4f}  "
                  f"mid_IC={r['mid_ic']:+.4f}  保留={r['mid_keep']:.0%}  "
                  f"mid_LS={r['mid_ls']:+.5f}")

    # 3. 相关性去重
    print(f"\n[3/4] 相关性去重 (|corr|>{args.corr_thresh} 剔除) ...")
    deduped = dedup_by_corr(valid, data, primary_h, args.corr_thresh, args.min_cross)
    print(f"    去重后保留: {len(deduped)} 个")
    for r in deduped:
        print(f"    {r['factor']:<20} IC={r['cs_ic']:+.4f}")

    # 3b. 精简: 只保留 |IC| 最强的前 N 个因子
    if args.top and len(deduped) > args.top:
        deduped = deduped[:args.top]
        print(f"\n    精简: 只保留 |IC| 最强前 {args.top} 个因子")
        for r in deduped:
            print(f"    {r['factor']:<20} IC={r['cs_ic']:+.4f}")

    # 4. 合成组合因子 + 评估
    names = [r["factor"] for r in deduped]
    if args.weight == "ic":
        # IC 加权: 权重 = |截面IC|, 方向由 IC 符号决定
        weights = {r["factor"]: r["cs_ic"] for r in deduped}
        wlabel = "IC加权"
    else:
        weights = None
        wlabel = "等权"
    print(f"\n[4/4] {wlabel}合成组合因子并评估 ...")
    if args.smooth > 1:
        print(f"    平滑: 组合因子 {args.smooth} 期移动平均 (降换手)")
    combo_panel = build_combo_panel(data, names, primary_h, weights, args.smooth)
    if combo_panel.empty:
        print("❌ 组合面板为空")
        sys.exit(1)
    combo = evaluate_combo(combo_panel, args.min_cross)

    print(f"\n{'='*80}")
    print(f"📊 组合因子评估 (h={primary_h}, {len(names)} 个因子, {wlabel})")
    print(f"{'='*80}")
    print(f"  截面IC   : {combo['ic_mean']:+.4f}")
    print(f"  ICIR     : {combo['icir']:+.2f}")
    print(f"  t值      : {combo['t']:+.1f}")
    print(f"  胜率     : {combo['win_rate']:.2f}")
    print(f"  分层单调 : {combo['layer_mono']:+.2f}")
    print(f"  LS毛收益 : {combo['ls_gross']:+.5f}")
    print(f"  LS净收益 : {combo['ls_net']:+.5f} (扣费后)")
    print(f"  换手     : {combo['ls_turn']:.2f}")

    # 对比最强单因子
    best = max(results, key=lambda r: abs(r["cs_ic"]))
    print(f"\n  对比最强单因子 {best['factor']}: IC={best['cs_ic']:+.4f}, "
          f"LS净={best['ls_ret']:+.5f}")

    # OOS 样本外验证
    oos_result = None
    if args.oos:
        print(f"\n{'='*80}")
        print(f"🔬 OOS 样本外验证 (前{int(args.train_frac*100)}%训练选因子, "
              f"后{int((1-args.train_frac)*100)}%验证)")
        print(f"{'='*80}")
        only_names = [r["factor"] for r in results] if args.only else None
        oos_result = oos_validate(data, results, horizons, args.min_t,
                                  args.min_same_dir, args.corr_thresh,
                                  args.min_cross, args.train_frac, args.top,
                                  args.smooth, args.mid_filter, args.min_keep,
                                  only_names)
        if oos_result:
            tr, oo = oos_result["train"], oos_result["oos"]
            print(f"  训练集选出因子: {oos_result['dedup_n']} 个 "
                  f"(筛选{oos_result['train_n']}个)")
            print(f"  训练集 bars: {oos_result['train_bars']}, "
                  f"OOS bars: {oos_result['oos_bars']}")
            print(f"  ── 训练集组合 ──")
            print(f"     IC={tr.get('ic_mean', np.nan):+.4f} "
                  f"ICIR={tr.get('icir', np.nan):+.2f} "
                  f"t={tr.get('t', np.nan):+.1f} "
                  f"LS净={tr.get('ls_net', np.nan):+.5f}")
            print(f"  ── OOS验证集组合 ──")
            print(f"     IC={oo.get('ic_mean', np.nan):+.4f} "
                  f"ICIR={oo.get('icir', np.nan):+.2f} "
                  f"t={oo.get('t', np.nan):+.1f} "
                  f"LS净={oo.get('ls_net', np.nan):+.5f}")
            print(f"  OOS因子: {', '.join(oos_result['names'])}")
        else:
            print("  ⚠️ OOS 数据不足, 跳过")

    if args.report:
        write_report(args.report, valid, deduped, combo, best, horizons,
                     symbols, wlabel, oos_result)


def write_report(path, valid, deduped, combo, best, horizons, symbols,
                 wlabel="等权", oos_result=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# XNLH 因子组合评估报告",
        "",
        f"- **数据源**: `{HL_DB}`",
        f"- **标的池**: `{len(symbols)}` 只",
        f"- **前向周期**: `{horizons} bars`",
        f"- **筛选**: |t|>=2, 同向率>=0.55, |单调|>=0.5",
        f"- **去重阈值**: |corr|>0.7 剔除",
        f"- **组合方式**: 逐日截面 rank 标准化后 {wlabel}",
    ]
    has_mid = bool(valid) and "mid_keep" in valid[0]
    if has_mid:
        lines.append("- **真伪检验**: 中间价 (high+low)/2, IC保留率>=0.7 且 mid LS净>0")
    lines += [
        "",
        "## 有效同向因子 (筛选后)",
        "",
    ]
    if has_mid:
        lines += [
            "| 因子 | 截面IC | mid_IC | IC保留 | mid_LS净 | t值 | 同向率 | 单调 |",
            "|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|",
        ]
        for r in valid:
            same = r["ts_positive"] / max(r["ts_n"], 1)
            lines.append(
                f"| `{r['factor']}` | `{r['cs_ic']:+.4f}` | `{r['mid_ic']:+.4f}` | "
                f"`{r['mid_keep']:.0%}` | `{r['mid_ls']:+.5f}` | `{r['cs_t']:+.1f}` | "
                f"`{same:.2f}` | `{r['layer_mono']:+.2f}` |")
    else:
        lines += [
            "| 因子 | 截面IC | ICIR | t值 | 胜率 | 同向率 | 单调 | LS净收益 |",
            "|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|",
        ]
        for r in valid:
            same = r["ts_positive"] / max(r["ts_n"], 1)
            lines.append(
                f"| `{r['factor']}` | `{r['cs_ic']:+.4f}` | `{r['cs_icir']:+.2f}` | "
                f"`{r['cs_t']:+.1f}` | `{r['cs_win']:.2f}` | `{same:.2f}` | "
                f"`{r['layer_mono']:+.2f}` | `{r['ls_ret']:+.5f}` |")
    lines += [
        "",
        "## 相关性去重后保留因子",
        "",
        "| 因子 | 截面IC | t值 |",
        "|:---|:---:|:---:|",
    ]
    for r in deduped:
        lines.append(f"| `{r['factor']}` | `{r['cs_ic']:+.4f}` | `{r['cs_t']:+.1f}` |")
    lines += [
        "",
        "## 组合因子评估",
        "",
        f"- **组合因子数**: `{len(deduped)}`",
        f"- **组合方式**: {wlabel}",
        f"- **截面IC**: `{combo['ic_mean']:+.4f}`",
        f"- **ICIR**: `{combo['icir']:+.2f}`",
        f"- **t值**: `{combo['t']:+.1f}`",
        f"- **胜率**: `{combo['win_rate']:.2f}`",
        f"- **分层单调**: `{combo['layer_mono']:+.2f}`",
        f"- **LS毛收益**: `{combo['ls_gross']:+.5f}`",
        f"- **LS净收益**: `{combo['ls_net']:+.5f}` (扣费后)",
        f"- **换手**: `{combo['ls_turn']:.2f}`",
        "",
    ]
    if oos_result:
        tr, oo = oos_result["train"], oos_result["oos"]
        lines += [
            "## OOS 样本外验证",
            "",
            f"- **切分**: 前 `{oos_result['train_bars']}` bars 训练, "
            f"后 `{oos_result['oos_bars']}` bars 验证",
            f"- **训练集选出因子**: `{oos_result['dedup_n']}` 个",
            "",
            "| 阶段 | 截面IC | ICIR | t值 | 胜率 | LS净收益 |",
            "|:---|:---:|:---:|:---:|:---:|:---:|",
            f"| 训练集 | `{tr.get('ic_mean', np.nan):+.4f}` | "
            f"`{tr.get('icir', np.nan):+.2f}` | `{tr.get('t', np.nan):+.1f}` | "
            f"`{tr.get('win_rate', np.nan):.2f}` | `{tr.get('ls_net', np.nan):+.5f}` |",
            f"| OOS验证 | `{oo.get('ic_mean', np.nan):+.4f}` | "
            f"`{oo.get('icir', np.nan):+.2f}` | `{oo.get('t', np.nan):+.1f}` | "
            f"`{oo.get('win_rate', np.nan):.2f}` | `{oo.get('ls_net', np.nan):+.5f}` |",
            "",
            f"- **OOS 保留因子**: `{', '.join(oos_result['names'])}`",
            "",
        ]
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"📄 报告已导出: {path}")


if __name__ == "__main__":
    main()