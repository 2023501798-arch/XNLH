import sys, os, sqlite3, pandas as pd, numpy as np
sys.path.insert(0, 'd:/XNLH/quant')
from backtest.portfolio_engine import PortfolioBacktestEngine
from trading.signal_builder import build_signal
from trading.strategy_config import config_manager

# Load actual production universe
cfg = config_manager.get_active_config()
actual_universe = cfg.universe
actual_weights = cfg.allocation_params.get('weights', {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366})
print(f"Active Production Config Universe: {actual_universe}")
print(f"Active Production Weights: {actual_weights}")

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
ohlcv_raw = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY ts ASC', conn)
oi_raw = pd.read_sql('SELECT * FROM open_interest ORDER BY ts ASC', conn)
conn.close()

frames = {}
for sym in actual_universe:
    d = ohlcv_raw[ohlcv_raw['symbol'] == sym].copy()
    oi = oi_raw[oi_raw['symbol'] == sym].copy()
    d6 = build_signal(sym, d, oi, lookback=24, threshold=20)
    frames[sym] = d6

frames_aug = {sym: df[df.index >= '2026-08-01'].copy() for sym, df in frames.items()}
port = PortfolioBacktestEngine(weights=actual_weights, max_positions=3, initial_capital=532.0, fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05)
res = port.run(frames_aug)
trades = res['trades']

print(f"\nAugust 2026 Trades on Actual Production Universe ({actual_universe}):")
timeline = sorted(set().union(*[set(df.index) for df in frames_aug.values()]))
for i, t in enumerate(trades, 1):
    en_t = timeline[t['entry_idx']]
    ex_t = timeline[t['exit_idx']]
    d_str = "LONG" if t['direction'] == 1 else "SHORT"
    print(f"#{i} | {t['symbol']} | {d_str} | entry={en_t.strftime('%m-%d %H:%M')} | exit={ex_t.strftime('%m-%d %H:%M')} | entry_p={t['entry_price']:.3f} | exit_p={t['exit_price']:.3f} | ret={t['net_return']*100:+.2f}% | type={t['exit_type']}")
