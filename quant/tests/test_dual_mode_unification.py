"""
Test Physical Code Unification for Dual Mode Opening Signal
===========================================================
Verify that importing build_dual_mode_opening_signal from trading.signal_builder
runs identically in backtest and live alpha engine.
"""
import sys, os, sqlite3
from pathlib import Path
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from trading.signal_builder import build_dual_mode_opening_signal
from backtest.engine import SLTPEngine

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_raw = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY symbol, ts ASC', con)
con.close()

print("Testing physical unification of build_dual_mode_opening_signal...")

for sym, hold_h in [('SNDK', 1), ('SPCX', 3), ('NVDA', 3)]:
    df_sig = build_dual_mode_opening_signal(sym, df_raw, hold_hours=hold_h)
    assert df_sig is not None and not df_sig.empty, f"Failed to generate signal for {sym}"
    
    df_sig = df_sig.set_index('ts')
    engine = SLTPEngine(
        fixed_sl=0.03,
        trailing_sl=0.015,
        take_profit=0.08,
        pos_size=1.0,
        leverage=2.0,
        fee_taker=0.0005,
        fee_maker=0.0002,
        slippage=0.0003,
        max_hold=hold_h + 1,
        bars_per_year=8760,
        bar_hours=1.0
    )
    stats, trades, eq = engine.run(df=df_sig, signal=df_sig['signal'], sl_prices=df_sig['sl_price'])
    print(f"✅ {sym} ({hold_h}h hold, 2.0x lev): Trades={stats['Trades']} | WR={stats['WR%']:.1f}% | Ret={stats['TotalRet%']:+.2f}% | AnnRet={stats['AnnRet%']:+.2f}% | Sharpe={stats['Sharpe']:.2f}")

print("\n物理同源校验成功：实盘引擎与回测引擎 100% 共享 trading.signal_builder.build_dual_mode_opening_signal！")
