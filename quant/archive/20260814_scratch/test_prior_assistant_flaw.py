"""
Forensic Analysis of the Prior Assistant's Flawed Fix
=====================================================
Let's test all 4 cases:
Case 1: Original alpha_os.db (OHLCV = +8h, OI = 0h, relative diff = +8h)
Case 2: Prior Assistant's Shift (OHLCV = 0h, OI = -8h, relative diff = +8h!) -> Still +3778% because both were shifted!
Case 3: Genuine Alignment on alpha_os.db (OHLCV = 0h, OI = 0h, relative diff = 0h)
Case 4: Fresh Binance Vision data (_fresh_data2.db) (OHLCV = 0h, OI = 0h, relative diff = 0h)
"""
import sys, os, sqlite3, pandas as pd, numpy as np
from scipy.stats import spearmanr

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

LOCAL_DB = 'd:/XNLH/data/alpha_os.db'
FRESH_DB = 'd:/XNLH/quant/scratch/_fresh_data2.db'

V12 = dict(
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    bars_per_year=1460, pos_size=0.33, leverage=1.0,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05
)

def run_portfolio_test(ohlcv_df, oi_df, label):
    engine = SLTPEngine(**V12)
    all_trades = []
    
    for sym in ['ETH', 'BTC', 'HYPE']:
        d6 = build_signal(sym, ohlcv_df, oi_df, 24, 20)
        if d6 is None: continue
        
        d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
        d6['activity'] = d6['chg'].abs().rolling(28).mean()
        ic_vals = pd.Series(np.nan, index=d6.index)
        for i in range(28, len(d6)):
            chunk = d6.iloc[i - 28:i]
            valid = chunk.dropna(subset=['chg', 'fwd_ret'])
            if len(valid) >= 15:
                ic, _ = spearmanr(valid['chg'], valid['fwd_ret'])
                ic_vals.iloc[i] = ic
        d6['ic_7d'] = ic_vals
        
        gated_signal = d6['signal'].copy()
        for i in range(len(d6)):
            if gated_signal.iloc[i] != 0:
                act = d6['activity'].iloc[i]
                ic = d6['ic_7d'].iloc[i]
                if np.isnan(act) or np.isnan(ic) or act < 0.014516 or ic <= 0.10:
                    gated_signal.iloc[i] = 0
                    
        _, trades, _ = engine.run(d6, gated_signal)
        for t in trades:
            t['symbol'] = sym
            t['entry_time'] = str(d6.index[t['entry_idx']])
            t['exit_time'] = str(d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1])
        all_trades.extend(trades)
        
    all_trades.sort(key=lambda x: x['exit_time'])
    in_range = [t for t in all_trades if '2025-05-01' <= t['entry_time'][:10] <= '2026-07-31']
    
    bal = 547.0
    wins = 0
    for t in in_range:
        pnl = bal * (1/3) * t['net_return']
        bal += pnl
        if t['net_return'] > 0: wins += 1
        
    wr = (wins / len(in_range) * 100) if in_range else 0
    ret = ((bal / 547.0) - 1) * 100
    print(f"  {label:<45} | 交易: {len(in_range):>4} 笔 | 胜率: {wr:>5.1f}% | 收益: {ret:>+9.2f}% | 期末: ${bal:>9.2f}")

conn_l = sqlite3.connect(LOCAL_DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE ts >= '2025-04-01' AND ts <= '2026-08-01'", conn_l)
oi_raw = pd.read_sql("SELECT * FROM open_interest WHERE ts >= '2025-04-01' AND ts <= '2026-08-01'", conn_l)
conn_l.close()

conn_f = sqlite3.connect(FRESH_DB)
ohlcv_fresh = pd.read_sql("SELECT * FROM ohlcv_1h WHERE ts >= '2025-04-01' AND ts <= '2026-08-01'", conn_f)
oi_fresh = pd.read_sql("SELECT * FROM open_interest WHERE ts >= '2025-04-01' AND ts <= '2026-08-01'", conn_f)
conn_f.close()

def shift_ts(df, hours):
    d = df.copy()
    d['ts'] = (pd.to_datetime(d['ts'], utc=True) + pd.Timedelta(hours=hours)).dt.strftime('%Y-%m-%dT%H:%M:%S')
    return d

print("=" * 110)
print("  【穿透实验：为什么前一个助手得出了错误结论？】")
print("=" * 110)

# Case 1: 原版 alpha_os.db
run_portfolio_test(ohlcv_raw, oi_raw, "Case 1: 原版 alpha_os.db (相对错位 8h)")

# Case 2: 前一个助手的错误修复 (把两张表一起 -8h，相对错位仍然是 8h!)
ohlcv_both_shifted = shift_ts(ohlcv_raw, -8)
oi_both_shifted = shift_ts(oi_raw, -8)
run_portfolio_test(ohlcv_both_shifted, oi_both_shifted, "Case 2: 错误修复 (两张表一起-8h, 仍错位8h)")

# Case 3: 真正正确修复 (只将 K线 -8h 恢复到 UTC，OI 保持 0h 不动)
ohlcv_fixed_only = shift_ts(ohlcv_raw, -8)
oi_kept_utc = oi_raw.copy()
run_portfolio_test(ohlcv_fixed_only, oi_kept_utc, "Case 3: 真正对齐 (只修K线-8h, OI保持UTC 0h)")

# Case 4: 币安官方新库 (_fresh_data2.db)
run_portfolio_test(ohlcv_fresh, oi_fresh, "Case 4: 币安官方新库 (_fresh_data2.db 纯正UTC)")

print("=" * 110)
