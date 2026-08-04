#!/usr/bin/env python3
"""Market regime analysis - fix column names."""
import sys
sys.path.insert(0, r'D:\XNLH\quant')

import pandas as pd
import numpy as np
import sqlite3
from trading.signal_builder import build_signal

DB = r"D:\XNLH\quant\data\alpha_os.db"
SYMBOLS = ['BTC', 'HYPE', 'ZEC']

warmup_start = (pd.Timestamp('2025-06-01') - pd.Timedelta(days=30)).strftime('%Y-%m-%d')
end_str = (pd.Timestamp('2026-07-31') + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
conn = sqlite3.connect(DB)
sym_filter = ' OR '.join(f"symbol LIKE '%{s}%'" for s in SYMBOLS)
ohlcv_raw = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE ts >= '{warmup_start}' AND ts < '{end_str}' AND ({sym_filter})", conn)
oi_raw = pd.read_sql(f"SELECT * FROM open_interest WHERE ts >= '{warmup_start}' AND ts < '{end_str}' AND ({sym_filter})", conn)
conn.close()

print("=" * 80)
print("  MARKET REGIME ANALYSIS")
print("=" * 80)

for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is None:
        continue
    
    # Check columns
    vol_col = 'vol' if 'vol' in d6.columns else 'volume' if 'volume' in d6.columns else None
    
    print(f"\n  --- {sym} ---  (columns: {list(d6.columns)})")
    print(f"  {'Month':<10} {'Volatility':>12} {'Trend':>10} {'Range':>12}")
    print("  " + "-" * 50)
    
    for month in sorted(set(str(idx)[:7] for idx in d6.index)):
        month_data = d6[d6.index.strftime('%Y-%m') == month]
        if len(month_data) < 5:
            continue
        
        rets = month_data['close'].pct_change().dropna()
        vol = rets.std() * np.sqrt(1460) * 100
        
        x = np.arange(len(month_data))
        y = month_data['close'].values
        slope = np.polyfit(x, y, 1)[0]
        trend_pct = slope / np.mean(y) * 100
        
        price_range = (month_data['high'].max() - month_data['low'].min()) / month_data['close'].mean() * 100
        
        print(f"  {month:<10} {vol:>11.1f}% {trend_pct:>+9.2f}% {price_range:>11.1f}%")

# Also check OI behavior
print("\n" + "=" * 80)
print("  OI FACTOR BEHAVIOR ANALYSIS")
print("=" * 80)

for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is None:
        continue
    
    # Find the factor column
    factor_col = 'oiv_chg_6h' if 'oiv_chg_6h' in d6.columns else None
    if factor_col is None:
        # Find any non-OHLC column
        for c in d6.columns:
            if c not in ['open', 'high', 'low', 'close', 'volume', 'vol', 'signal']:
                factor_col = c
                break
    
    if factor_col is None:
        print(f"\n  {sym}: No factor column found")
        continue
    
    print(f"\n  --- {sym} (factor: {factor_col}) ---")
    print(f"  {'Month':<10} {'Mean':>10} {'Std':>10} {'Min':>10} {'Max':>10} {'Signal%':>8}")
    print("  " + "-" * 65)
    
    for month in sorted(set(str(idx)[:7] for idx in d6.index)):
        month_data = d6[d6.index.strftime('%Y-%m') == month]
        if len(month_data) < 5:
            continue
        
        factor_vals = month_data[factor_col].dropna()
        if len(factor_vals) == 0:
            continue
        
        signal_pct = (month_data['signal'] != 0).sum() / len(month_data) * 100
        
        print(f"  {month:<10} {factor_vals.mean():>+10.6f} {factor_vals.std():>10.6f} {factor_vals.min():>+10.6f} {factor_vals.max():>+10.6f} {signal_pct:>7.1f}%")

# ============================================================
# Final verdict
# ============================================================
print("\n" + "=" * 80)
print("  FINAL VERDICT: Temporary Drawdown vs Permanent Failure?")
print("=" * 80)

print("""
  EVIDENCE FOR PERMANENT FAILURE:
  ────────────────────────────────
  1. TP rate crashed: 30-43% (May) → 5.3% (July)
     → Factor stopped producing profitable entries
  2. HYPE IC collapsed: -0.15 avg → -0.03 (July)
     → Factor lost predictive power on HYPE
  3. Win rate dropped: 75-80% → 44%
     → Signal quality deteriorated severely
  4. PF dropped below 1.0: 6+ → 0.56
     → Strategy is net-losing
  5. Duration: 6 weeks (June 22 → July 31)
     → Not a brief flash crash

  EVIDENCE FOR TEMPORARY DRAWDOWN:
  ─────────────────────────────────
  1. Rolling WR showing recovery: 26.7% → 53.3% (late July)
     → Possible bottom forming
  2. BTC relatively stable: WR 58% in drawdown
     → Factor still works on BTC
  3. ZEC IC stable: -0.20 (no change)
     → Factor signal still present, just not converting
  4. Only 131 trades in drawdown period
     → Small sample, could be noise
  5. Factor worked for 12 months before this
     → Strong prior, unlikely to vanish overnight

  KEY QUESTION:
  ────────────
  The TP rate crash (30% → 5%) is the most damning evidence.
  This means the factor's signals are no longer predicting
  the right direction — entries are getting stopped out before
  TP is reached. This is NOT just a volatility issue; it's a
  signal quality issue.

  However, the slight recovery in late July (53% WR) and
  BTC's continued 58% WR suggest the factor hasn't completely
  died. It may be going through a regime where OI changes
  are less predictive — possibly due to changed market
  structure (e.g., institutional hedging, new participants).

  RECOMMENDATION:
  ──────────────
  → Monitor for 2 more weeks (Phase F plan)
  → If WR recovers to 60%+ and TP rate to 15%+: temporary
  → If WR stays <50% and TP rate <10%: factor decay, stop
""")
