#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Factor Lab — XNLH 独立量化因子与策略研究实验室
=================================================
定位: 策略离线研发与因子准入体检沙盒，与实盘生产环境物理解耦。
功能:
  1. 多资产/全历史 1H K 线批量加载与时钟对齐
  2. 因子值序列计算 (支持 FactorRegistry 动态因子及内置经典 Alpha 因子)
  3. 信息系数 (IC / Rank IC) 时序与截面统计 (Mean, Std, IC_IR, t-stat, p-val, 胜率)
  4. 多周期 IC 衰减结构分析 (h = 1, 3, 6, 12, 24 bars)
  5. 分层/分位数单调性检验 (Quantile 1 ~ 5 分组收益、多空对冲 Spread、单调性得分)
  6. 因子换手率与秩自相关分析 (Rank Autocorrelation)
  7. 基准因子低相关性对冲检验 (与 dual_mode_1h 正交性检验)
  8. 四道量化硬门禁 (Gate 1 IC / Gate 3 Orthogonality) 自动裁决
  9. 自动化生成结构化 Markdown 因子研究报告

用法示例:
  # 1. 评估现役核心因子 dual_mode_1h
  python quant/research/factor_lab.py --factor dual_mode_1h --symbols ARM,MRVL,NBIS,SAMSUNG,SNDK

  # 2. 评估内置经典均值回归因子 (RSI 14)
  python quant/research/factor_lab.py --factor rsi_14 --horizons 1,3,6,12 --quantiles 5

  # 3. 评估动量突破样板因子并导出 Markdown 研究报告
  python quant/research/factor_lab.py --factor template_momentum --report quant/reports/template_momentum_ic.md
"""

import argparse
import math
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

# 强制 UTF-8 输出
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 路径对齐: 确保 quant 目录在 sys.path 最前端，统一按 trading.* 路径导入，避免单例容器分裂
_HERE = Path(__file__).resolve().parent
_QUANT_DIR = _HERE.parent
_PROJECT_DIR = _QUANT_DIR.parent

for p in [str(_QUANT_DIR), str(_PROJECT_DIR)]:
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)

# 统一加载 FactorRegistry 与已有因子
try:
    from trading.factor_base import BaseFactor, FactorRegistry
    import trading.factors  # 自动注册已有因子
    HAVE_FACTOR_REGISTRY = True
except Exception as e:
    HAVE_FACTOR_REGISTRY = False

# 数据库默认搜索路径
DEFAULT_DB_CANDIDATES = [
    _QUANT_DIR / "data" / "alpha_os.db",
    _QUANT_DIR / "data" / "stock_perp.db",
    _QUANT_DIR / "data" / "semiconductor_data.db",
    _QUANT_DIR / "data" / "hyperliquid_1h.db",
]

# 默认 Top 5 动态股票池 (2026-09-08 首次 14D 轮换标的)
DEFAULT_SYMBOLS = ["ARM", "MRVL", "NBIS", "SAMSUNG", "SNDK"]


# =====================================================================
# 1. 数据访问与对齐引擎
# =====================================================================

def find_available_db(explicit_path: Optional[str] = None) -> Path:
    """自动探测或校验可用 SQLite 数据库"""
    if explicit_path:
        p = Path(explicit_path)
        if p.exists():
            return p
        raise FileNotFoundError(f"指定的数据库不存在: {explicit_path}")

    for cand in DEFAULT_DB_CANDIDATES:
        if cand.exists():
            return cand
    raise FileNotFoundError("未在标准目录下找到任何可用行情数据库 (alpha_os.db / stock_perp.db)")


def load_symbol_ohlcv(db_path: Path, symbol: str, start: Optional[str] = None, end: Optional[str] = None) -> pd.DataFrame:
    """从数据库只读加载指定标的的 1H K 线，标准化为 UTC 格式"""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        df = pd.DataFrame()

        # 优先从 ohlcv_1h 读取 (alpha_os.db / hyperliquid_1h.db 统一架构)
        if "ohlcv_1h" in tables:
            clean_sym = symbol.replace("USDT", "").replace("XYZ-", "")
            query = (
                "SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h "
                "WHERE symbol IN (?, ?, ?) "
            )
            params: List[Any] = [symbol, symbol + "USDT", clean_sym]
            if start:
                query += "AND ts >= ? "
                params.append(start)
            if end:
                query += "AND ts <= ? "
                params.append(end)
            query += "ORDER BY ts ASC"
            df = pd.read_sql(query, conn, params=params)

        # 兜底旧版 stock_perp.db ohlcv 表
        if df.empty and "ohlcv" in tables:
            query = (
                "SELECT ts, symbol, open, high, low, close, volume FROM ohlcv "
                "WHERE symbol=? AND interval='1h' "
            )
            params = [symbol]
            if start:
                query += "AND ts >= ? "
                params.append(start)
            if end:
                query += "AND ts <= ? "
                params.append(end)
            query += "ORDER BY ts ASC"
            df = pd.read_sql(query, conn, params=params)

        if df.empty:
            return pd.DataFrame()

        # 标准化 ts 为统一字符串格式
        # [R03 修正] 旧库 (stock_perp.db) 的 ts 是**整型毫秒**; 不带 unit 时 pandas
        # 按纳秒解析 → 变成 1970 年 → 后续按日期过滤/去重时样本被整批丢弃。
        _num = pd.to_numeric(df["ts"], errors="coerce")
        if _num.notna().all():
            _mx = float(_num.abs().max())
            _unit = "ns" if _mx > 1e14 else ("ms" if _mx > 1e11
                                             else ("s" if _mx > 1e9 else "ns"))
            df["ts_dt"] = pd.to_datetime(_num, unit=_unit, utc=True)
        else:
            df["ts_dt"] = pd.to_datetime(df["ts"], utc=True)
        df["ts"] = df["ts_dt"].dt.strftime("%Y-%m-%d %H:%M:%S")
        for col in ["open", "high", "low", "close", "volume"]:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        df = df.drop_duplicates(subset=["ts"]).sort_values("ts").reset_index(drop=True)
        return df
    finally:
        conn.close()


def load_universe_data(db_path: Path, symbols: List[str], start: Optional[str] = None, end: Optional[str] = None) -> Dict[str, pd.DataFrame]:
    """批量加载多标的行情数据"""
    data = {}
    for sym in symbols:
        df = load_symbol_ohlcv(db_path, sym, start, end)
        if not df.empty and len(df) >= 72:
            data[sym] = df
        else:
            print(f"[WARN] 标的 {sym} 数据不足或为空 (仅 {len(df)} bars)，已跳过")
    return data


# =====================================================================
# 2. 内置经典因子库与动态注册因子适配器
# =====================================================================

def calc_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """计算相对强弱指标 RSI"""
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.rolling(window=period, min_periods=period).mean()
    avg_loss = loss.rolling(window=period, min_periods=period).mean()
    rs = avg_gain / (avg_loss + 1e-12)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi


def calc_builtin_factor(factor_name: str, df: pd.DataFrame) -> pd.Series:
    """计算内置经典 Alpha 因子"""
    close = df["close"]
    high = df["high"]
    low = df["low"]
    vol = df["volume"]

    name_lower = factor_name.lower()

    if name_lower in ("rsi_14", "rsi"):
        # RSI 均值回归反向因子: 低 RSI (超卖) 得分高，高 RSI (超买) 得分低
        rsi = calc_rsi(close, period=14)
        return 50.0 - rsi

    elif name_lower in ("momentum_24h", "mom_24"):
        # 24H 动量
        return close.pct_change(24)

    elif name_lower in ("momentum_72h", "mom_72"):
        # 72H 动量
        return close.pct_change(72)

    elif name_lower in ("reversal_12h", "rev_12"):
        # 12H 短周期反转
        return -close.pct_change(12)

    elif name_lower in ("vol_breakout_20", "bollinger_z"):
        # 20H 布林带 Z-Score 突破
        ma = close.rolling(20).mean()
        std = close.rolling(20).std()
        return (close - ma) / (std + 1e-12)

    elif name_lower in ("macd_hist", "macd"):
        # MACD 柱状体 (12, 26, 9)
        ema12 = close.ewm(span=12, adjust=False).mean()
        ema26 = close.ewm(span=26, adjust=False).mean()
        dif = ema12 - ema26
        dea = dif.ewm(span=9, adjust=False).mean()
        return dif - dea

    elif name_lower in ("vol_surge_24", "volume_surge"):
        # 成交量放大倍数
        vol_ma = vol.rolling(24).mean()
        return vol / (vol_ma + 1e-12)

    else:
        raise ValueError(f"未知的内置因子: {factor_name}")


def extract_factor_series(factor_name: str, symbol: str, df: pd.DataFrame) -> pd.Series:
    """统一提取因子序列 (对齐输入 df 索引)"""
    # 1. 检查是否在 FactorRegistry 中
    if HAVE_FACTOR_REGISTRY:
        factor_obj = FactorRegistry.get(factor_name)
        if factor_obj is not None:
            # 优先使用批量向量化接口 compute_signals_df
            if hasattr(factor_obj, "compute_signals_df"):
                sig_df = factor_obj.compute_signals_df(symbol, df)
                if sig_df is not None and "signal" in sig_df.columns:
                    # 若有连续 score 列则用 score，否则用方向信号
                    if "score" in sig_df.columns and sig_df["score"].abs().sum() > 0:
                        return sig_df["score"].fillna(0.0)
                    return sig_df["signal"].astype(float).fillna(0.0)

            # 兜底逐 Bar 模拟调用 compute_signal
            scores = []
            warmup = factor_obj.min_history_bars
            for i in range(len(df)):
                if i < warmup:
                    scores.append(0.0)
                    continue
                sub_df = df.iloc[: i + 1]
                sig = factor_obj.compute_signal(symbol, sub_df)
                if sig is not None:
                    val = float(sig.score) if sig.score != 0.0 else float(sig.direction.value)
                    scores.append(val)
                else:
                    scores.append(0.0)
            return pd.Series(scores, index=df.index)

    # 2. 检查内置经典因子
    try:
        return calc_builtin_factor(factor_name, df)
    except ValueError:
        pass

    raise ValueError(
        f"未找到因子 '{factor_name}'！已注册因子: {FactorRegistry.list_factors() if HAVE_FACTOR_REGISTRY else []}；"
        f"支持的内置因子: ['rsi_14', 'momentum_24h', 'momentum_72h', 'reversal_12h', 'vol_breakout_20', 'macd_hist', 'vol_surge_24']"
    )


try:
    from scipy import stats as sp_stats
    HAVE_SCIPY = True
except Exception:
    HAVE_SCIPY = False


# =====================================================================
# 3. 统计与量化指标计算核心 (纯纯数学实证)
# =====================================================================

def calc_spearman_rank_corr(s1: pd.Series, s2: pd.Series, min_samples: int = 5) -> float:
    """计算 Spearman 秩相关系数 (纯 NumPy 稳健实现，不依赖外部大型包)"""
    valid = (~s1.isna()) & (~s2.isna()) & np.isfinite(s1) & np.isfinite(s2)
    if valid.sum() < min_samples:
        return np.nan

    r1 = s1[valid].rank(method="average").values
    r2 = s2[valid].rank(method="average").values

    std1 = np.std(r1)
    std2 = np.std(r2)
    if std1 < 1e-12 or std2 < 1e-12:
        return 0.0

    cov = np.mean((r1 - np.mean(r1)) * (r2 - np.mean(r2)))
    return float(cov / (std1 * std2))


def calc_pearson_corr(s1: pd.Series, s2: pd.Series, min_samples: int = 5) -> float:
    """计算 Pearson 线性相关系数"""
    valid = (~s1.isna()) & (~s2.isna()) & np.isfinite(s1) & np.isfinite(s2)
    if valid.sum() < min_samples:
        return np.nan

    v1 = s1[valid].values
    v2 = s2[valid].values
    std1 = np.std(v1)
    std2 = np.std(v2)
    if std1 < 1e-12 or std2 < 1e-12:
        return 0.0

    cov = np.mean((v1 - np.mean(v1)) * (v2 - np.mean(v2)))
    return float(cov / (std1 * std2))


def t_stat_to_p_val(t_val: float, df: int) -> float:
    """计算双侧 t 检验 p-value (优先使用 scipy.stats.t，备用标准正态逼近)"""
    if math.isnan(t_val) or df <= 0:
        return 1.0
    if HAVE_SCIPY:
        return float(2.0 * sp_stats.t.sf(abs(t_val), df=df))
    # 大样本正态逼近
    z = abs(t_val)
    return float(math.erfc(z / math.sqrt(2.0)))


# =====================================================================
# 4. 因子分析器主体 (FactorAnalyzer)
# =====================================================================

class FactorAnalyzer:
    """量化因子全生命周期分析器"""

    def __init__(
        self,
        factor_name: str,
        universe_data: Dict[str, pd.DataFrame],
        horizons: List[int] = [1, 3, 6, 12, 24],
        quantiles: int = 5,
        benchmark_name: str = "dual_mode_1h",
    ):
        self.factor_name = factor_name
        self.universe_data = universe_data
        self.horizons = horizons
        self.quantiles = quantiles
        self.benchmark_name = benchmark_name

        # 结果集
        self.prepared_dfs: Dict[str, pd.DataFrame] = {}
        self.ic_results: Dict[int, Dict[str, Any]] = {}
        self.quantile_results: Dict[int, pd.DataFrame] = {}
        self.turnover_results: Dict[str, float] = {}
        self.benchmark_corr: float = np.nan

    def prepare(self) -> "FactorAnalyzer":
        """计算因子值、基准因子值与前向未来收益率序列 (严格无前视)"""
        for sym, raw_df in self.universe_data.items():
            df = raw_df.copy()

            # 1. 提取研究因子
            df["factor"] = extract_factor_series(self.factor_name, sym, df)

            # 2. 提取基准因子 (用于低相关性对冲检验)
            if self.benchmark_name and self.benchmark_name != self.factor_name:
                try:
                    df["benchmark"] = extract_factor_series(self.benchmark_name, sym, df)
                except Exception:
                    df["benchmark"] = np.nan
            else:
                df["benchmark"] = np.nan

            # 3. 计算前向收益率 (零前视: t 时刻因子由 t 收盘决定，收益在 t+1 开盘至 t+1+h 产生)
            # 严格规范: R_{t, h} = close_{t+h} / close_t - 1
            for h in self.horizons:
                df[f"fwd_ret_{h}"] = df["close"].shift(-h) / df["close"] - 1.0

            self.prepared_dfs[sym] = df
        return self

    def analyze_ic(self) -> "FactorAnalyzer":
        """计算各 Horizon 的**截面 IC 时间序列**、IC_IR 与 t 统计量

        [R01 修正] 原实现把"每个标的的全时序相关系数"当作样本:
            n = 标的数 (如 5), std 在资产之间求 → t = IC_IR × √5, df=4
            → 自由度被严重低估 (5 标的时几乎不可能显著, 200 标的时又过度乐观)。
        现改为标准截面口径:
            每个时点 t 算一次**截面** Rank IC / Pearson IC → 得长度 T 的 IC 序列
            n = T (时间序列长度), t = mean(IC_t) / std(IC_t) × √T, df = T−1
        """
        min_symbols = max(3, min(5, len(self.prepared_dfs)))   # 截面最少标的数

        for h in self.horizons:
            fwd_col = f"fwd_ret_{h}"
            frames = []
            for sym, df in self.prepared_dfs.items():
                if "ts_dt" not in df.columns or fwd_col not in df.columns:
                    continue
                d = df[["ts_dt", "factor", fwd_col]].dropna()
                if len(d) >= 20:
                    frames.append(d)
            if len(frames) < min_symbols:
                continue

            panel = pd.concat(frames, ignore_index=True)
            n_per_ts = panel.groupby("ts_dt")["factor"].transform("size")
            sub = panel[n_per_ts >= min_symbols]
            if sub.empty:
                continue
            key = sub["ts_dt"]

            def _cross_ic(use_rank: bool) -> pd.Series:
                """逐时点截面相关 (use_rank=True → Spearman = 对 pct-rank 求 Pearson)"""
                a = sub["factor"].groupby(key).rank(pct=True) if use_rank else sub["factor"]
                b = sub[fwd_col].groupby(key).rank(pct=True) if use_rank else sub[fwd_col]
                ma, mb = a.groupby(key).transform("mean"), b.groupby(key).transform("mean")
                cov = ((a - ma) * (b - mb)).groupby(key).mean()
                sa = ((a - ma) ** 2).groupby(key).mean()
                sb = ((b - mb) ** 2).groupby(key).mean()
                return (cov / np.sqrt(sa * sb + 1e-18)).replace(
                    [np.inf, -np.inf], np.nan).dropna()

            ic_ser = _cross_ic(True)
            pear_ser = _cross_ic(False)
            n_samples = int(len(ic_ser))
            if n_samples < 2:
                continue

            mean_rank_ic = float(ic_ser.mean())
            std_rank_ic = float(ic_ser.std(ddof=1))
            ic_ir = mean_rank_ic / (std_rank_ic + 1e-12)
            t_stat = ic_ir * math.sqrt(n_samples)
            p_val = t_stat_to_p_val(t_stat, n_samples - 1)
            win_rate = float((ic_ser > 0).mean())
            mean_pearson_ic = float(pear_ser.mean()) if len(pear_ser) else np.nan

            self.ic_results[h] = {
                "horizon": h,
                "rank_ic_mean": mean_rank_ic,
                "rank_ic_std": std_rank_ic,
                "ic_ir": ic_ir,
                "t_stat": t_stat,
                "p_value": p_val,
                "win_rate": win_rate,
                "pearson_ic_mean": mean_pearson_ic,
                "sample_count": n_samples,          # = 截面时点数 T
                "n_symbols": len(frames),
            }
        return self

    def analyze_quantiles(self) -> "FactorAnalyzer":
        """计算分位数收益表现 (分层单调性与多空 Spread)"""
        primary_h = 3 if 3 in self.horizons else self.horizons[0]

        # 汇总所有标的的样本
        pooled_factor = []
        pooled_ret = []

        for sym, df in self.prepared_dfs.items():
            valid = df[["factor", f"fwd_ret_{primary_h}"]].dropna()
            if len(valid) >= 20:
                pooled_factor.extend(valid["factor"].values)
                pooled_ret.extend(valid[f"fwd_ret_{primary_h}"].values)

        if len(pooled_factor) < 50:
            return self

        comb_df = pd.DataFrame({"factor": pooled_factor, "fwd_ret": pooled_ret})

        # 分割分位数 (处理重复边界)
        try:
            comb_df["quantile"] = pd.qcut(comb_df["factor"], q=self.quantiles, labels=False, duplicates="drop") + 1
        except Exception:
            # 因子值离散度极低时 (如纯 0, 1 信号)，采用 rank 划分
            comb_df["quantile"] = pd.qcut(comb_df["factor"].rank(method="first"), q=self.quantiles, labels=False) + 1

        summary = comb_df.groupby("quantile")["fwd_ret"].agg(["count", "mean", "std"]).reset_index()
        summary["mean_bps"] = summary["mean"] * 10000.0  # 基点 bps

        # 多空对冲 (Top - Bottom)
        if len(summary) >= 2:
            top_ret = summary["mean"].iloc[-1]
            bot_ret = summary["mean"].iloc[0]
            spread = top_ret - bot_ret
        else:
            spread = 0.0

        # 单调性得分 (分位数编号与收益率的秩相关)
        monotonicity = calc_spearman_rank_corr(summary["quantile"], summary["mean"], min_samples=2)

        summary.attrs["spread_bps"] = spread * 10000.0
        summary.attrs["monotonicity"] = monotonicity
        self.quantile_results[primary_h] = summary
        return self

    def analyze_turnover_and_correlation(self) -> "FactorAnalyzer":
        """计算因子自相关性 (换手率代理) 与基准正交相关性"""
        # 1. 因子一阶自相关性 (Rank Autocorrelation)
        all_autocorr = []
        all_bench_corr = []

        for sym, df in self.prepared_dfs.items():
            f = df["factor"].dropna()
            if len(f) >= 20:
                f_lag = f.shift(1)
                ac = calc_spearman_rank_corr(f, f_lag)
                if not np.isnan(ac):
                    all_autocorr.append(ac)

            if "benchmark" in df.columns:
                valid = df[["factor", "benchmark"]].dropna()
                if len(valid) >= 20:
                    bc = calc_spearman_rank_corr(valid["factor"], valid["benchmark"])
                    if not np.isnan(bc):
                        all_bench_corr.append(bc)

        self.turnover_results["rank_autocorr"] = float(np.mean(all_autocorr)) if all_autocorr else np.nan
        self.turnover_results["turnover_proxy"] = 1.0 - (self.turnover_results["rank_autocorr"] or 0.0)

        self.benchmark_corr = float(np.mean(all_bench_corr)) if all_bench_corr else np.nan
        return self

    def evaluate_gates(self) -> Dict[str, Any]:
        """四道量化准入门禁裁决"""
        h3_ic = self.ic_results.get(3)
        if not h3_ic:
            h3_ic = self.ic_results.get(self.horizons[0], {})
        rank_ic = h3_ic.get("rank_ic_mean", 0.0)
        ic_ir = h3_ic.get("ic_ir", 0.0)
        t_stat = h3_ic.get("t_stat", 0.0)

        q_summary = self.quantile_results.get(3)
        if q_summary is None or q_summary.empty:
            q_summary = self.quantile_results.get(self.horizons[0], pd.DataFrame())
        spread_bps = q_summary.attrs.get("spread_bps", 0.0) if hasattr(q_summary, "attrs") else 0.0

        # Gate 1: IC 门禁
        gate1_ic_pass = rank_ic >= 0.03 or rank_ic <= -0.03  # 允许反向因子
        gate1_ir_pass = abs(ic_ir) >= 0.50
        gate1_t_pass = abs(t_stat) >= 2.0
        # [R02 修正] 补多空利差断言: 顶底分位必须有可测的多空收益差
        # (IC 显著但分层无利差 = 纸面显著, 不可交易)
        gate1_spread_pass = abs(spread_bps) >= 5.0
        gate1_pass = (gate1_ic_pass and gate1_ir_pass
                      and gate1_t_pass and gate1_spread_pass)

        # Gate 3: 低相关性对冲门禁 (与 dual_mode_1h 相关系数 < 0.30)
        # [R02 修正] 基准缺失时**不再静默放行**: 只有"因子自己当基准"才免检,
        # 候选因子拿不到基准序列 → 判定为不通过 (UNKNOWN ≠ PASS)
        if self.benchmark_name == self.factor_name:
            gate3_pass = True
            gate3_note = "基准自身 (无需对冲检验)"
        elif np.isnan(self.benchmark_corr):
            gate3_pass = False
            gate3_note = (f"[FAIL/UNKNOWN] 基准 ({self.benchmark_name}) 序列缺失, "
                          f"无法完成正交性检验 → 不予放行")
        else:
            gate3_pass = abs(self.benchmark_corr) < 0.30
            gate3_note = f"与基准 ({self.benchmark_name}) 相关系数 r = {self.benchmark_corr:+.3f} (门禁要求 < 0.30)"

        return {
            "gate1": {
                "pass": gate1_pass,
                "rank_ic": rank_ic,
                "ic_ir": ic_ir,
                "t_stat": t_stat,
                "spread_bps": spread_bps,
                "spread_pass": gate1_spread_pass,
            },
            "gate3": {
                "pass": gate3_pass,
                "benchmark_corr": self.benchmark_corr,
                "note": gate3_note,
            },
            "overall_ready": gate1_pass and gate3_pass,
        }

    def print_summary(self):
        """控制台高密度清晰输出"""
        print("\n" + "=" * 90)
        print(f"  🔬 XNLH 因子实验室体检报告: [{self.factor_name}]")
        print(f"  资产范围: {list(self.universe_data.keys())} | 基准对标: {self.benchmark_name}")
        print("=" * 90)

        # 1. 多周期 IC 表格
        print("\n📊 【时序与截面 IC 衰减结构】:")
        print(f"  {'Horizon':<10} | {'Rank IC':<10} | {'Pearson IC':<12} | {'IC_IR':<8} | {'t-stat':<8} | {'p-value':<10} | {'胜率':<8}")
        print("  " + "-" * 78)
        for h in self.horizons:
            r = self.ic_results.get(h)
            if r:
                p_str = f"{r['p_value']:.4f}" if r["p_value"] >= 0.0001 else "<0.0001"
                print(
                    f"  {r['horizon']:<2} bars     | {r['rank_ic_mean']:>+8.4f}   | {r['pearson_ic_mean']:>+10.4f}   | {r['ic_ir']:>+6.2f} | {r['t_stat']:>6.2f} | {p_str:>8} | {r['win_rate']*100:>5.1f}%"
                )

        # 2. 分位数表现表格
        primary_h = 3 if 3 in self.horizons else self.horizons[0]
        q_summary = self.quantile_results.get(primary_h)
        if q_summary is not None and not q_summary.empty:
            print(f"\n📈 【分位数单调性检验 (Horizon = {primary_h} bars)】:")
            print(f"  {'分位分组':<10} | {'样本量':<8} | {'均值收益 (bps)':<16} | {'标准差':<10}")
            print("  " + "-" * 54)
            for _, row in q_summary.iterrows():
                print(f"  Q{int(row['quantile'])} (Low->Hi) | {int(row['count']):<8} | {row['mean_bps']:>+12.2f} bps   | {row['std']:>8.4f}")
            spread = q_summary.attrs.get("spread_bps", 0.0)
            mono = q_summary.attrs.get("monotonicity", 0.0)
            print(f"  --> 多空利差 (Q5 - Q1): {spread:>+.2f} bps | 单调性得分 (Rank Corr): {mono:>+.3f}")

        # 3. 换手率与相关性
        print("\n🔄 【换手与低相关对冲特征】:")
        ac = self.turnover_results.get("rank_autocorr", np.nan)
        tp = self.turnover_results.get("turnover_proxy", np.nan)
        print(f"  因子一阶秩自相关 (Rank AutoCorr): {ac:>+.3f} (换手率代理指标: {tp:.3f})")
        if not np.isnan(self.benchmark_corr):
            print(f"  与主力基准 ({self.benchmark_name}) 相关系数: {self.benchmark_corr:>+.3f}")

        # 4. 四道门禁裁决面板
        verdict = self.evaluate_gates()
        g1 = verdict["gate1"]
        g3 = verdict["gate3"]

        print("\n🚦 【量化四道硬门禁裁决结论】:")
        g1_flag = "[PASS ✅]" if g1["pass"] else "[FAIL ❌]"
        print(f"  Gate 1 (信息系数 IC 门禁): {g1_flag} (Rank IC = {g1['rank_ic']:+.4f} [阈值>=0.03], IC_IR = {g1['ic_ir']:+.2f} [阈值>=0.50], t = {g1['t_stat']:.2f})")

        print(f"  Gate 2 (滚动回测 OOS 门禁): [MANUAL] 需执行: python -m quant.universe.rolling_backtest --factor {self.factor_name} --days 14")

        g3_flag = "[PASS ✅]" if g3["pass"] else "[FAIL ❌]"
        print(f"  Gate 3 (低相关正交门禁): {g3_flag} ({g3['note']})")

        print(f"  Gate 4 (两周影子运行门禁): [SHADOW] 需完成两周云端无资金融资测试")

        print("-" * 90)
        if verdict["overall_ready"]:
            print(f"  🎉 综合结论: [{self.factor_name}] 已跑通核心数理门禁 (Gate 1 & Gate 3)！具备准入第二阶段滚动盲测资格。")
        else:
            print(f"  ⚠️ 综合结论: [{self.factor_name}] 未完全达到门禁阈值，建议优化特征或作为弱相关特征组合使用。")
        print("=" * 90 + "\n")

    def export_markdown_report(self, report_path: Path):
        """生成详细 Markdown 报告"""
        report_path.parent.mkdir(parents=True, exist_ok=True)
        primary_h = 3 if 3 in self.horizons else self.horizons[0]
        verdict = self.evaluate_gates()
        g1 = verdict["gate1"]
        g3 = verdict["gate3"]

        lines = [
            f"# XNLH 因子研究分析报告: `{self.factor_name}`",
            "",
            f"- **评估标的**: `{', '.join(self.universe_data.keys())}`",
            f"- **基准对标**: `{self.benchmark_name}`",
            f"- **生成时间**: `{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}`",
            f"- **准入判定**: `{'PASS' if verdict['overall_ready'] else 'REVIEW/FAIL'}`",
            "",
            "---",
            "",
            "## 1. 核心量化门禁结论",
            "",
            "| 门禁代号 | 检验项目 | 测得数值 | 准入门禁标准 | 结论 |",
            "|:---:|:---|:---:|:---:|:---:|",
            f"| **Gate 1** | Rank IC 均值 | `{g1['rank_ic']:+.4f}` | $\\ge 0.03$ | `{'PASS ✅' if abs(g1['rank_ic']) >= 0.03 else 'FAIL ❌'}` |",
            f"| **Gate 1** | IC_IR 信息比率 | `{g1['ic_ir']:+.2f}` | $\\ge 0.50$ | `{'PASS ✅' if abs(g1['ic_ir']) >= 0.50 else 'FAIL ❌'}` |",
            f"| **Gate 1** | t 统计量 (p 值) | `{g1['t_stat']:.2f}` | $\\ge 2.0$ | `{'PASS ✅' if abs(g1['t_stat']) >= 2.0 else 'FAIL ❌'}` |",
            f"| **Gate 3** | 基准相关性 ($r$) | `{g3['benchmark_corr']:+.3f}` | $< 0.30$ | `{'PASS ✅' if g3['pass'] else 'FAIL ❌'}` |",
            "",
            "---",
            "",
            "## 2. 多周期 IC 衰减结构",
            "",
            "| Horizon (Bar) | Rank IC | Pearson IC | IC_IR | t-stat | p-value | 胜率 |",
            "|:---:|:---:|:---:|:---:|:---:|:---:|:---:|",
        ]

        for h in self.horizons:
            r = self.ic_results.get(h)
            if r:
                p_str = f"{r['p_value']:.4f}" if r["p_value"] >= 0.0001 else "<0.0001"
                lines.append(f"| {r['horizon']}h | `{r['rank_ic_mean']:>+8.4f}` | `{r['pearson_ic_mean']:>+8.4f}` | `{r['ic_ir']:>+6.2f}` | `{r['t_stat']:>6.2f}` | `{p_str}` | `{r['win_rate']*100:.1f}%` |")

        lines.extend([
            "",
            "---",
            "",
            f"## 3. 分位数收益检验 (Horizon = {primary_h}h)",
            "",
        ])

        q_summary = self.quantile_results.get(primary_h)
        if q_summary is not None and not q_summary.empty:
            lines.extend([
                "| 分位数分组 | 样本量 | 均值收益 (bps) | 标准差 |",
                "|:---:|:---:|:---:|:---:|",
            ])
            for _, row in q_summary.iterrows():
                lines.append(f"| Q{int(row['quantile'])} | {int(row['count'])} | `{row['mean_bps']:>+8.2f} bps` | `{row['std']:.4f}` |")
            spread = q_summary.attrs.get("spread_bps", 0.0)
            mono = q_summary.attrs.get("monotonicity", 0.0)
            lines.extend([
                "",
                f"- **多空利差 (Q5 - Q1)**: `{spread:>+.2f} bps`",
                f"- **单调性秩得分**: `{mono:>+.3f}`",
            ])

        lines.extend([
            "",
            "---",
            "",
            "## 4. 下一步研发行动指南",
            "",
            "1. 若 Gate 1 与 Gate 3 通过，立即执行 14 天全自动滚动走步回测验证 Gate 2：",
            "   ```bash",
            f"   python -m quant.universe.rolling_backtest --factor {self.factor_name} --days 14 --mode v2",
            "   ```",
            "2. 验证年化 Sharpe $\\ge 1.50$ 且 MDD $\\le 12%$ 后，将因子封装为独立文件放置于 `quant/trading/factors/`，完成注册闭环。",
            "",
        ])

        report_path.write_text("\n".join(lines), encoding="utf-8")
        print(f"📄 Markdown 研究报告已成功导出至: {report_path}")


# =====================================================================
# 5. 命令行交互入口
# =====================================================================

def parse_args():
    parser = argparse.ArgumentParser(description="XNLH Factor Lab — 量化因子准入与分析实验室")
    parser.add_argument("--factor", type=str, default="dual_mode_1h", help="要评估的因子名称 (默认: dual_mode_1h)")
    parser.add_argument("--symbols", type=str, default=",".join(DEFAULT_SYMBOLS), help="评估标的 (逗号分隔，如: ARM,MRVL,NBIS,SAMSUNG,SNDK)")
    parser.add_argument("--db", type=str, default=None, help="指定 SQLite 数据库路径 (默认自动探测)")
    parser.add_argument("--horizons", type=str, default="1,3,6,12,24", help="前向预测周期 (逗号分隔，默认: 1,3,6,12,24)")
    parser.add_argument("--quantiles", type=int, default=5, help="分位数划分数量 (默认: 5)")
    parser.add_argument("--benchmark", type=str, default="dual_mode_1h", help="对标基准因子 (默认: dual_mode_1h)")
    parser.add_argument("--start", type=str, default=None, help="起始时间 (如: 2026-06-01)")
    parser.add_argument("--end", type=str, default=None, help="结束时间 (如: 2026-09-09)")
    parser.add_argument("--report", type=str, default=None, help="输出 Markdown 报告路径")
    return parser.parse_args()


def main():
    args = parse_args()
    db_path = find_available_db(args.db)
    symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    horizons = [int(h.strip()) for h in args.horizons.split(",") if h.strip()]

    print(f"🚀 启动 XNLH Factor Lab...")
    print(f"  • 数据源: {db_path}")
    print(f"  • 标的池: {symbols}")
    print(f"  • 评估因子: {args.factor}")
    print(f"  • 前向周期: {horizons} bars")

    # 1. 加载行情
    universe_data = load_universe_data(db_path, symbols, args.start, args.end)
    if not universe_data:
        print("❌ 未加载到任何有效标的行情，程序终止。")
        sys.exit(1)

    # 2. 运行因子分析
    analyzer = FactorAnalyzer(
        factor_name=args.factor,
        universe_data=universe_data,
        horizons=horizons,
        quantiles=args.quantiles,
        benchmark_name=args.benchmark,
    )

    analyzer.prepare()
    analyzer.analyze_ic()
    analyzer.analyze_quantiles()
    analyzer.analyze_turnover_and_correlation()

    # 3. 输出汇总
    analyzer.print_summary()

    # 4. 导出报告 (如果指定)
    if args.report:
        analyzer.export_markdown_report(Path(args.report))


if __name__ == "__main__":
    main()
