#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
投研实验室 · 契约审计探针 (audit_probes) —— T-56 / R01~R07 回归护栏
=====================================================================
14 个探针, 覆盖 T-56 的 R01~R10 修复 + 2 项输出契约 (CT1) + 1 项模块冒烟 (SM1)。
大部分使用**合成数据**, 不依赖真实行情库 (毫秒时间戳探针用临时 sqlite 库;
池子纯净探针只做 symbol 列表查询, 不加载行情)。

用法:
  python quant/research/audit_probes.py
退出码 0 = 14/14 全绿

[2026-09-21 R08/R09 判据重写] 双库已合并为同一物理文件、`XYZ-` 前缀命名已退役、
  白名单源 `universe_hl.db` 已退役 → 两条探针长红。现改接**现役白名单真源**
  `quant/universe/universe.db` 并重写判据 (见各探针 docstring)。
  实测切换后现役 64 只池 100% ⊆ 白名单 → **无口径变更**, 仅恢复可判定性。

背景: `quant/docs/TASK_BOARD.md` T-56 —— 投研实验室统计与数据契约治理。
      R01~R07 修完后, 本脚本作为**防回归**门禁; 任何一处被改回旧写法, 对应对探针即红。
"""
import importlib
import math
import sqlite3
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

_HERE = Path(__file__).resolve().parent            # quant/research
_QUANT_DIR = _HERE.parent                          # quant
_LDB = _HERE / "lindongbao"
_GARDEN = _HERE / "hanging_garden"
# 2026-09-21 结构分层: 被探针引用的模块现分布于 tools/ 与 studies/ 子目录
_SUBDIRS = [_HERE, _LDB, _GARDEN, _LDB / "tools", _LDB / "studies",
            _GARDEN / "tools", _GARDEN / "studies"]
for _p in [str(_QUANT_DIR)] + [str(x) for x in reversed(_SUBDIRS)]:
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

from factor_lab import FactorAnalyzer, load_symbol_ohlcv, t_stat_to_p_val  # noqa: E402
from factor_five_gate import trades_from_panel                              # noqa: E402
from shared_capacity_eval import simulate                                   # noqa: E402
from thresh_scan import (list_symbols, JUNK_PROBE,          # noqa: E402
                         production_universe, base_of)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

RESULTS = []
COLS = ["date", "ret", "ts", "exit_ts", "prio"]


def probe(pid, desc):
    def deco(fn):
        try:
            fn()
            RESULTS.append((pid, desc, True, ""))
        except AssertionError as e:
            RESULTS.append((pid, desc, False, str(e) or "断言失败"))
        except Exception as e:                                    # noqa: BLE001
            RESULTS.append((pid, desc, False, f"{type(e).__name__}: {e}"))
        return fn
    return deco


def _mock_analyzer(prepared=None, ic=None, spread_bps=None, corr=0.1,
                   fname="f", bname="b", horizons=(3,)):
    fa = FactorAnalyzer.__new__(FactorAnalyzer)      # 绕过构造函数, 只注入待测属性
    fa.horizons = list(horizons)
    fa.prepared_dfs = prepared or {}
    fa.ic_results = ic or {}
    fa.quantile_results = {}
    if spread_bps is not None:
        q = pd.DataFrame({"quantile": [1, 2], "mean": [0.0, 0.0001]})
        q.attrs["spread_bps"] = spread_bps
        fa.quantile_results[horizons[0]] = q
    fa.benchmark_corr = corr
    fa.factor_name = fname
    fa.benchmark_name = bname
    fa.turnover_results = {}
    return fa


def _rising_frame(n=6):
    """价格上涨的合成行情: entry=open[1], exit(hold=1)=close[1] → 正收益"""
    ts = pd.date_range("2026-05-01 00:00:00", periods=n, freq="h")
    return ts, pd.DataFrame({
        "ts": ts,
        "open": [100.0, 100.5, 101.0, 103.0, 106.0, 110.0][:n],
        "close": [100.0, 101.0, 103.0, 106.0, 110.0, 115.0][:n],
    })


def _falling_frame(n=6):
    """价格下跌的合成行情 (开盘均为上升, 收盘走低) → 裸多为负、做空为正"""
    ts = pd.date_range("2026-05-01 00:00:00", periods=n, freq="h")
    return ts, pd.DataFrame({
        "ts": ts,
        "open": [100.0, 100.5, 101.0, 103.0, 106.0, 110.0][:n],
        "close": [100.0, 100.0, 99.0, 97.0, 94.0, 90.0][:n],
    })


def _panel_case(n_sym=12):
    """多标的同 ts 面板 (截面因子必须有多标的才能排名)

    返回 (panel, data, idx, top_sym, ts) —— top_sym 因子值最高 (对称秩 ≈ 0.96 > 0.85)
    """
    ts, base = _rising_frame()
    data, rows, idx = {}, [], {}
    for k in range(n_sym):
        sym = f"S{k:02d}"
        data[sym] = base.copy()
        idx[sym] = {t: i for i, t in enumerate(base["ts"])}
        rows.append({"ts": ts[0], "symbol": sym, "factor": float(k + 1)})
    top = f"S{n_sym - 1:02d}"
    return pd.DataFrame(rows), data, idx, top, ts


# ───────────────────────── R01 ─────────────────────────
@probe("R01a", "IC 样本量 = 截面时点数 T (旧: 标的数 n)")
def _p_r01a():
    n_ts = 200
    ts = pd.date_range("2026-01-01", periods=n_ts, freq="h", tz="UTC")
    rng = np.random.default_rng(0)
    prepared = {}
    for s in range(5):
        f = rng.normal(size=n_ts)
        prepared[f"S{s}"] = pd.DataFrame({
            "ts_dt": ts, "factor": f,
            "fwd_ret_3": f * 0.01 + rng.normal(scale=0.001, size=n_ts)})
    fa = _mock_analyzer(prepared=prepared)
    fa.analyze_ic()
    r = fa.ic_results[3]
    assert r["sample_count"] == n_ts, f"sample_count={r['sample_count']} (期望 T={n_ts})"
    assert r["n_symbols"] == 5, f"n_symbols={r['n_symbols']}"


@probe("R01b", "t = IC_IR × √T 且 p 值用 df = T−1")
def _p_r01b():
    n_ts = 300
    ts = pd.date_range("2026-01-01", periods=n_ts, freq="h", tz="UTC")
    rng = np.random.default_rng(1)
    prepared = {}
    for s in range(6):
        f = rng.normal(size=n_ts)
        prepared[f"S{s}"] = pd.DataFrame({
            "ts_dt": ts, "factor": f,
            "fwd_ret_3": f * 0.02 + rng.normal(scale=0.002, size=n_ts)})
    fa = _mock_analyzer(prepared=prepared)
    fa.analyze_ic()
    r = fa.ic_results[3]
    t_expect = r["ic_ir"] * math.sqrt(r["sample_count"])
    assert abs(r["t_stat"] - t_expect) < 1e-9, f"t={r['t_stat']} vs {t_expect}"
    p_expect = t_stat_to_p_val(r["t_stat"], r["sample_count"] - 1)
    assert abs(r["p_value"] - p_expect) < 1e-12, "p 值未用 df=T−1"


# ───────────────────────── R02 ─────────────────────────
@probe("R02a", "Gate 1 断言多空利差 (spread < 5bp 必须拦截)")
def _p_r02a():
    fa = _mock_analyzer(
        ic={3: {"rank_ic_mean": 0.05, "ic_ir": 0.80, "t_stat": 3.0}},
        spread_bps=1.0)          # IC/IR/t 全部达标, 但利差只有 1bp
    g = fa.evaluate_gates()
    assert g["gate1"]["spread_pass"] is False, "spread<5bp 未被拦截"
    assert g["gate1"]["pass"] is False, "IC 达标但无利差 → Gate 1 不应通过"
    fa2 = _mock_analyzer(
        ic={3: {"rank_ic_mean": 0.05, "ic_ir": 0.80, "t_stat": 3.0}},
        spread_bps=12.0)
    assert fa2.evaluate_gates()["gate1"]["pass"] is True, "利差达标却误杀"


@probe("R02b", "Gate 3 基准缺失 → FAIL (旧: 静默放行)")
def _p_r02b():
    fa = _mock_analyzer(ic={3: {"rank_ic_mean": 0.05, "ic_ir": 0.8, "t_stat": 3.0}},
                        spread_bps=12.0, corr=float("nan"),
                        fname="cand", bname="dual_mode_1h")
    g = fa.evaluate_gates()
    assert g["gate3"]["pass"] is False, "基准缺失被静默放行"
    assert "FAIL/UNKNOWN" in g["gate3"]["note"], g["gate3"]["note"]
    fa_self = _mock_analyzer(corr=float("nan"), fname="x", bname="x")
    assert fa_self.evaluate_gates()["gate3"]["pass"] is True, "基准自身应免检"


# ───────────────────────── R03 ─────────────────────────
@probe("R03", "旧库毫秒时间戳解析 (旧: 被当纳秒 → 1970)")
def _p_r03():
    tmp = Path(tempfile.mkdtemp()) / "legacy.db"
    con = sqlite3.connect(str(tmp))
    try:
        con.execute("CREATE TABLE ohlcv (ts INTEGER, symbol TEXT, open REAL, high REAL,"
                    " low REAL, close REAL, volume REAL, interval TEXT)")
        base = int(pd.Timestamp("2026-05-01 00:00:00", tz="UTC").timestamp() * 1000)
        for k in range(30):
            con.execute("INSERT INTO ohlcv VALUES (?,?,?,?,?,?,?,?)",
                        (base + k * 3_600_000, "AAA", 1, 1, 1, 1, 1, "1h"))
        con.commit()
    finally:
        con.close()
    df = load_symbol_ohlcv(tmp, "AAA")
    assert not df.empty, "毫秒时间戳样本被整批丢弃"
    assert df["ts_dt"].dt.year.iloc[0] == 2026, f"解析年份={df['ts_dt'].dt.year.iloc[0]}"


# ───────────────────────── R04 / R05 ─────────────────────────
@probe("R04", "方向阈值跟随 rk_thresh (旧: 写死 0.8)")
def _p_r04():
    n, ts0 = 20, pd.Timestamp("2026-05-01 00:00:00")   # 必须取首根 bar 才有 i+1 可入场
    data, rows, idx = {}, [], {}
    for k in range(n):
        sym = f"S{k:02d}"
        rank_pct = (k + 1) / n                     # 0.05 .. 1.0
        # 高分位给上涨、低分位给下跌 → 方向标对则**全部为正**, 标错才出负
        ts, df = _rising_frame() if rank_pct >= 0.5 else _falling_frame()
        data[sym] = df
        idx[sym] = {t: i for i, t in enumerate(ts)}
        rows.append({"ts": ts0, "symbol": sym, "factor": float(k + 1)})
    panel = pd.DataFrame(rows)
    # 20 只 → rk = 0.05..1.0; 其中 rk == 0.75 那只在旧代码里会被错标为做空
    bt = trades_from_panel(panel, data, idx, 1, 100, 0.0, rk_thresh=0.75)
    assert not bt.empty, "无成交"
    assert (bt["ret"] > 0).all(), f"存在方向误标 (最小 ret={bt['ret'].min():.4f})"


@probe("R05", "持有期跨度 = hold 根 bar (旧: 多算一根)")
def _p_r05():
    panel, data, idx, top, ts = _panel_case(12)
    bt = trades_from_panel(panel, data, idx, 1, 100, 0.0, rk_thresh=0.85)
    sel = bt[bt["symbol"] == top]
    assert len(sel) == 1, f"最高秩标的成交数={len(sel)}"
    assert sel["exit_ts"].iloc[0] == ts[1], \
        f"exit_ts={sel['exit_ts'].iloc[0]} (应为 {ts[1]}, 旧版会取 ts[2])"
    df = data[top]
    expect = df["close"].iloc[1] / df["open"].iloc[1] - 1.0
    assert abs(sel["ret"].iloc[0] - expect) < 1e-12, "收益跨度与 hold 不符"


@probe("R06", "槽位按优先级填 (旧: 依赖传入行序)")
def _p_r06():
    t0 = pd.Timestamp("2026-05-01 00:00:00")
    rows = []
    for k in range(25):
        t = t0 + pd.Timedelta(hours=2 * k)
        rows.append({"date": t.normalize(), "ret": 0.0, "ts": t,
                     "exit_ts": t + pd.Timedelta(hours=1), "prio": 0.5})
    d0 = t0 + pd.Timedelta(hours=1)
    # 低优先级(负收益)排在前面 —— 旧代码会把它填进唯一的槽
    rows.append({"date": t0.normalize(), "ret": -0.01, "ts": t0, "exit_ts": d0, "prio": 0.1})
    rows.append({"date": t0.normalize(), "ret": +0.01, "ts": t0, "exit_ts": d0, "prio": 0.9})
    com = pd.DataFrame(rows)
    inc = pd.DataFrame(columns=COLS)
    r = simulate(inc, com, 0, 1, 5, [t0.normalize()], 1)
    assert r is not None, "模拟未产出"
    assert r["ptc"] > 0, f"低优先级信号抢占槽位 (每笔 {r['ptc']:+.2f} bp)"


@probe("R07", "MDD 含初始净值 1.0 (旧: 首日亏损漏计)")
def _p_r07():
    t0 = pd.Timestamp("2026-05-01 00:00:00")
    rows = []
    for k in range(20):
        t = t0 + pd.Timedelta(hours=2 * k)
        rows.append({"date": t.normalize(), "ret": -0.001, "ts": t,
                     "exit_ts": t + pd.Timedelta(hours=1), "prio": 0.5})
    com = pd.DataFrame(rows)
    inc = pd.DataFrame(columns=COLS)
    r = simulate(inc, com, 0, 5, 5, [t0.normalize()], 1)
    assert r is not None, "模拟未产出"
    assert r["mdd"] < -0.0005, f"首日亏损未计入 MDD (mdd={r['mdd']:.6f})"
    # 全模块扫描: 任何 `.cumprod()` 净值曲线写法都必须配 np.insert(…, 0, 1.0)
    # (先剥除注释内容, 严防通过塞注释关键字绕过护栏)
    bad = []
    for p in sorted(_HERE.rglob("*.py")):
        for ln, line in enumerate(
                p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            code_part = line.split("#")[0].strip()
            if ".cumprod()" in code_part and "np.insert" not in code_part:
                bad.append(f"{p.relative_to(_HERE).as_posix()}:{ln}")
    assert not bad, "存在未补齐初始净值的 cumprod 写法: " + ", ".join(bad)


# ───────────────────────── 契约 / 冒烟 ─────────────────────────
@probe("CT1", "trades_from_panel 输出契约 (date/symbol/ret/ts/exit_ts/dev)")
def _p_ct1():
    panel, data, idx, _top, _ts = _panel_case(12)
    bt = trades_from_panel(panel, data, idx, 1, 100, 0.0, rk_thresh=0.85)
    missing = [c for c in ("date", "symbol", "ret", "ts", "exit_ts", "dev", "dir")
               if c not in bt.columns]
    assert not missing, f"缺列: {missing}"
    assert pd.api.types.is_datetime64_any_dtype(bt["ts"]), "ts 非时间类型"
    assert bt["dev"].between(0, 0.5).all(), "dev 超出 [0, 0.5]"


@probe("R08", "标的池纯净: 装载结果 ⊆ 生产白名单, 无加密/meme (load_data_auto)")
def _p_r08():
    """[2026-09-21 判据重写] 旧判据用 `XYZ-` 前缀识别"股票永续"。

    该前缀是 HL 库旧命名时代的产物 —— 现役库标的名已改裸码 (`GOOGL`/`SAMSUNG`),
    108 只里 `XYZ-` 前缀 **0 只**, 于是旧判据把**干净池整个误判成污染** (长红 64 只)。
    现役等效判据 = 装载结果必须是生产白名单的子集 (白名单本身由 R09 守)。
    仍能拦住原回归: 一旦装载退回"全库", BTC/ADA 等会立刻落进 `not in wl`。
    """
    wl = production_universe()
    assert wl, "生产白名单不可读 → 本探针无法判定 (见 R09)"
    syms = list_symbols(str(_QUANT_DIR / "data" / "alpha_os.db"), 2000)
    assert syms, "标的池为空"
    bad = [s for s in syms if base_of(s) not in wl]
    assert not bad, f"装载了 {len(bad)} 只不在生产白名单的标的 (疑退回全库): {bad[:8]}"
    junk = JUNK_PROBE & {base_of(s) for s in syms}
    assert not junk, f"池内仍含加密/meme: {sorted(junk)}"


@probe("R09", "生产白名单源本身可用且干净 (现役 universe/universe.db)")
def _p_r09():
    wl = production_universe()
    assert wl, ("生产白名单不可读 —— 现役源 quant/universe/universe.db 与退役的 "
                "quant/data/universe_hl.db 都打不开")
    assert len(wl) >= 100, f"白名单覆盖度异常 ({len(wl)} 只, 现役应 ~119): 疑读错表/库"
    crypto = wl & {"BTC", "ETH", "SOL", "DOGE", "ADA", "BNB", "XRP"}
    assert not crypto, f"白名单本身混入主流币: {sorted(crypto)}"
    meme = wl & {"BTW", "TUT", "VELVET", "AKE", "BEAT", "PAYP",
                 "1000RATS", "ANTHROPIC", "CYS"}
    assert not meme, f"白名单本身混入山寨/meme: {sorted(meme)}"
    syms = list_symbols(str(_QUANT_DIR / "data" / "alpha_os.db"), 2000)
    junk = set(syms) & {"BTW", "TUT", "VELVET", "AKE", "BEAT", "PAYP",
                        "1000RATS", "ANTHROPIC", "CYS"}
    assert not junk, f"alpha_os 池内仍有山寨/meme: {sorted(junk)}"


@probe("R10", "cap 选极值不偏向多头 (对称秩尺度)")
def _p_r10():
    # 对称分布的因子 (rank 均匀) → cap=1 选出的方向应接近 50/50, 而非恒多
    n_ts, n_sym = 200, 20
    rng = np.random.default_rng(7)
    ts = pd.date_range("2026-05-01", periods=n_ts, freq="h")
    data, rows, idx = {}, [], {}
    for k in range(n_sym):
        sym = f"S{k:02d}"
        _, df = _rising_frame()
        data[sym] = df
        idx[sym] = {t: i for i, t in enumerate(df["ts"])}
        for t in ts[:4]:
            rows.append({"ts": t, "symbol": sym, "factor": float(rng.normal())})
    panel = pd.DataFrame(rows)
    bt = trades_from_panel(panel, data, idx, 1, 1, 0.0, rk_thresh=0.85)
    assert not bt.empty, "无成交"
    long_share = (bt["dir"] > 0).mean()
    assert 0.2 < long_share < 0.8, \
        f"cap=1 系统性偏向单边 (做多占比 {long_share:.1%}) —— 秩尺度不对称"


# 注: 旧 R09 (`alpha_os 池走生产白名单`) 已并入上方新 R08/R09 ——
#     它的两条断言 (池 ⊆ 白名单 / 池内无山寨 meme) 均在新探针中保留, 不再重复注册。


@probe("SM1", "投研模块导入冒烟 (含跨目录依赖)")
def _p_sm1():
    mods = ["factor_lab", "regime_profiler", "factor_five_gate", "standby_eval",
            "alloc_eval", "gate_day_eval", "shared_capacity_eval", "combo_eval",
            "candidate_scan", "fee_sensitivity", "vol_tilt_study",
            "exit_path_study", "pool_factor_eval", "capacity_scan"]
    bad = []
    for m in mods:
        try:
            importlib.import_module(m)
        except Exception as e:                                     # noqa: BLE001
            bad.append(f"{m}: {type(e).__name__}: {e}")
    assert not bad, "; ".join(bad)


def main():
    print("=" * 84)
    print("投研实验室 · 契约审计探针 (T-56 / R01~R10)")
    print("=" * 84)
    n_pass = 0
    for pid, desc, ok, err in RESULTS:
        mark = "✅" if ok else "❌"
        print(f"  {mark} [{pid:<4}] {desc}")
        if not ok:
            print(f"          └─ {err}")
        n_pass += ok
    total = len(RESULTS)
    print("\n  " + "-" * 80)
    print(f"  探针结果: {n_pass}/{total} " + ("✅ 全绿" if n_pass == total else "❌ 存在失败"))
    return 0 if n_pass == total else 1


if __name__ == "__main__":
    sys.exit(main())
