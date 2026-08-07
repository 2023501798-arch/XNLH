"""
XNLH 全量回测 — 用 alpha_os.db 的全部历史数据
信号: build_signal() (与实盘物理同源)
引擎: SLTPEngine (fixed_sl=5%, trailing=4%, tp=5%, max_hold=24h)
"""
import sys, os
sys.path.insert(0, '/opt/xnlh')
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

import sqlite3
import pandas as pd
import numpy as np
from scipy.stats import spearmanr
from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

DB_ALPHA = '/opt/xnlh/data/alpha_os.db'
SYMBOLS = ['BTC', 'HYPE', 'ZEC']

# 引擎参数 (与实盘 strategy_config.py 一致)
ENGINE_PARAMS = dict(
    fixed_sl=0.05,
    trailing_sl=0.04,
    take_profit=0.05,
    pos_size=0.33,       # 3 仓均分
    fee=0.0005,          # taker 0.05%
    slippage=0.0001,     # 0.01%
    max_hold_hours=24,
    bar_hours=6,
    fee_taker=0.0005,
    fee_maker=0.0002,
    funding_rate_per_8h=0.0001,
    stop_slippage_mult=3.0,
    leverage=1.0,
)

# ===== 加载数据 =====
conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

print(f"数据: OHLCV {len(ohlcv_raw)} rows, OI {len(oi_raw)} rows")
for sym in SYMBOLS:
    n_ohlcv = len(ohlcv_raw[ohlcv_raw['symbol'] == sym])
    n_oi = len(oi_raw[oi_raw['symbol'] == sym])
    ts_min = ohlcv_raw[ohlcv_raw['symbol'] == sym]['ts'].min()
    ts_max = ohlcv_raw[ohlcv_raw['symbol'] == sym]['ts'].max()
    print(f"  {sym}: OHLCV {n_ohlcv} rows, OI {n_oi} rows, {ts_min} ~ {ts_max}")

# ===== 对每个标的跑回测 =====
engine = SLTPEngine(**ENGINE_PARAMS)
all_trades = []
all_stats = {}

for sym in SYMBOLS:
    print(f"\n{'='*70}")
    print(f"  回测 {sym}")
    print(f"{'='*70}")

    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        print(f"  信号构建失败")
        continue

    print(f"  数据: {len(d6)} bars, {d6.index[0]} ~ {d6.index[-1]}")
    print(f"  信号: LONG={len(d6[d6['signal']==1])} SHORT={len(d6[d6['signal']==-1])} FLAT={len(d6[d6['signal']==0])}")

    signal = d6['signal'].astype(int)
    stats, trades, equity = engine.run(d6, signal)

    all_stats[sym] = stats
    print(f"\n  --- 绩效 ---")
    for k in ['TotalRet%', 'AnnRet%', 'MDD%', 'Sharpe', 'Calmar', 'Trades', 'WR%', 'PF', 'AvgWin%', 'AvgLoss%', 'AvgHold', 'Vol%']:
        print(f"    {k}: {stats.get(k)}")
    print(f"    ExitTypes: {stats.get('ExitTypes')}")
    print(f"    双轨偏差: {stats.get('discrepancy')}%")

    # 计算每笔交易入场时 IC
    for t in trades:
        entry_idx = t['entry_idx']
        if entry_idx >= 28 and entry_idx < len(d6):
            chunk = d6.iloc[entry_idx-28:entry_idx]
            valid = chunk.dropna(subset=['chg'])
            if 'fwd_ret' not in chunk.columns:
                # 计算 fwd_ret
                chunk = chunk.copy()
                chunk['fwd_ret'] = chunk['close'].shift(-6) / chunk['close'] - 1
                valid = chunk.dropna(subset=['chg', 'fwd_ret'])
            if len(valid) >= 15:
                ic, p = spearmanr(valid['chg'], valid['fwd_ret'])
                t['ic_at_entry'] = ic if not np.isnan(ic) else 0
            else:
                t['ic_at_entry'] = 0
        else:
            t['ic_at_entry'] = 0
        t['symbol'] = sym
        t['entry_time'] = d6.index[entry_idx] if entry_idx < len(d6) else None
        all_trades.append(t)

# ===== 全量交易明细 =====
print(f"\n\n{'='*120}")
print(f"  全量回测交易明细 ({len(all_trades)} 笔)")
print(f"{'='*120}")
print(f"{'#':>3} {'标的':<5} {'方向':<6} {'入场时间':<22} {'出场类型':<16} {'入场价':>12} {'出场价':>12} {'净收益%':>8} {'IC':>7} {'结果':>4}")
print("-" * 120)

for i, t in enumerate(all_trades, 1):
    sym = t['symbol']
    direction = 'LONG' if t['direction'] == 1 else 'SHORT'
    entry_time = str(t.get('entry_time', ''))[:19]
    exit_type = t['exit_type'][:14]
    ret_pct = t.get('capital_return', 0) * 100
    ic = t.get('ic_at_entry', 0)
    result = "WIN" if ret_pct > 0 else "LOSS"
    print(f"{i:>3} {sym:<5} {direction:<6} {entry_time:<22} {exit_type:<16} {t['entry_price']:>12.4f} {t['exit_price']:>12.4f} {ret_pct:>7.2f}% {ic:>7.4f} {result:>4}")

# ===== 汇总 =====
print(f"\n{'='*120}")
total_pnl = sum(t.get('capital_return', 0) for t in all_trades)
wins = len([t for t in all_trades if t.get('capital_return', 0) > 0])
total = len(all_trades)
print(f"总计: {total} 笔 | 胜: {wins} 负: {total-wins} | 胜率: {wins/total*100:.1f}% | 总收益: {total_pnl*100:.2f}%")

# ===== IC 区间统计 =====
print(f"\n{'='*120}")
print(f"  IC 区间胜率分析")
print(f"{'='*120}")
bins = [(-999, -0.1), (-0.1, 0), (0, 0.05), (0.05, 0.10), (0.10, 0.15), (0.15, 0.19), (0.19, 0.30), (0.30, 999)]
labels = ['IC<-0.1', '-0.1~0', '0~0.05', '0.05~0.10', '0.10~0.15', '0.15~0.19', '0.19~0.30', 'IC>0.30']
print(f"{'IC区间':<14} {'笔数':>4} {'胜率':>6} {'平均收益%':>10} {'总收益%':>10} {'盈利因子':>8}")
print("-" * 65)
for (lo, hi), label in zip(bins, labels):
    subset = [t for t in all_trades if lo < t.get('ic_at_entry', 0) <= hi]
    n = len(subset)
    if n == 0:
        print(f"{label:<14} {n:>4}   {'--':>6} {'--':>10} {'--':>10} {'--':>8}")
        continue
    w = [t for t in subset if t.get('capital_return', 0) > 0]
    l = [t for t in subset if t.get('capital_return', 0) <= 0]
    wr = len(w) / n * 100
    avg = np.mean([t.get('capital_return', 0) for t in subset]) * 100
    tot = sum([t.get('capital_return', 0) for t in subset]) * 100
    gp = sum(t.get('capital_return', 0) for t in w)
    gl = abs(sum(t.get('capital_return', 0) for t in l))
    pf = gp / gl if gl > 0 else float('inf')
    print(f"{label:<14} {n:>4} {wr:>5.1f}% {avg:>9.2f}% {tot:>9.2f}% {pf:>8.2f}")
