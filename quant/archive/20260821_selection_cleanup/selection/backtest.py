"""
Backtest — 轮动策略回测 (偏差修正 + 风控模拟版)
================================================
回测板块轮动策略的历史表现, 含逐日止损/止盈路径模拟。

两种模式:
- full:    全美股池 (93 标的) — 轮动逻辑基准 (池含 2026 视角赢家, 只看相对超额)
- binance: 上市实证 + 45 天隔离期门控 — 可交易实况, 唯一决策口径

风控模拟 (2026-08-20 新增):
- 硬止损 / 硬止盈, 逐日 K 线路径判定
- 保守假设: 跳空穿越按开盘价成交 (劣于触发价); 同日双触发时止损优先
- 同屏对比 无风控(RAW) vs 有风控(RISK), 并做 SL/TP 3x3 敏感性扫描 (稳健性检验, 非寻优)

防偏差设计:
- 上市门控: 首批美股 token 2025-12 上线 (实证), 后续批次按本地 K 线首根实证
- 新币隔离: 上市 45 天内不可选
- 交易成本: 每次轮动扣 fee_roundtrip
- 无前视: 动量用轮动日收盘, 次日开盘入场
- 选股口径与 rotation_engine.run_rotation 物理同源:
  板块排名回退 (凑满 top_sectors 个有贡献板块) → 可交易过滤 → 动量排序
  → 成交量过滤 → 每板块 Top M
"""

import sqlite3
import pandas as pd
import numpy as np
from typing import List, Dict, Optional, Tuple

from config import (DB_PATH, SECTOR_MAP, ETF_SECTOR_MAP, SECTOR_TO_SYMBOLS,
                    ROTATION_PARAMS, BINANCE_LISTING_DATES)


def load_all_daily_data() -> pd.DataFrame:
    """加载所有美股日线数据"""
    with sqlite3.connect(DB_PATH) as conn:
        df = pd.read_sql_query(
            "SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_us_1d ORDER BY ts",
            conn
        )
    df['ts'] = pd.to_datetime(df['ts'])
    return df


def get_rebalance_dates(df: pd.DataFrame, freq: str = 'W') -> List[pd.Timestamp]:
    """获取轮动日（每周第一个交易日）"""
    dates = df['ts'].drop_duplicates().sort_values()
    if freq == 'D':
        return [pd.Timestamp(d) for d in dates]
    s = pd.Series(dates.values, index=dates.values)
    rebal = s.groupby(pd.Grouper(freq='W')).first().dropna()
    return [pd.Timestamp(v) for v in rebal.values]


def tradable_at(symbol: str, as_of) -> bool:
    """binance 模式门控: 有上市实证 且 已过隔离期"""
    listing = BINANCE_LISTING_DATES.get(symbol)
    if listing is None:
        return False
    return pd.Timestamp(as_of) >= pd.Timestamp(listing) + pd.Timedelta(days=ROTATION_PARAMS['listing_grace_days'])


# ---------- 预计算 (与 SL/TP 无关, 一次构建反复模拟) ----------

def _precompute_panels(df_all: pd.DataFrame, lookback: int) -> Dict:
    """透视全池 OHLCV, 预计算动量与滚动均量 (向量化; 口径与 sector_screener 一致)"""
    close_p = df_all.pivot_table(index='ts', columns='symbol', values='close').sort_index()
    open_p = df_all.pivot_table(index='ts', columns='symbol', values='open').sort_index()
    high_p = df_all.pivot_table(index='ts', columns='symbol', values='high').sort_index()
    low_p = df_all.pivot_table(index='ts', columns='symbol', values='low').sort_index()
    vol_p = df_all.pivot_table(index='ts', columns='symbol', values='volume').sort_index()
    mom_p = close_p / close_p.shift(lookback) - 1
    volavg_p = vol_p.rolling(lookback).mean()
    return {'open': open_p, 'high': high_p, 'low': low_p, 'close': close_p,
            'mom': mom_p, 'volavg': volavg_p}


def _sector_ranking(mom_row: pd.Series) -> List[Tuple[str, float]]:
    """板块排名: ETF动量均值 60% + 个股动量中位数 40% (与 sector_screener 完全一致)"""
    scores = []
    for sector, symbols in SECTOR_TO_SYMBOLS.items():
        etf_syms = [s for s in symbols if s in ETF_SECTOR_MAP]
        stock_syms = [s for s in symbols if s in SECTOR_MAP]
        etf_vals = [v for v in mom_row.reindex(etf_syms).tolist() if v == v]
        stock_vals = [v for v in mom_row.reindex(stock_syms).tolist() if v == v]
        etf_score = sum(etf_vals) / len(etf_vals) if etf_vals else float('nan')
        stock_med = sorted(stock_vals)[len(stock_vals) // 2] if stock_vals else float('nan')
        if etf_score == etf_score and stock_med == stock_med:
            composite = 0.6 * etf_score + 0.4 * stock_med
        elif etf_score == etf_score:
            composite = etf_score
        elif stock_med == stock_med:
            composite = stock_med
        else:
            continue
        scores.append((sector, composite))
    scores.sort(key=lambda x: x[1], reverse=True)
    return scores


def _select_for_date(panels: Dict, d: pd.Timestamp, mode: str, params: Dict) -> List[Tuple[str, str]]:
    """单轮动日选股 — 与 rotation_engine.run_rotation 物理同源"""
    mom_row = panels['mom'].loc[d]
    vol_row = panels['volavg'].loc[d]
    ranking = _sector_ranking(mom_row)

    selected: List[Tuple[str, str]] = []
    contributing = 0
    for sector, _ in ranking:
        if contributing >= params['top_sectors']:
            break
        stock_syms = [s for s in SECTOR_TO_SYMBOLS[sector] if s in SECTOR_MAP]
        if mode == 'binance':
            stock_syms = [s for s in stock_syms if tradable_at(s, d)]
        cands = []
        for sym in stock_syms:
            m = mom_row.get(sym, float('nan'))
            if m != m:
                continue
            v = vol_row.get(sym, float('nan'))
            cands.append((sym, m, sector, v))
        cands.sort(key=lambda x: x[1], reverse=True)
        cands = [c for c in cands if c[3] == c[3] and c[3] >= params['min_volume']]
        if not cands:
            continue
        selected.extend((c[0], c[2]) for c in cands[:params['top_stocks_per_sector']])
        contributing += 1
    return selected


def _build_plans(df_all: pd.DataFrame, panels: Dict, rebal_dates: List[pd.Timestamp],
                 mode: str, params: Dict) -> List[Dict]:
    """预计算每个轮动日的持仓与持仓期日线路径 (与 SL/TP 无关, 供反复模拟)"""
    lookback = params['lookback_days']
    close_idx = panels['close'].index
    plans = []
    for i, d in enumerate(rebal_dates):
        if d not in panels['mom'].index:
            continue
        if close_idx.get_loc(d) < lookback + 5:
            continue
        selected = _select_for_date(panels, d, mode, params)
        if not selected:
            continue
        next_date = rebal_dates[i + 1] if i + 1 < len(rebal_dates) else close_idx[-1]
        period_idx = close_idx[(close_idx > d) & (close_idx <= next_date)]
        if len(period_idx) == 0:
            continue
        holdings = []
        for sym, sec in selected:
            if sym not in panels['open'].columns:
                continue
            rows = pd.DataFrame({
                'open': panels['open'].loc[period_idx, sym].values,
                'high': panels['high'].loc[period_idx, sym].values,
                'low': panels['low'].loc[period_idx, sym].values,
                'close': panels['close'].loc[period_idx, sym].values,
            })
            if pd.isna(rows['open'].iloc[0]):
                continue
            holdings.append((sym, sec, rows))
        if holdings:
            plans.append({'date': d, 'holdings': holdings})
    return plans


# ---------- 风控路径模拟 ----------

def _simulate_exit(rows: pd.DataFrame, stop_pct: Optional[float],
                   tp_pct: Optional[float]) -> Optional[Tuple[float, str]]:
    """逐日路径模拟一笔持仓: 入场=首行开盘。
    出场优先级: 跳空止损(按开盘价) > 跳空止盈(按开盘价) > 日内止损 > 日内止盈 > 持有至轮动日。
    同日止损/止盈同时触发时按止损计 (保守: 无法区分日内先后)。"""
    entry = float(rows['open'].iloc[0])
    if pd.isna(entry) or entry <= 0:
        return None
    stop_price = entry * (1 - stop_pct) if stop_pct is not None else None
    tp_price = entry * (1 + tp_pct) if tp_pct is not None else None
    for i in range(len(rows)):
        o = float(rows['open'].iloc[i])
        h = float(rows['high'].iloc[i])
        l = float(rows['low'].iloc[i])
        if i > 0:
            if stop_price is not None and o <= stop_price:
                return o / entry - 1, 'stop'
            if tp_price is not None and o >= tp_price:
                return o / entry - 1, 'take_profit'
        if stop_price is not None and l <= stop_price:
            return -stop_pct, 'stop'
        if tp_price is not None and h >= tp_price:
            return tp_pct, 'take_profit'
    ret = float(rows['close'].iloc[-1]) / entry - 1
    return (ret, 'rebalance') if ret == ret else None


def _simulate_exit_trailing(rows: pd.DataFrame, trail_pct: float) -> Optional[Tuple[float, str]]:
    """逐日路径模拟移动止损 (峰值回撤式): 峰值 = 入场以来最高价 (含日内 high),
    跌破 峰值*(1-trail_pct) 出场。
    保守假设: 触发判定用前峰 (当日新高不计入当日止损线), 跳空按开盘价成交。"""
    entry = float(rows['open'].iloc[0])
    if pd.isna(entry) or entry <= 0:
        return None
    peak = entry
    for i in range(len(rows)):
        o = float(rows['open'].iloc[i])
        l = float(rows['low'].iloc[i])
        h = float(rows['high'].iloc[i])
        stop_price = peak * (1 - trail_pct)
        if o <= stop_price:
            return o / entry - 1, 'trail_stop'
        if l <= stop_price:
            return stop_price / entry - 1, 'trail_stop'
        if h > peak:
            peak = h
    ret = float(rows['close'].iloc[-1]) / entry - 1
    return (ret, 'rebalance') if ret == ret else None


def _run_sim(plans: List[Dict], stop_pct: Optional[float], tp_pct: Optional[float],
             fee: float, spy: Optional[pd.DataFrame] = None,
             trail_pct: Optional[float] = None) -> Dict:
    """对预构建的持仓计划跑一次模拟。
    trail_pct 非空时启用移动止损 (忽略硬止损/止盈); 否则 RAW: stop/tp 传 None。"""
    weekly = []
    exits = {'stop': 0, 'take_profit': 0, 'rebalance': 0, 'trail_stop': 0}
    for plan in plans:
        rets = []
        for sym, sec, rows in plan['holdings']:
            if trail_pct is not None:
                r = _simulate_exit_trailing(rows, trail_pct)
            else:
                r = _simulate_exit(rows, stop_pct, tp_pct)
            if r is None:
                continue
            rets.append(r[0])
            exits[r[1]] += 1
        if rets:
            weekly.append({'date': plan['date'],
                           'return': float(np.mean(rets)) - fee,
                           'n_holdings': len(rets)})
    if not weekly:
        return {'n_weeks': 0, 'exits': exits}

    rets = pd.DataFrame(weekly)
    rets['cumulative'] = (1 + rets['return']).cumprod() - 1
    total = float(rets['cumulative'].iloc[-1])
    n = len(rets)
    std = float(rets['return'].std())
    cum = rets['cumulative']
    peak = cum.cummax()
    mdd = float(((cum - peak) / (1 + peak)).min())
    annual = (1 + total) ** (52 / max(n, 1)) - 1 if total > -1 else float('nan')

    spy_ret = float('nan')
    if spy is not None:
        s = spy[spy['ts'] >= rets['date'].iloc[0]]
        if len(s) >= 2:
            spy_ret = float(s['close'].iloc[-1] / s['open'].iloc[0] - 1)

    n_pos = sum(exits.values())
    return {
        'n_weeks': n,
        'first_date': rets['date'].iloc[0].strftime('%Y-%m-%d'),
        'last_date': rets['date'].iloc[-1].strftime('%Y-%m-%d'),
        'total_return': total,
        'annual_return': annual,
        'sharpe': float(rets['return'].mean() / std * np.sqrt(52)) if std > 0 else 0.0,
        'win_rate': float((rets['return'] > 0).mean()),
        'max_drawdown': mdd,
        'best_week': float(rets['return'].max()),
        'worst_week': float(rets['return'].min()),
        'avg_holdings': float(rets['n_holdings'].mean()),
        'spy_benchmark': spy_ret,
        'excess_vs_spy': total - spy_ret if spy_ret == spy_ret else float('nan'),
        'exits': exits,
        'exit_pct': {k: v / n_pos for k, v in exits.items()} if n_pos else {},
    }


def _print_result(r: Dict, label: str):
    print(f"\n  --- {label} ---")
    if r.get('n_weeks', 0) == 0:
        print("    No valid periods.")
        return
    print(f"    Period:          {r['first_date']} ~ {r['last_date']}  ({r['n_weeks']} weeks, avg {r['avg_holdings']:.1f} holdings)")
    print(f"    Total Return:    {r['total_return']:+.2%}")
    print(f"    Annual Return:   {r['annual_return']:+.2%}")
    print(f"    Sharpe Ratio:    {r['sharpe']:.2f}")
    print(f"    Win Rate:        {r['win_rate']:.2%}")
    print(f"    Max Drawdown:    {r['max_drawdown']:.2%}")
    print(f"    Best/Worst Week: {r['best_week']:+.2%} / {r['worst_week']:+.2%}")
    print(f"    SPY Buy&Hold:    {r['spy_benchmark']:+.2%}  → Excess: {r['excess_vs_spy']:+.2%}")
    if r.get('exit_pct'):
        e = r['exit_pct']
        print(f"    Exits:           止损 {e.get('stop', 0):.1%} | 止盈 {e.get('take_profit', 0):.1%} | 持有到期 {e.get('rebalance', 0):.1%}")


def backtest_rotation(start_date: str = None, end_date: str = None) -> Dict:
    """回测轮动策略: full/binance 双口径 × RAW/RISK 双风控 + 敏感性扫描"""
    params = ROTATION_PARAMS
    print(f"\n{'='*74}")
    print(f"  Rotation Backtest (bias-corrected + risk-control sim)")
    print(f"  Lookback: {params['lookback_days']}d | Top sectors: {params['top_sectors']} | "
          f"Stocks/sector: {params['top_stocks_per_sector']} | Fee/rebal: {params['fee_roundtrip']:.2%}")
    print(f"  Risk: SL {params['stop_loss_pct']:.0%} / TP {params['take_profit_pct']:.0%} (逐日 K 线路径模拟)")
    print(f"{'='*74}")

    df_all = load_all_daily_data()
    if start_date:
        df_all = df_all[df_all['ts'] >= start_date]
    if end_date:
        df_all = df_all[df_all['ts'] <= end_date]

    panels = _precompute_panels(df_all, params['lookback_days'])
    rebal_dates = get_rebalance_dates(df_all)
    spy = df_all[df_all['symbol'] == 'SPY'][['ts', 'open', 'close']].sort_values('ts')

    results = {}
    for mode, mode_label in (
        ('full', 'FULL: 全美股池 (轮动逻辑基准, 池含后视赢家, 只看相对超额)'),
        ('binance', 'BINANCE: 上市实证 + 45天隔离期门控 (唯一实盘决策口径)'),
    ):
        plans = _build_plans(df_all, panels, rebal_dates, mode, params)
        r_raw = _run_sim(plans, None, None, params['fee_roundtrip'], spy)
        r_risk = _run_sim(plans, params['stop_loss_pct'], params['take_profit_pct'],
                          params['fee_roundtrip'], spy)
        print(f"\n{'─'*74}\n  [{mode_label}]")
        _print_result(r_raw, "RAW  无止损止盈 (持有至轮动日)")
        _print_result(r_risk, f"RISK 止损 {params['stop_loss_pct']:.0%} / 止盈 {params['take_profit_pct']:.0%}")
        results[mode] = {'raw': r_raw, 'risk': r_risk, 'plans': plans}

    # SL/TP 敏感性扫描 (binance 决策口径; 稳健性检验, 非参数寻优)
    print(f"\n{'─'*74}\n  [SL/TP 敏感性扫描 — binance 口径 (检验结论对参数的稳健性, 样本短仅作方向参考)]")
    sl_grid = (0.03, 0.05, 0.08)
    tp_grid = (0.10, 0.15, 0.25)
    print(f"\n  {'SL \\ TP':<8} | " + " | ".join(f"{'TP ' + format(tp, '.0%'):>16}" for tp in tp_grid))
    print(f"  {'-'*8}-+-" + "-+-".join("-" * 16 for _ in tp_grid))
    scan = {}
    for sl in sl_grid:
        cells = []
        for tp in tp_grid:
            r = _run_sim(results['binance']['plans'], sl, tp, params['fee_roundtrip'])
            if r.get('n_weeks'):
                cells.append(f"{r['total_return']:+8.1%} S{r['sharpe']:+6.2f}".rjust(16))
                scan[f"SL{sl:.0%}/TP{tp:.0%}"] = (r['total_return'], r['sharpe'])
            else:
                cells.append("n/a".rjust(16))
        print(f"  {'SL ' + format(sl, '.0%'):<8} | " + " | ".join(cells))
    results['sensitivity'] = scan

    # 移动止损扫描 (峰值回撤式; 3.5% 为用户指定候选, 配档位对照稳健性)
    print(f"\n{'─'*74}\n  [移动止损扫描 — 峰值回撤式, 无硬止盈 (trail 3.5% 为指定候选)]")
    trail_grid = (0.035, 0.05, 0.08, 0.10)
    trail_scan = {}
    for mode in ('binance', 'full'):
        plans_m = results[mode]['plans']
        print(f"\n  [{mode.upper()} 口径]  (RAW 参照: "
              f"{results[mode]['raw']['total_return']:+.1%} / S {results[mode]['raw']['sharpe']:.2f} / "
              f"MDD {results[mode]['raw']['max_drawdown']:.1%})")
        print(f"  {'Trail':<7} | {'Total':>9} | {'Sharpe':>7} | {'WinRate':>8} | {'MDD':>8} | {'vs SPY':>8} | {'扫出比例':>8}")
        print(f"  {'-'*7}-+-{'-'*9}-+-{'-'*7}-+-{'-'*8}-+-{'-'*8}-+-{'-'*8}-+-{'-'*8}")
        for trail in trail_grid:
            r = _run_sim(plans_m, None, None, params['fee_roundtrip'], spy, trail_pct=trail)
            if not r.get('n_weeks'):
                continue
            swept = r['exits'].get('trail_stop', 0)
            n_pos = sum(r['exits'].values())
            print(f"  {trail:>6.1%} | {r['total_return']:>8.1%} | {r['sharpe']:>7.2f} | "
                  f"{r['win_rate']:>7.1%} | {r['max_drawdown']:>8.1%} | {r['excess_vs_spy']:>8.1%} | "
                  f"{(swept / n_pos if n_pos else 0):>7.1%}")
            trail_scan[f"{mode}_trail{trail:.1%}"] = {
                'total_return': r['total_return'], 'sharpe': r['sharpe'],
                'max_drawdown': r['max_drawdown'], 'swept_pct': swept / n_pos if n_pos else 0,
            }
    results['trailing'] = trail_scan

    r_bin = results['binance']['risk']
    if r_bin.get('n_weeks', 0):
        print(f"\n  Sample-size verdict: binance 口径 {r_bin['n_weeks']} 周 "
              f"({'<30 周, 样本不足, 不足以支撑上线决策' if r_bin['n_weeks'] < 30 else '样本初步可用, 仍需滚动验证'})")

    plans_bin = results['binance']['plans']
    if plans_bin:
        print(f"\n  Binance-mode holdings (last 8 rebalances):")
        for p in plans_bin[-8:]:
            hs = ', '.join(f"{sym}({sec[:3]})" for sym, sec, _ in p['holdings'])
            print(f"    {p['date'].strftime('%Y-%m-%d')}: {hs}")

    return results


if __name__ == '__main__':
    backtest_rotation()
