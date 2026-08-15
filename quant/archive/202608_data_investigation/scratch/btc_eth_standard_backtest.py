"""
BTC & ETH 历史回测 — 100% 复刻 validation/strategy/run_all.py 的标准逻辑
=========================================================================
引擎: SLTPEngine (与 run_all.py make_engine 完全一致)
信号: build_signal + 缺口屏蔽 (与 run_all.py make_d6 完全一致)
参数: pos_size=0.33, fixed_sl=0.05, trailing_sl=0.04, tp=0.05
     fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005, stop_slip_mult=3
     funding=0.0001/8h, max_hold=24h, bar=6h
时间: 2022-01 ~ 2025-05 (OI数据起始 ~ 实盘上线前)
     以及 2024-06 ~ 2025-05 (标准验证窗口)
"""
import sys
from pathlib import Path
ROOT = str(Path(__file__).resolve().parents[1])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3, pandas as pd, numpy as np
from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

# ── 与 run_all.py 完全一致的 DB 解析链 ──
def find_db():
    try:
        from trading.db import get_db_path
        return get_db_path('alpha_os.db')
    except:
        for c in [Path(ROOT)/'data'/'alpha_os.db', Path(ROOT).parent/'data'/'alpha_os.db']:
            if c.exists(): return str(c)
    raise FileNotFoundError

# ── 与 run_all.py make_d6 完全一致 ──
def make_d6(ohlcv_raw, oi_raw, coin, lookback=24, threshold=20):
    d6 = build_signal(coin, ohlcv_raw, oi_raw, lookback, threshold)
    if d6 is None or d6.empty:
        return pd.DataFrame(), 0
    gaps = d6.index.to_series().diff() > pd.Timedelta(hours=6)
    gap_masked = int(gaps.sum())
    sig = d6['signal'].copy()
    sig[gaps.values] = 0
    d6['signal'] = sig.astype(int)
    return d6, gap_masked

# ── 与 run_all.py make_engine 完全一致 ──
def make_engine():
    return SLTPEngine(
        fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
        pos_size=0.33,
        fee_taker=0.0005, fee_maker=0.0002,
        slippage=0.0005, stop_slippage_mult=3.0,
        funding_rate_per_8h=0.0001,
        max_hold_hours=24, bar_hours=6,
        bars_per_year=1460, leverage=1.0,
    )


def run_backtest(coin, d6, label):
    """与 run_all.py run_coin 完全一致的回测入口"""
    engine = make_engine()
    ohlcv = d6[['open', 'high', 'low', 'close']]
    stats, trades, equity = engine.run(ohlcv, d6['signal'])
    
    n = len(trades)
    n_sig = int(d6['signal'].ne(0).sum())
    
    print(f"\n  [{coin}] {label}")
    print(f"    数据: {d6.index[0].strftime('%Y-%m-%d')} ~ {d6.index[-1].strftime('%Y-%m-%d')} ({len(d6)} bars)")
    print(f"    信号: {n_sig} 个 (密度 {n_sig/len(d6)*100:.1f}%)")
    print(f"    交易: {n} 笔")
    print(f"    胜率 WR%: {stats.get('WR%', 0)}")
    print(f"    Profit Factor: {stats.get('PF', 0)}")
    print(f"    Sharpe: {stats.get('Sharpe', 0)}")
    print(f"    AnnRet%: {stats.get('AnnRet%', 0)}")
    print(f"    TotalRet%: {stats.get('TotalRet%', 0)}")
    print(f"    MDD%: {stats.get('MDD%', 0)}")
    print(f"    Calmar: {stats.get('Calmar', 0)}")
    print(f"    AvgWin%: {stats.get('AvgWin%', 0)}")
    print(f"    AvgLoss%: {stats.get('AvgLoss%', 0)}")
    print(f"    Capital_Expectancy%: {stats.get('Capital_Expectancy%', 0)}")
    print(f"    ExitTypes: {stats.get('ExitTypes', {})}")
    
    # 逐年拆分
    if trades:
        yearly = {}
        for t in trades:
            ei = t.get('entry_idx', 0)
            if ei < len(d6):
                yr = str(d6.index[ei].year)
            else:
                yr = '?'
            if yr not in yearly:
                yearly[yr] = {'n':0, 'w':0, 'gp':0.0, 'gl':0.0}
            yearly[yr]['n'] += 1
            cr = t.get('capital_return', 0)
            if cr > 0:
                yearly[yr]['w'] += 1
                yearly[yr]['gp'] += cr
            else:
                yearly[yr]['gl'] += abs(cr)
        
        print(f"\n    逐年拆分:")
        print(f"    {'Year':<6} {'Trades':>7} {'WR':>7} {'PF':>7} {'Net%':>9}")
        print(f"    " + "-" * 40)
        for yr in sorted(yearly.keys()):
            d = yearly[yr]
            wr = d['w']/d['n']*100 if d['n']>0 else 0
            pf = d['gp']/d['gl'] if d['gl']>0 else float('inf')
            net = (d['gp'] - d['gl']) * 100
            print(f"    {yr:<6} {d['n']:>7} {wr:>6.1f}% {pf:>7.2f} {net:>+8.1f}%")
    
    return stats, trades, equity


def main():
    db = find_db()
    conn = sqlite3.connect(db)
    
    print("=" * 80)
    print("  BTC & ETH 标准回测 — 100% 复刻 run_all.py 逻辑")
    print("  引擎: SLTPEngine | pos_size=0.33 | 1x 杠杆")
    print("  参数: 与 validation/strategy/run_all.py make_engine() 完全一致")
    print("=" * 80)
    
    for sym in ['BTC', 'ETH']:
        ohlcv = pd.read_sql(
            "SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts ASC",
            conn, params=(sym,))
        oi = pd.read_sql(
            "SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts ASC",
            conn, params=(sym,))
        
        d6_full, gaps = make_d6(ohlcv, oi, sym)
        if d6_full.empty:
            print(f"\n  [{sym}]: 无数据")
            continue
        
        print(f"\n{'─'*80}")
        print(f"  █ {sym} (缺口屏蔽信号: {gaps} 个)")
        print(f"{'─'*80}")
        
        # 窗口 1: 2022-01 ~ 2025-05 (长周期, OI起始到实盘上线前)
        d6_long = d6_full[(d6_full.index >= '2022-01-01') & (d6_full.index < '2025-06-01')]
        if len(d6_long) > 30:
            run_backtest(sym, d6_long, "长周期 2022-01 ~ 2025-05")
        
        # 窗口 2: 2024-06 ~ 2025-05 (标准验证窗口, 与 run_all.py 默认一致)
        d6_std = d6_full[(d6_full.index >= '2024-06-01') & (d6_full.index < '2025-06-01')]
        if len(d6_std) > 30:
            run_backtest(sym, d6_std, "标准窗口 2024-06 ~ 2025-05")
        
        # 窗口 3: 逐年独立跑 (2022, 2023, 2024, 2025H1)
        for yr_start, yr_end, yr_label in [
            ('2022-01-01', '2023-01-01', '2022 全年'),
            ('2023-01-01', '2024-01-01', '2023 全年'),
            ('2024-01-01', '2025-01-01', '2024 全年'),
            ('2025-01-01', '2025-06-01', '2025 H1'),
        ]:
            d6_yr = d6_full[(d6_full.index >= yr_start) & (d6_full.index < yr_end)]
            if len(d6_yr) > 30:
                run_backtest(sym, d6_yr, yr_label)
    
    conn.close()
    
    # 对照组: 用相同逻辑跑 HYPE (2025-06 ~ 2026-08, 实盘验证期)
    print(f"\n\n{'='*80}")
    print(f"  对照组: HYPE 标准窗口 (2024-06 ~ 2026-08)")
    print(f"{'='*80}")
    conn = sqlite3.connect(db)
    ohlcv = pd.read_sql(
        "SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol='HYPE' ORDER BY ts ASC", conn)
    oi = pd.read_sql(
        "SELECT ts, symbol, oi_value FROM open_interest WHERE symbol='HYPE' ORDER BY ts ASC", conn)
    conn.close()
    d6_hype, gaps = make_d6(ohlcv, oi, 'HYPE')
    if not d6_hype.empty:
        d6_hype_std = d6_hype[d6_hype.index >= '2024-06-01']
        if len(d6_hype_std) > 30:
            run_backtest('HYPE', d6_hype_std, "标准窗口 (对照)")

if __name__ == '__main__':
    main()
