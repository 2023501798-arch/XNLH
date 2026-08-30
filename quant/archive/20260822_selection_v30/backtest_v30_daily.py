# -*- coding: utf-8 -*-
"""
v3.0 (5D Macro Sector Swing) 日线长周期回测 — 严格按 v3.0 参数清单
====================================================================
背景: 币安 token 2025-12 才上市, 本地 1H 数据仅 2026-04 起 → 1H 口径最多 19 周。
用户已确认: 用真实美股现货价格代理 token 价格, 回测窗口拉长到 1~2 年。

参数 (v3.0 清单原值, 未修正):
- trailing_sl 3.5% (优先) / fixed_sl 5.0% / hold_days 5
- macro_gate: QQQ > EMA20 (决策用前一日收盘)
- 行业得分: 50×Ret3D + 60×(Breadth-0.5) + 20×min(VolExp,3)
- 个股门控: 1.5%≤ATR≤9.5%, 价>EMA20(昨), gap≥0.2%
- 个股得分: Gap×0.35 + min(量比,4)×0.875 + 乖离×0.15
- 仓位: 40/30/20/5/5, 单行业上限 40%
- AntiTrap: gap≤0.5% 开盘直买 / 0.5~3% 双界夹逼(midgap=enter/skip) / ≥3% 放弃   (P# 修复 (2026-08-22 回炉): 中档档位改 enter/skip 二值, 对齐 portfolio 无前视实现)
- 摩擦: 单边 0.10% (费0.07+滑0.03), 止损腿滑点×3 (即 0.16%)

零前视声明:
- 选股全部特征用 D-1 收盘及更早; gap 用 D 开盘 vs D-1 收盘 (开盘可知)
- 量比代理用 D-1 的放量倍率 (实盘是盘前实时量比, 日线无法预知当日量 — 诚实替代)
- 中档 gap 处理: 双界夹逼 midgap='enter'(全部进场)/'skip'(全部跳过), 不再看当日收盘   (P# 修复 (2026-08-22 回炉): 删除用当日收盘/全天量决定当日入场的前视)

日线粒度局限 (诚实声明):
- 1H 盘中切片退化为日 bar: 同日 high/low 顺序未知, 采用保守"先查止损后刷峰值"
- 10 秒盯盘退化为日 bar 触碰判定
"""

import os
import sys
import json
import sqlite3
import pandas as pd
import numpy as np
from datetime import date, timedelta

sys.path.insert(0, r'd:\XNLH\quant')
os.environ['XNLH_DATA_DIR'] = r'd:\XNLH\quant\data'

US_DB = r'd:\XNLH\quant\data\us_market_100_universe.db'
B_DB = r'd:\XNLH\quant\data\market_universe_4m.db'
TAXONOMY = r'd:\XNLH\quant\data\expanded_100_taxonomy.json'

# ===== v3.0 参数清单 =====
TRAIL_PCT = 0.035
HARD_SL = 0.05
HOLD_DAYS = 5
GAP_DIRECT = 0.005
GAP_CANCEL = 0.03
GAP_MIN_SIGNAL = 0.002
ATR_MIN, ATR_MAX = 1.5, 9.5
LADDER = [0.40, 0.30, 0.20, 0.05, 0.05]
SECTOR_CAP = 0.40
FEE_SIDE = 0.0010          # 0.07% + 0.03%
FEE_STOP_SIDE = 0.0016     # 0.07% + 0.03%×3


def load_all():
    con = sqlite3.connect(US_DB)
    df = pd.read_sql_query(
        "SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date", con)
    con.close()
    df['date'] = pd.to_datetime(df['date'])
    piv = {k: df.pivot(index='date', columns='ticker', values=v).sort_index()
           for k, v in [('open', 'open'), ('high', 'high'), ('low', 'low'),
                        ('close', 'close'), ('volume', 'volume')]}
    with open(TAXONOMY, encoding='utf-8') as f:
        tax = json.load(f)
    sectors = {}
    for sid, sec in tax['sectors'].items():
        members = [t['ticker'] if isinstance(t, dict) else t for t in sec.get('tickers', [])]
        members = [m for m in members if m]
        if members:
            sectors[sid] = {'name': sec.get('name', sid), 'members': members}
    # 币安可交易 = taxonomy 标记 + 本地 1H 实证
    con = sqlite3.connect(B_DB)
    have_1h = {r[0] for r in con.execute("SELECT DISTINCT symbol FROM ohlcv_1h").fetchall()}
    con.close()
    tradable = set()
    for sid, sec in tax['sectors'].items():
        for t in sec.get('tickers', []):
            if isinstance(t, dict) and t.get('binance_tradable') and t['ticker'] in have_1h:
                tradable.add(t['ticker'])
    return piv, sectors, tradable


def ema(series, span=20):
    return series.ewm(span=span, adjust=False).mean()


def simulate_exit(o, h, l, c, i0, n):
    """从第 i0 根日 bar 开盘入场, 按优先级 trail(3.5%) > hard(5%) > 5D 超时。
    保守顺序: 先用旧峰值查止损, 后刷新峰值。返回 (净收益率, 出场原因, 持仓交易日数)"""
    entry = float(o.iloc[i0])
    if not (entry > 0):
        return None
    peak = entry
    for k in range(i0, min(i0 + HOLD_DAYS, n)):
        day_open, day_high, day_low = float(o.iloc[k]), float(h.iloc[k]), float(l.iloc[k])
        trail_line = peak * (1 - TRAIL_PCT)
        hard_line = entry * (1 - HARD_SL)
        if k > i0:
            # 跳空: trail 优先, 其次 hard
            if day_open <= trail_line:
                return _net(entry, day_open, 'trail_stop', k - i0 + 1, True)
            if day_open <= hard_line:
                return _net(entry, day_open, 'hard_stop', k - i0 + 1, True)
        if day_low <= trail_line:
            return _net(entry, trail_line, 'trail_stop', k - i0 + 1, True)
        if day_low <= hard_line:
            return _net(entry, hard_line, 'hard_stop', k - i0 + 1, True)
        if day_high > peak:
            peak = day_high
    # 5D 超时: 第 5 个交易日收盘平仓
    k_end = min(i0 + HOLD_DAYS - 1, n - 1)
    if k_end == n - 1 and i0 + HOLD_DAYS - 1 > n - 1:
        return _net(entry, float(c.iloc[k_end]), 'data_end', k_end - i0 + 1, False)
    return _net(entry, float(c.iloc[k_end]), 'timeout_5d', k_end - i0 + 1, False)


def _net(entry, exit_price, reason, hold_days, is_stop_leg):
    gross = exit_price / entry - 1
    exit_fee = FEE_STOP_SIDE if is_stop_leg else FEE_SIDE
    return {'ret': gross - FEE_SIDE - exit_fee, 'gross': gross,
            'reason': reason, 'hold': hold_days, 'exit': exit_price}


def run(start='2024-08-01', end='2026-08-18', universe='binance',
        midgap='enter', label=''):   # P# 修复 (2026-08-22 回炉): mid_gap_confirm(依赖当日收盘确认=前视) 改为 portfolio 同款 midgap enter/skip 二值
    piv, sectors, tradable = load_all()
    dates = piv['close'].index
    dates = dates[(dates >= start) & (dates <= end)]
    tickers = list(piv['close'].columns)
    ema20_all = piv['close'].apply(ema)
    vol5_all = piv['volume'].rolling(5).mean()
    # ATR% (20d) 预计算
    tr = pd.concat([(piv['high'] - piv['low']),
                    (piv['high'] - piv['close'].shift(1)).abs(),
                    (piv['low'] - piv['close'].shift(1)).abs()]).groupby(level=0).max()
    atr_pct_all = (tr.rolling(20).mean() / piv['close']) * 100

    allowed = tradable if universe == 'binance' else set(tickers)
    sector_of = {}
    for sid, sec in sectors.items():
        for m in sec['members']:
            sector_of[m] = sid

    records = []       # 信号日组合 PnL
    trade_log = []
    gate_open_days = 0
    for d in dates:
        idx = piv['close'].index.get_loc(d)
        if idx < 25:
            continue
        prior = slice(idx - 1, idx)  # D-1 行
        prev_row_close = piv['close'].iloc[idx - 1]
        # P# 修复 (2026-08-22 回炉): 删除死变量 prev_row_open (定义后从未使用)

        # 1. 宏观门禁 (D-1 收盘 vs EMA20)
        qqq_close = float(prev_row_close.get('QQQ', np.nan))
        qqq_ema = float(ema20_all['QQQ'].iloc[idx - 1])
        if not (qqq_close == qqq_close and qqq_close > qqq_ema):
            continue
        gate_open_days += 1

        # 2. 行业雷达 (全部 94 只, D-1 数据): Score = 50×Ret3D% + 60×(Breadth-0.5) + 20×min(VolExp,3)
        c3 = piv['close'].iloc[idx - 4: idx]  # D-4..D-1 → 3 日收益
        ret3d = c3.iloc[-1] / c3.iloc[0] - 1
        sector_scores = []
        for sid, sec in sectors.items():
            mem = [m for m in sec['members'] if m in piv['close'].columns]
            if len(mem) < 2:
                continue
            r3 = ret3d[mem].dropna()
            if len(r3) < 2:
                continue
            sec_ret3d = float(r3.median()) * 100.0  # 百分数
            breadth = float((r3 > 0).mean())
            vol_now = float(piv['volume'][mem].iloc[idx - 1].sum())
            vol_base = float(piv['volume'][mem].iloc[idx - 6: idx - 1].mean().sum())
            vol_exp = vol_now / vol_base if vol_base > 0 else 1.0
            score = 50 * sec_ret3d + 60 * (breadth - 0.5) + 20 * min(vol_exp, 3)
            sector_scores.append((sid, score))
        if not sector_scores:
            continue
        sector_scores.sort(key=lambda x: x[1], reverse=True)
        # 自适应板块扩展 (对齐 v3.0 UniverseSelector: 可交易标的 <5 时扩展, 最多 4 个板块)
        top2 = set()
        n_allowed = 0
        for sid, _ in sector_scores:
            sec_tradable = [m for m in sectors[sid]['members'] if m in allowed]
            if sec_tradable:
                top2.add(sid)
                n_allowed += len(sec_tradable)
            if n_allowed >= 5 or len(top2) >= 4:
                break

        # 3. 候选 = Top2 板块内的可交易标的
        cands = [m for m in allowed if sector_of.get(m) in top2 and m in piv['close'].columns]
        if not cands:
            continue

        # 4. 个股打分 (gap 用 D 开盘; 其余用 D-1)
        day_open = piv['open'].iloc[idx]
        scored = []
        for sym in cands:
            prev_close = float(prev_row_close.get(sym, np.nan))
            op = float(day_open.get(sym, np.nan))
            if not (prev_close == prev_close and op == op and prev_close > 0):
                continue
            gap = op / prev_close - 1
            if gap < GAP_MIN_SIGNAL:
                continue
            e20 = float(ema20_all[sym].iloc[idx - 1])
            if not (e20 == e20 and op > e20):
                continue
            atr_p = float(atr_pct_all[sym].iloc[idx - 1])
            if not (atr_p == atr_p) or atr_p < ATR_MIN or atr_p > ATR_MAX:
                continue
            # 量比代理: D-1 成交量 / D-6..D-2 均量 (无前视)
            v_prev = float(piv['volume'][sym].iloc[idx - 1])
            v_base = float(piv['volume'][sym].iloc[idx - 6: idx - 1].mean())
            vol_surge = v_prev / v_base if v_base > 0 else 1.0
            trend_d = (op / e20 - 1) * 100
            score = gap * 100 * 0.35 + min(vol_surge, 4) * 0.875 + np.clip(trend_d, -2, 5) * 0.15
            if score > 0:
                scored.append({'symbol': sym, 'score': round(score, 2), 'gap': gap,
                               'sector': sector_of[sym], 'atr': atr_p})
        if not scored:
            continue
        scored.sort(key=lambda x: x['score'], reverse=True)
        picks = scored[:5]

        # 5. 仓位: 阶梯 + 行业 40% 上限
        weights, sector_used = [], {}
        for rank, p in enumerate(picks):
            w = LADDER[rank]
            sec = p['sector']
            cap_left = SECTOR_CAP - sector_used.get(sec, 0)
            w = min(w, cap_left)
            sector_used[sec] = sector_used.get(sec, 0) + w
            weights.append(w)

        # 6. AntiTrap + 出场模拟
        day_pnl, fills = 0.0, []
        for p, w in zip(picks, weights):
            if w <= 0:
                continue
            sym = p['symbol']
            gap = p['gap']
            s_o, s_h, s_l, s_c = piv['open'][sym], piv['high'][sym], piv['low'][sym], piv['close'][sym]
            # P# 修复 (2026-08-22 回炉): 删除 idx>=len(dates)+200 错配守卫 (全局pivot索引误比本地窗口长度, 一旦成立静默跳过其后所有交易日; simulate_exit 内部自界不越界)
            sym_idx = piv['close'].index.get_loc(d)
            if gap >= GAP_CANCEL:
                fills.append({'sym': sym, 'action': 'abandon'})
                continue
            # P# 修复 (2026-08-22 回炉): 中档 gap 原用当日收盘/全天量确认当日开盘入场(前视) — 照搬 portfolio 双界夹逼, 改 enter/skip 二值不再看当日收盘
            if gap > GAP_DIRECT and midgap == 'skip':
                fills.append({'sym': sym, 'action': 'wait_reject'})
                continue
            sim = simulate_exit(s_o, s_h, s_l, s_c, sym_idx, len(s_o))
            if sim:
                day_pnl += w * sim['ret']
                fills.append({'sym': sym, 'action': 'filled', **sim, 'w': w})
                trade_log.append({'date': d, **p, **sim, 'w': w})
        if any(f['action'] == 'filled' for f in fills):
            records.append({'date': d, 'pnl': day_pnl, 'n': len([f for f in fills if f['action'] == 'filled'])})

    # ===== 统计 =====
    if not records:
        print(f"\n[{label}] 无信号")
        return
    rec = pd.DataFrame(records)
    # 全交易日净值曲线 (非信号日 0 收益)
    all_days = pd.Series(0.0, index=dates)
    all_days.loc[rec['date'].values] = rec['pnl'].values
    equity = (1 + all_days).cumprod()
    peak = equity.cummax()
    mdd = float(((equity - peak) / peak).min())
    total = float(equity.iloc[-1] - 1)
    n_tr = len(trade_log)
    rets = np.array([t['ret'] for t in trade_log])
    wins, losses = rets[rets > 0], rets[rets <= 0]
    pl_ratio = float(wins.mean() / abs(losses.mean())) if len(losses) and losses.mean() != 0 else float('nan')
    reasons = {}
    for t in trade_log:
        reasons[t['reason']] = reasons.get(t['reason'], 0) + 1
    holds = np.array([t['hold'] for t in trade_log])
    n_signal_days = len(rec)
    print(f"\n{'='*76}")
    print(f"[{label}] {dates[0].date()} ~ {dates[-1].date()} | universe={universe} | "
          f"midgap={midgap}")   # P# 修复 (2026-08-22 回炉): 输出随参数改名同步
    print(f"{'='*76}")
    print(f"  信号日: {n_signal_days} (宏观门开 {gate_open_days} 天) | 成交 {n_tr} 笔")
    print(f"  总收益:      {total:+.2%}")
    print(f"  胜率:        {(rets > 0).mean():.1%}   (v3.0 目标 58%~62%)")
    print(f"  盈亏比:      {pl_ratio:.2f}   (v3.0 目标 4.5~5.6)")
    print(f"  单笔均值:    {rets.mean():+.2%}   最大单笔 {rets.max():+.1%} / {rets.min():+.1%}")
    print(f"  平均持仓:    {holds.mean():.1f} 天 (v3.0 目标 1.2~2.3)")
    print(f"  最大回撤:    {mdd:.1%}   (v3.0 目标 -3.5%~-4.8%)")
    print(f"  出场分布:    " + " | ".join(f"{k}={v}" for k, v in sorted(reasons.items())))
    return {'total': total, 'win': (rets > 0).mean(), 'pl': pl_ratio,
            'hold': holds.mean(), 'mdd': mdd, 'n': n_tr}


if __name__ == '__main__':
    # 主检验: 近 2 年, 币安可交易池
    run(start='2024-08-01', end='2026-08-18', universe='binance', label='主检验: 2年 / 币安池')
    # 对照: 近 2 年, 全 94 池 (逻辑上限)
    run(start='2024-08-01', end='2026-08-18', universe='full', label='对照: 2年 / 全94池')
    # 压力: 2022 熊市 + 2023 复苏
    run(start='2022-01-01', end='2023-12-31', universe='binance', label='压力: 2022熊市+2023复苏 / 币安池')
    # 敏感: 中档 gap 全部跳过 (保守界)
    run(start='2024-08-01', end='2026-08-18', universe='binance',
        midgap='skip', label='敏感: 2年 / 中档gap跳过(保守界)')   # P# 修复 (2026-08-22 回炉): 随参数改名 mid_gap_confirm=False -> midgap='skip'
