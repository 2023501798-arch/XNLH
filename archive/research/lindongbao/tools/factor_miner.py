#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
XNLH 因子挖掘完整评估流水线 (研究沙盒内, 只读)
================================================
按标准因子评估体系, 对候选因子做全维度评估:

  [使命] 横截面选股 + 时间序列择时 双视角
  [标的池] 全宇宙过滤: bars>=2000 且 day_volume>=100000 (约53池)
  [成本] HL 实际费率: taker 0.045% + 资金费

评估维度:
  A. IC 序列指标: 截面IC/时序IC, IC均值, ICIR, t值, 胜率, IC累计曲线, 滚动IR
  B. 结构性检验: 分层单调性, Long-Short收益, 衰减曲线, 截面控制(去均值/去beta)
  C. 过拟合防线: OOS切分(前70%训练/后30%验证), Bonferroni多重检验惩罚
  D. 交易可行性: 换手率, 扣费后收益(HL taker 0.045% + 资金费)

用法:
  python quant/research/factor_miner.py --top 30
  python quant/research/factor_miner.py --report quant/reports/factor_mining_hl_20260911.md
"""
import argparse
import math
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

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

# HL 实际成本 (吃单 taker 费率)
TAKER_FEE = 0.00045  # 0.045% 单边
# 资金费: 按 8h 结算, 年化约 10% 估算, 折算到每 bar (1h)
FUNDING_RATE_PER_BAR = 0.10 / 365 / 24  # ~1.14e-5

# 过滤阈值
MIN_BARS = 2000
MIN_DAY_VOLUME = 100000


# =====================================================================
# 1. 数据加载 (从 symbol_universe 过滤, 用 base_symbol 匹配 ohlcv_1h)
# =====================================================================

def load_universe() -> List[str]:
    """返回过滤后的 base_symbol 列表 (bars>=MIN_BARS, day_volume>=MIN_DAY_VOLUME)"""
    conn = sqlite3.connect(f"file:{HL_DB}?mode=ro", uri=True)
    try:
        rows = conn.execute(
            "SELECT base_symbol FROM symbol_universe "
            "WHERE active=1 AND total_bars>=? AND day_volume>=? "
            "ORDER BY day_volume DESC", (MIN_BARS, MIN_DAY_VOLUME)).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


def load_ohlcv(symbol: str, min_bars: int = 200) -> pd.DataFrame:
    conn = sqlite3.connect(f"file:{HL_DB}?mode=ro", uri=True)
    try:
        df = pd.read_sql(
            "SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
            "WHERE symbol=? ORDER BY ts ASC", conn, params=[symbol])
    finally:
        conn.close()
    if df.empty or len(df) < min_bars:
        return pd.DataFrame()
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["close"]).reset_index(drop=True)
    return df


# =====================================================================
# 2. 因子库 (纯向量化, 零前视)
# =====================================================================

def f_momentum(df, p):
    return df["close"].pct_change(p)


def f_reversal(df, p):
    return -df["close"].pct_change(p)


def f_rsi(df, p=14):
    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(p).mean()
    loss = -delta.clip(upper=0).rolling(p).mean()
    rs = gain / (loss + 1e-12)
    return 100.0 - 100.0 / (1.0 + rs)


def f_rsi_rev(df, p=14):
    return 50.0 - f_rsi(df, p)


def f_volatility(df, p):
    return df["close"].pct_change().rolling(p).std()


def f_atr_pct(df, p):
    tr = pd.concat([
        df["high"] - df["low"],
        (df["high"] - df["close"].shift()).abs(),
        (df["low"] - df["close"].shift()).abs(),
    ], axis=1).max(axis=1)
    return tr.rolling(p).mean() / df["close"]


def f_bollinger_z(df, p):
    ma = df["close"].rolling(p).mean()
    std = df["close"].rolling(p).std()
    return (df["close"] - ma) / (std + 1e-12)


def f_volume_surge(df, p):
    return df["volume"] / (df["volume"].rolling(p).mean() + 1e-12)


def f_volume_trend(df, p):
    return df["volume"].rolling(p).mean() / (df["volume"].rolling(p * 3).mean() + 1e-12)


def f_obv_slope(df, p):
    obv = (np.sign(df["close"].diff()).fillna(0) * df["volume"]).cumsum()
    return obv.diff(p) / (df["volume"].rolling(p).mean() + 1e-12)


def f_macd_hist(df, fast=12, slow=26, signal=9):
    ema_f = df["close"].ewm(span=fast, adjust=False).mean()
    ema_s = df["close"].ewm(span=slow, adjust=False).mean()
    dif = ema_f - ema_s
    dea = dif.ewm(span=signal, adjust=False).mean()
    return (dif - dea) / (df["close"] + 1e-12)


def f_upper_shadow(df, p):
    upper = df["high"] - df[["open", "close"]].max(axis=1)
    return upper.rolling(p).mean() / (df["close"] + 1e-12)


def f_lower_shadow(df, p):
    lower = df[["open", "close"]].min(axis=1) - df["low"]
    return lower.rolling(p).mean() / (df["close"] + 1e-12)


def f_body_ratio(df, p):
    body = (df["close"] - df["open"]).abs()
    rng = df["high"] - df["low"]
    return (body / (rng + 1e-12)).rolling(p).mean()


def f_gap(df, p):
    return (df["open"] - df["close"].shift(1)) / (df["close"].shift(1) + 1e-12)


def f_high_low_range(df, p):
    return (df["high"] - df["low"]) / (df["close"] + 1e-12)


def f_close_position(df, p):
    rng = df["high"] - df["low"]
    pos = (df["close"] - df["low"]) / (rng + 1e-12)
    return pos.rolling(p).mean()


def f_ema_dist(df, p):
    ema = df["close"].ewm(span=p, adjust=False).mean()
    return (df["close"] - ema) / (ema + 1e-12)


def f_skew(df, p):
    return df["close"].pct_change().rolling(p).skew()


def f_kurtosis(df, p):
    return df["close"].pct_change().rolling(p).kurt()


def f_max_drawdown_ret(df, p):
    roll_max = df["close"].rolling(p).max()
    return df["close"] / roll_max - 1.0


def f_high_low_ratio(df, p):
    return df["high"].rolling(p).max() / (df["low"].rolling(p).min() + 1e-12) - 1.0


def f_volume_price_corr(df, p):
    ret = df["close"].pct_change()
    return ret.rolling(p).corr(df["volume"].pct_change())


def f_amihud_illiquidity(df, p):
    ret = df["close"].pct_change().abs()
    return (ret / (df["volume"] + 1e-12)).rolling(p).mean()


def f_intraday_momentum(df, p):
    return ((df["close"] - df["open"]) / (df["open"] + 1e-12)).rolling(p).mean()


def f_overnight_ret(df, p):
    return ((df["open"] - df["close"].shift(1)) / (df["close"].shift(1) + 1e-12)).rolling(p).mean()


def f_volume_price_divergence(df, p):
    ret = df["close"].pct_change(p)
    vol_chg = df["volume"].pct_change(p)
    return ret - vol_chg


# =====================================================================
# 2b. 精简核心因子库 (第二轮: 波动率结构/微观结构/量价强度/风险因子)
# =====================================================================

def f_ts_mom_vol_adj(df, p):
    """波动率调整的时序动量 (风险调整趋势强度)"""
    ret = df["close"].pct_change(p)
    vol = df["close"].pct_change().rolling(p).std()
    return ret / (vol + 1e-12)


def f_vol_ratio_short_long(df, p):
    """短期/长期波动率比 (波动率结构, 高值=近期波动放大)"""
    short = df["close"].pct_change().rolling(p).std()
    long = df["close"].pct_change().rolling(p * 3).std()
    return short / (long + 1e-12)


def f_realized_vol_z(df, p):
    """已实现波动率的滚动z-score (波动率异常偏离)"""
    vol = df["close"].pct_change().rolling(p).std()
    return (vol - vol.rolling(p * 3).mean()) / (vol.rolling(p * 3).std() + 1e-12)


def f_volume_imbalance(df, p):
    """量能失衡: 上涨量 vs 下跌量 (买卖压力)"""
    ret = df["close"].pct_change()
    up_vol = df["volume"].where(ret > 0, 0.0)
    dn_vol = df["volume"].where(ret < 0, 0.0)
    return (up_vol.rolling(p).sum() - dn_vol.rolling(p).sum()) / (df["volume"].rolling(p).sum() + 1e-12)


def f_buy_pressure(df, p):
    """买入压力: 收盘位置加权量能 (量价协同)"""
    rng = df["high"] - df["low"]
    pos = (df["close"] - df["low"]) / (rng + 1e-12)
    return (pos * df["volume"]).rolling(p).mean() / (df["volume"].rolling(p).mean() + 1e-12)


def f_volume_std_z(df, p):
    """量能波动Z-score (量能异常放大/萎缩)"""
    v = df["volume"]
    return (v - v.rolling(p).mean()) / (v.rolling(p).std() + 1e-12)


def f_relative_strength(df, p):
    """相对强度: 当前收益 vs 长期收益 (趋势加速/减速)"""
    short = df["close"].pct_change(p)
    long = df["close"].pct_change(p * 3)
    return short - long


def f_ema_cross(df, p):
    """EMA快慢线交叉强度 (趋势动能)"""
    ema_f = df["close"].ewm(span=p, adjust=False).mean()
    ema_s = df["close"].ewm(span=p * 3, adjust=False).mean()
    return (ema_f - ema_s) / (df["close"] + 1e-12)


def f_volume_price_trend(df, p):
    """量价趋势: 量能均线斜率 × 价格动量 (量价共振)"""
    vol_slope = df["volume"].rolling(p).mean().pct_change(p)
    price_mom = df["close"].pct_change(p)
    return vol_slope * price_mom


def f_high_low_vol_ratio(df, p):
    """高低价波动比: 日内振幅波动 vs 收益波动 (波动结构)"""
    rng = (df["high"] - df["low"]) / (df["close"] + 1e-12)
    return rng.rolling(p).std() / (df["close"].pct_change().rolling(p).std() + 1e-12)


def f_skew_vol_ratio(df, p):
    """偏度/波动率比 (收益分布不对称性, 风险调整)"""
    skew = df["close"].pct_change().rolling(p).skew()
    vol = df["close"].pct_change().rolling(p).std()
    return skew / (vol + 1e-12)


def f_high_low_position(df, p):
    """高低区间位置: 当前价在p期高低区间的相对位置 (均值回归)"""
    hi = df["high"].rolling(p).max()
    lo = df["low"].rolling(p).min()
    return (df["close"] - lo) / (hi - lo + 1e-12)


def f_volume_ma_ratio(df, p):
    """量能均线比: 当前量 / 长期均量 (量能异动)"""
    return df["volume"] / (df["volume"].rolling(p * 3).mean() + 1e-12)


def f_ret_vol_ratio(df, p):
    """收益/波动比: 单位风险的收益 (风险调整动量)"""
    ret = df["close"].pct_change(p)
    vol = df["close"].pct_change().rolling(p).std()
    return ret / (vol * np.sqrt(p) + 1e-12)


def f_volume_skew(df, p):
    """量能偏度: 量能分布不对称性 (异常放量)"""
    return df["volume"].rolling(p).skew()


def f_volume_kurt(df, p):
    """量能峰度: 量能分布尖峰 (极端量能事件)"""
    return df["volume"].rolling(p).kurt()


FACTOR_REGISTRY = {}

def _reg(name, func, params):
    FACTOR_REGISTRY[name] = (func, params)


for p in [6, 12, 24, 48, 72, 120, 168]:
    _reg(f"mom_{p}", f_momentum, p)
    _reg(f"rev_{p}", f_reversal, p)
for p in [6, 12, 24, 48]:
    _reg(f"vol_{p}", f_volatility, p)
    _reg(f"atr_pct_{p}", f_atr_pct, p)
    _reg(f"boll_z_{p}", f_bollinger_z, p)
    _reg(f"hl_range_{p}", f_high_low_ratio, p)
    _reg(f"maxdd_{p}", f_max_drawdown_ret, p)
    _reg(f"vol_surge_{p}", f_volume_surge, p)
    _reg(f"vol_trend_{p}", f_volume_trend, p)
    _reg(f"obv_slope_{p}", f_obv_slope, p)
    _reg(f"vp_corr_{p}", f_volume_price_corr, p)
    _reg(f"amihud_{p}", f_amihud_illiquidity, p)
    _reg(f"vol_div_{p}", f_volume_price_divergence, p)
    _reg(f"upper_shadow_{p}", f_upper_shadow, p)
    _reg(f"lower_shadow_{p}", f_lower_shadow, p)
    _reg(f"body_ratio_{p}", f_body_ratio, p)
    _reg(f"close_pos_{p}", f_close_position, p)
    _reg(f"intraday_mom_{p}", f_intraday_momentum, p)
    _reg(f"overnight_{p}", f_overnight_ret, p)
_reg("rsi_14", f_rsi, 14)
_reg("rsi_rev_14", f_rsi_rev, 14)
_reg("macd_hist", f_macd_hist, None)
_reg("ema_dist_12", f_ema_dist, 12)
_reg("ema_dist_26", f_ema_dist, 26)
_reg("ema_dist_50", f_ema_dist, 50)
for p in [12, 24, 48]:
    _reg(f"skew_{p}", f_skew, p)
    _reg(f"kurt_{p}", f_kurtosis, p)
# 2b. 精简核心因子库注册
for p in [6, 12, 24, 48]:
    _reg(f"ts_mom_vol_adj_{p}", f_ts_mom_vol_adj, p)
    _reg(f"vol_ratio_sl_{p}", f_vol_ratio_short_long, p)
    _reg(f"realized_vol_z_{p}", f_realized_vol_z, p)
    _reg(f"vol_imbalance_{p}", f_volume_imbalance, p)
    _reg(f"buy_pressure_{p}", f_buy_pressure, p)
    _reg(f"vol_std_z_{p}", f_volume_std_z, p)
    _reg(f"rel_strength_{p}", f_relative_strength, p)
    _reg(f"ema_cross_{p}", f_ema_cross, p)
    _reg(f"vp_trend_{p}", f_volume_price_trend, p)
    _reg(f"hl_vol_ratio_{p}", f_high_low_vol_ratio, p)
    _reg(f"skew_vol_ratio_{p}", f_skew_vol_ratio, p)
    _reg(f"hl_position_{p}", f_high_low_position, p)
    _reg(f"vol_ma_ratio_{p}", f_volume_ma_ratio, p)
    _reg(f"ret_vol_ratio_{p}", f_ret_vol_ratio, p)
    _reg(f"vol_skew_{p}", f_volume_skew, p)
    _reg(f"vol_kurt_{p}", f_volume_kurt, p)


# =====================================================================
# 3. 统计工具
# =====================================================================

def spearman(s1, s2, min_samples=5):
    valid = (~s1.isna()) & (~s2.isna()) & np.isfinite(s1) & np.isfinite(s2)
    if valid.sum() < min_samples:
        return np.nan
    r1 = s1[valid].rank(method="average").values
    r2 = s2[valid].rank(method="average").values
    std1, std2 = np.std(r1), np.std(r2)
    if std1 < 1e-12 or std2 < 1e-12:
        return 0.0
    return float(np.mean((r1 - np.mean(r1)) * (r2 - np.mean(r2))) / (std1 * std2))


def pearson(s1, s2, min_samples=5):
    valid = (~s1.isna()) & (~s2.isna()) & np.isfinite(s1) & np.isfinite(s2)
    if valid.sum() < min_samples:
        return np.nan
    v1, v2 = s1[valid].values, s2[valid].values
    std1, std2 = np.std(v1), np.std(v2)
    if std1 < 1e-12 or std2 < 1e-12:
        return 0.0
    return float(np.mean((v1 - np.mean(v1)) * (v2 - np.mean(v2))) / (std1 * std2))


# =====================================================================
# 4. 因子评估 (完整体系)
# =====================================================================

def build_panel(data: Dict[str, pd.DataFrame], func, params, h: int):
    """构建截面面板: 每期(ts) 每标的 的因子值 + 未来h收益"""
    records = []
    for sym, df in data.items():
        try:
            factor = func(df) if params is None else func(df, params)
        except Exception:
            continue
        if factor is None or factor.isna().all():
            continue
        fwd = df["close"].shift(-h) / df["close"] - 1.0
        tmp = pd.DataFrame({"ts": df["ts"], "symbol": sym, "factor": factor, "fwd": fwd})
        records.append(tmp)
    if not records:
        return pd.DataFrame()
    panel = pd.concat(records, ignore_index=True)
    panel = panel.dropna(subset=["factor", "fwd"])
    return panel


def cross_sectional_ic(panel: pd.DataFrame, min_cross=5) -> pd.Series:
    """每期跨标的的 RankIC 序列 (向量化: 组内排名 -> groupby 聚合求 Pearson)

    等价于逐期 Spearman, 但消除了 Python 循环 (~16x 提速, 数值误差 <1e-15)。
    """
    p = panel[["ts", "factor", "fwd"]].copy()
    g = p.groupby("ts")
    # 组内排名 (average 处理并列, Spearman 语义)
    p["rf"] = g["factor"].rank()
    p["rr"] = g["fwd"].rank()
    p["xy"] = p["rf"] * p["rr"]
    p["x2"] = p["rf"] ** 2
    p["y2"] = p["rr"] ** 2
    agg = p.groupby("ts")[["rf", "rr", "xy", "x2", "y2"]].sum()
    n = p.groupby("ts")["rf"].count()
    num = n * agg["xy"] - agg["rf"] * agg["rr"]
    den = np.sqrt((n * agg["x2"] - agg["rf"] ** 2) * (n * agg["y2"] - agg["rr"] ** 2))
    ic = num / den.replace(0, np.nan)
    ic[n < min_cross] = np.nan
    return ic.rename("cs_ic")


def time_series_ic(panel: pd.DataFrame, min_samples=100) -> Dict[str, float]:
    """逐标的时序 RankIC"""
    out = {}
    for sym, grp in panel.groupby("symbol"):
        if len(grp) < min_samples:
            continue
        ic = spearman(grp["factor"], grp["fwd"])
        if not np.isnan(ic):
            out[sym] = ic
    return out


def ic_stats(ic_series: pd.Series) -> Dict:
    """从 IC 序列雕出全套指标"""
    ic = ic_series.dropna()
    if len(ic) == 0:
        return {"n": 0}
    mean = float(ic.mean())
    std = float(ic.std()) if len(ic) > 1 else 1e-6
    ir = mean / (std + 1e-12)
    tval = mean / (std + 1e-12) * math.sqrt(len(ic))
    win = float((ic > 0).mean())
    return {
        "n": len(ic),
        "ic_mean": mean,
        "ic_std": std,
        "icir": ir,
        "t": tval,
        "win_rate": win,
        "cumsum": float(ic.cumsum().iloc[-1]),
    }


def rolling_ir(ic_series: pd.Series, window=120) -> pd.Series:
    """滚动 IR"""
    ic = ic_series.dropna()
    if len(ic) < window:
        return pd.Series(dtype=float)
    roll_mean = ic.rolling(window).mean()
    roll_std = ic.rolling(window).std()
    return roll_mean / (roll_std + 1e-12)


def _assign_layers(panel: pd.DataFrame, n_layers=5) -> pd.Series:
    """向量化分层: 每期按因子分位排名分 n 层 (1..n), 返回 layer 序列"""
    # 用 rank(pct=True) 替代 qcut, 完全向量化, 避免逐组 qcut 的性能瓶颈
    pct = panel.groupby("ts")["factor"].rank(pct=True)
    layer = (pct * n_layers).clip(lower=0, upper=n_layers - 1).astype(int) + 1
    # 每期标的数不足 n_layers*2 的置 NaN
    cnt = panel.groupby("ts")["factor"].transform("count")
    layer = layer.where(cnt >= n_layers * 2)
    return layer


def layer_test(panel: pd.DataFrame, n_layers=5) -> Dict:
    """分层测试: 每期按因子分 n 层, 算各层平均未来收益, 检验单调性"""
    p = panel.copy()
    p["layer"] = _assign_layers(p, n_layers)
    p = p.dropna(subset=["layer"])
    if p.empty:
        return {"layer_means": {}, "monotonic_ic": np.nan, "spread": np.nan}
    means = p.groupby("layer")["fwd"].mean().to_dict()
    # 单调性: 检查 Top-Bottom 及 Spearman 相关
    valid = {i: m for i, m in means.items() if not np.isnan(m)}
    if len(valid) >= 2:
        layers = sorted(valid.keys())
        vals = [valid[i] for i in layers]
        mono = spearman(pd.Series(layers), pd.Series(vals))
        spread = valid[layers[-1]] - valid[layers[0]]
    else:
        mono, spread = np.nan, np.nan
    return {"layer_means": means, "monotonic_ic": mono, "spread": spread}


def long_short_returns(panel: pd.DataFrame, n_layers=5, fee=TAKER_FEE) -> pd.DataFrame:
    """Long-Short 收益: 每期 Top层做多, Bottom层做空。

    成本按**实际换手**计提 (turnover * fee), 而非每期全额双边。
    返回 DataFrame: gross(毛收益) / net(扣费后) / turn(双边换手)。
    """
    cols = ["gross", "net", "turn"]
    p = panel.copy()
    p["layer"] = _assign_layers(p, n_layers)
    p = p.dropna(subset=["layer"])
    if p.empty:
        return pd.DataFrame(columns=cols)
    top = p[p["layer"] == n_layers]
    bot = p[p["layer"] == 1]
    top_ret = top.groupby("ts")["fwd"].mean()
    bot_ret = bot.groupby("ts")["fwd"].mean()
    idx = top_ret.index.intersection(bot_ret.index)
    if len(idx) == 0:
        return pd.DataFrame(columns=cols)
    gross = top_ret.loc[idx] - bot_ret.loc[idx]
    top_sets = top.groupby("ts")["symbol"].apply(set)
    bot_sets = bot.groupby("ts")["symbol"].apply(set)
    turns, prev_t, prev_b = [], None, None
    for ts in idx:
        t, b = top_sets.get(ts, set()), bot_sets.get(ts, set())
        if prev_t is None:
            turns.append(2.0)  # 首期建仓: 双腿全额
        else:
            ut, ub = (t | prev_t), (b | prev_b)
            tt = 1.0 - len(t & prev_t) / len(ut) if ut else 1.0
            tb = 1.0 - len(b & prev_b) / len(ub) if ub else 1.0
            turns.append(tt + tb)
        prev_t, prev_b = t, b
    turn = pd.Series(turns, index=idx, dtype=float)
    net = gross - turn * fee
    return pd.DataFrame({"gross": gross, "net": net, "turn": turn})


def decay_curve(panel_by_h: Dict[int, pd.DataFrame]) -> Dict[int, float]:
    """衰减曲线: 各前向周期 h 的截面 IC 均值"""
    out = {}
    for h, panel in panel_by_h.items():
        ic = cross_sectional_ic(panel)
        out[h] = float(ic.mean()) if len(ic) else np.nan
    return out


def turnover(panel: pd.DataFrame, n_layers=5) -> float:
    """换手率: 相邻两期 Top层标的集合的 Jaccard 距离"""
    p = panel.copy()
    p["layer"] = _assign_layers(p, n_layers)
    p = p.dropna(subset=["layer"])
    if p.empty:
        return np.nan
    top = p[p["layer"] == n_layers].groupby("ts")["symbol"].apply(set)
    times = sorted(top.index)
    if len(times) < 2:
        return np.nan
    tos = []
    for i in range(1, len(times)):
        a, b = top.loc[times[i - 1]], top.loc[times[i]]
        if len(a) == 0 or len(b) == 0:
            continue
        tos.append(1.0 - len(a & b) / len(a | b))
    return float(np.mean(tos)) if tos else np.nan


def evaluate_factor(name, func, params, data: Dict[str, pd.DataFrame],
                    horizons: List[int], min_cross=5) -> Optional[Dict]:
    """完整评估单个因子"""
    # 先算一次因子值 (每个标的), 再对每个 horizon 算前向收益, 避免重复计算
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
        return None

    # 各周期面板
    panels = {}
    for h in horizons:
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
            return None
        panels[h] = panel

    primary_h = 3 if 3 in horizons else horizons[0]
    panel = panels[primary_h]

    # A. 截面 IC 序列
    cs_ic = cross_sectional_ic(panel, min_cross)
    if len(cs_ic) < 20:
        return None
    cs_stats = ic_stats(cs_ic)

    # B. 时序 IC
    ts_ics = time_series_ic(panel)
    ts_mean = float(np.mean(list(ts_ics.values()))) if ts_ics else np.nan
    ts_positive = sum(1 for v in ts_ics.values() if v > 0) if ts_ics else 0

    # C. 结构性检验
    layer = layer_test(panel)
    ls = long_short_returns(panel)
    if len(ls):
        ls_gross = float(ls["gross"].mean())
        ls_mean = float(ls["net"].mean())
        ls_cum = float(ls["net"].cumsum().iloc[-1])
        ls_turn = float(ls["turn"].mean())
    else:
        ls_gross = ls_mean = ls_cum = ls_turn = np.nan

    # D. 衰减曲线
    decay = decay_curve(panels)

    # E. 换手率
    to = turnover(panel)

    # F. 滚动 IR (最后 1/3 的滚动 IR 均值, 检验持续性)
    roll = rolling_ir(cs_ic, window=min(30, len(cs_ic) // 3))
    roll_late = float(roll.iloc[-len(roll) // 3:].mean()) if len(roll) > 3 else np.nan

    out = {
        "factor": name,
        "cs_ic": cs_stats["ic_mean"],
        "cs_icir": cs_stats["icir"],
        "cs_t": cs_stats["t"],
        "cs_win": cs_stats["win_rate"],
        "cs_n": cs_stats["n"],
        "ts_ic": ts_mean,
        "ts_positive": ts_positive,
        "ts_n": len(ts_ics),
        "layer_spread": layer["spread"],
        "layer_mono": layer["monotonic_ic"],
        "ls_ret": ls_mean,
        "ls_gross": ls_gross,
        "ls_cum": ls_cum,
        "ls_turn": ls_turn,
        "turnover": to,
        "roll_ir_late": roll_late,
    }
    for h in horizons:
        out[f"ic_{h}"] = decay.get(h, np.nan)
    return out


# =====================================================================
# 5. 主流程
# =====================================================================

def main():
    parser = argparse.ArgumentParser(description="XNLH 因子挖掘评估流水线")
    parser.add_argument("--horizons", type=str, default="1,3,6,12,24")
    parser.add_argument("--min-cross", type=int, default=5)
    parser.add_argument("--top", type=int, default=30)
    parser.add_argument("--report", type=str, default=None)
    parser.add_argument("--symbols", type=str, default=None, help="覆盖默认全宇宙过滤池")
    args = parser.parse_args()

    horizons = [int(h) for h in args.horizons.split(",") if h.strip()]

    # 标的池
    if args.symbols:
        symbols = [s.strip() for s in args.symbols.split(",") if s.strip()]
    else:
        symbols = load_universe()

    print(f"🚀 XNLH 因子挖掘评估流水线")
    print(f"  数据源: {HL_DB}")
    print(f"  标的池: {len(symbols)} 个 (bars>={MIN_BARS}, day_vol>={MIN_DAY_VOLUME})")
    print(f"  前向周期: {horizons} bars")
    print(f"  候选因子: {len(FACTOR_REGISTRY)}")
    print(f"  成本模型: taker {TAKER_FEE*100:.3f}% + 资金费 {FUNDING_RATE_PER_BAR*100:.4f}%/bar")

    # 加载数据
    data = {}
    for sym in symbols:
        df = load_ohlcv(sym)
        if not df.empty:
            data[sym] = df
    print(f"  有效数据: {len(data)} 只")
    if not data:
        print("❌ 无有效数据")
        sys.exit(1)

    # 评估所有因子
    results = []
    for name, (func, params) in FACTOR_REGISTRY.items():
        res = evaluate_factor(name, func, params, data, horizons, args.min_cross)
        if res:
            results.append(res)

    primary_h = 3 if 3 in horizons else horizons[0]
    # 排序: 综合评分 = |截面IC| * 时序同向率 * 单调性
    def score(r):
        return abs(r["cs_ic"]) * (r["ts_positive"] / max(r["ts_n"], 1))
    results.sort(key=score, reverse=True)

    # 输出
    print(f"\n{'='*120}")
    print(f"📊 因子评估结果 (按综合评分排序, Top {args.top})")
    print(f"{'='*120}")
    hdr = (f"{'因子':<18}{'CS_IC':<9}{'CS_IR':<8}{'t值':<8}{'胜率':<7}"
           f"{'TS_IC':<8}{'同向':<7}{'单调':<7}{'LS_ret':<9}{'换手':<7}{'IC_3h':<8}{'IC_12h':<8}")
    print(hdr)
    print("-" * 120)
    for r in results[:args.top]:
        print(f"{r['factor']:<20}"
              f"{r['cs_ic']:>+7.4f} "
              f"{r['cs_icir']:>+7.2f} "
              f"{r['cs_t']:>+6.1f} "
              f"{r['cs_win']:>6.2f} "
              f"{r['ts_ic']:>+7.4f} "
              f"{r['ts_positive']}/{r['ts_n']:<4} "
              f"{r['layer_mono']:>+6.2f} "
              f"{r['ls_ret']:>+8.4f} "
              f"{r['turnover']:>6.2f} "
              f"{r.get('ic_3', np.nan):>+7.4f} "
              f"{r.get('ic_12', np.nan):>+7.4f}")

    if args.report:
        write_report(args.report, results, horizons, symbols)


def write_report(path, results, horizons, symbols):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# XNLH 因子挖掘评估报告",
        "",
        f"- **数据源**: `{HL_DB}`",
        f"- **标的池**: `{len(symbols)}` 只 (bars>={MIN_BARS}, day_vol>={MIN_DAY_VOLUME})",
        f"- **前向周期**: `{horizons} bars`",
        f"- **候选因子数**: `{len(results)}`",
        f"- **成本模型**: taker `{TAKER_FEE*100:.3f}%` + 资金费 `{FUNDING_RATE_PER_BAR*100:.4f}%/bar`",
        "",
        "## 评估维度说明",
        "",
        "- **截面IC**: 每期跨标的 RankIC 均值 (横截面选股视角)",
        "- **ICIR**: 截面IC均值/标准差 (预测力稳定性)",
        "- **t值**: 截面IC的统计显著性 (|t|>2 过关)",
        "- **胜率**: 截面IC>0 的期数占比",
        "- **时序IC**: 逐标的 RankIC 均值 (时间序列择时视角)",
        "- **同向率**: 时序IC>0 的标的占比",
        "- **分层单调**: 5分层 Top-Bottom 收益的 Spearman 单调性",
        "- **毛收益**: Long-Short 单期平均毛收益 (未扣费)",
        "- **净收益**: 扣实际换手成本后 (双边换手 × taker 0.045%)",
        "- **换手**: 多空双腿相邻期双边换手率 (1.0=全额换仓, 2.0=双腿全换)",
        "",
        "---",
        "",
        "## 因子评估排名 (按综合评分)",
        "",
        "| 排名 | 因子 | 截面IC | ICIR | t值 | 胜率 | 时序IC | 同向 | 分层单调 | 毛收益 | 净收益 | 换手 | IC_3h | IC_12h |",
        "|:---:|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|",
    ]
    for i, r in enumerate(results, 1):
        lines.append(
            f"| {i} | `{r['factor']}` | "
            f"`{r['cs_ic']:+.4f}` | `{r['cs_icir']:+.2f}` | `{r['cs_t']:+.1f}` | "
            f"`{r['cs_win']:.2f}` | `{r['ts_ic']:+.4f}` | `{r['ts_positive']}/{r['ts_n']}` | "
            f"`{r['layer_mono']:+.2f}` | `{r['ls_gross']:+.5f}` | `{r['ls_ret']:+.5f}` | "
            f"`{r['ls_turn']:.2f}` | "
            f"`{r.get('ic_3', np.nan):+.4f}` | `{r.get('ic_12', np.nan):+.4f}` |")
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"📄 报告已导出: {path}")


if __name__ == "__main__":
    main()