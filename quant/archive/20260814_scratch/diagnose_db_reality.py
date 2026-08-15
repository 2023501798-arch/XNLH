import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
from scipy.stats import spearmanr

from trading.signal_builder import build_signal
from backtest.portfolio_engine import PortfolioBacktestEngine
from backtest.engine import SLTPEngine

DB_PATH = 'D:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB_PATH)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

SYMBOLS = ['BTC', 'ETH', 'ZEC', 'HYPE']
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516

print("=" * 80)
print("  D:/XNLH/data/alpha_os.db 全标的真实回测诊断")
print("=" * 80)

single_engine = SLTPEngine(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
    stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
)

data_dict = {}

for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        print(f"[{sym}] 无有效信号数据")
        continue
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-1) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0
    d6['ic_7d'] = ic_7d
    
    # Gated
    sig_gated = d6['signal'].copy()
    for i in range(len(d6)):
        if sig_gated.iloc[i] != 0:
            ic_val = d6['ic_7d'].iloc[i]
            act_val = d6['activity'].iloc[i]
            if np.isnan(ic_val) or np.isnan(act_val) or not (ic_val > IC_THRESHOLD and act_val >= ACTIVITY_THRESHOLD):
                sig_gated.iloc[i] = 0
    d6['signal'] = sig_gated
    data_dict[sym] = d6
    
    _, trades_g, eq_g = single_engine.run(d6, sig_gated)
    n = len(trades_g)
    w = len([t for t in trades_g if t['net_return'] > 0])
    wr = w / n * 100 if n else 0
    gp = sum(t['capital_return'] for t in trades_g if t['capital_return'] > 0)
    gl = abs(sum(t['capital_return'] for t in trades_g if t['capital_return'] <= 0))
    pf = gp / gl if gl else 0
    ret = sum(t['capital_return'] for t in trades_g) * 100
    
    valid_ic = d6.dropna(subset=['oi_chg', 'fwd_ret'])
    full_ic, _ = spearmanr(valid_ic['oi_chg'], valid_ic['fwd_ret'])
    
    print(f"\n▶ 【{sym}】 (总 Bar 数: {len(d6)})")
    print(f"  时间跨度:     {d6.index[0]} -> {d6.index[-1]}")
    print(f"  全周期 6H IC: {full_ic:+.4f} | 7D IC > 0.10 比例: {(ic_7d > 0.10).sum() / len(ic_7d.dropna()) * 100:.1f}%")
    print(f"  Gated 交易数: {n} 笔 (胜 {w} / 负 {n-w}) | 胜率: {wr:.1f}% | PF: {pf:.2f} | 累计收益: {ret:+.1f}%")

# 组合回测 (HYPE + ZEC + ETH)
print("\n" + "=" * 80)
print("  组合全风控实盘撮合 (HYPE + ZEC + ETH, 各 1/3 等权)")
print("=" * 80)

port_engine = PortfolioBacktestEngine(
    weights={'HYPE': 1/3, 'ZEC': 1/3, 'ETH': 1/3},
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
    stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    max_positions=3, sweep_last_position=True, sweep_reserve=0.98,
    kill_switch_dd=0.10, kill_switch_daily_loss=0.05,
    kill_switch_cooldown_bars=2, initial_capital=547.4,
)

port_data = {s: data_dict[s] for s in ['HYPE', 'ZEC', 'ETH'] if s in data_dict}
res = port_engine.run(port_data)
eq = res['equity']
trades = res['trades']
n = len(trades)
wins = len([t for t in trades if t.get('capital_return', 0) > 0])
wr = wins / n * 100 if n else 0
gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
gl = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
pf = gp / gl if gl else 0
ret_pct = (eq.iloc[-1] / 547.4 - 1) * 100

print(f"  初始资金:   $547.40   ->   期末权益: ${eq.iloc[-1]:.2f} (累计收益: {ret_pct:+.2f}%)")
print(f"  交易总数:   {n} 笔 (胜 {wins} / 负 {n-wins}) | 胜率: {wr:.1f}% | PF: {pf:.2f}")
print(f"  最大回撤:   {res['stats'].get('MDD%', 'N/A')}% | 夏普比率: {res['stats'].get('Sharpe', 'N/A')}")
print(f"  熔断触发:   {res['kill_switch']['triggers']} 次")

print("\n  分标的表现:")
for sym in ['HYPE', 'ZEC', 'ETH']:
    st = [t for t in trades if t.get('symbol') == sym]
    if not st:
        continue
    sw = len([t for t in st if t.get('capital_return', 0) > 0])
    s_ret = sum(t.get('capital_return', 0) for t in st) * 100
    print(f"    {sym:<6}: 交易 {len(st):<4} 笔 | 胜率 {sw/len(st)*100:>5.1f}% | 贡献收益: {s_ret:>+7.2f}%")
