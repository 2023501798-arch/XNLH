import sys, os, sqlite3, pandas as pd, numpy as np
sys.path.insert(0, 'd:/XNLH/quant')
from backtest.portfolio_engine import PortfolioBacktestEngine
from trading.signal_builder import build_signal
from scipy.stats import spearmanr

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
ohlcv_raw = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY ts ASC', conn)
oi_raw = pd.read_sql('SELECT * FROM open_interest ORDER BY ts ASC', conn)
conn.close()

live_universe = ['HYPE', 'ZEC', 'ETH']
weights = {'HYPE': 0.40, 'ZEC': 0.30, 'ETH': 0.30}
frames = {}
for sym in live_universe:
    d = ohlcv_raw[ohlcv_raw['symbol'] == sym].copy()
    oi = oi_raw[oi_raw['symbol'] == sym].copy()
    d6 = build_signal(sym, d, oi, lookback=24, threshold=20)
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0
    signal_gated = d6['signal'].astype(int).copy()
    for i in range(len(d6)):
        if signal_gated.iloc[i] != 0:
            ic_val = ic_7d.iloc[i]
            if pd.isna(ic_val) or ic_val < 0.10:
                signal_gated.iloc[i] = 0
    d6['signal'] = signal_gated
    frames[sym] = d6

frames_full = {sym: df[df.index >= '2025-06-01'].copy() for sym, df in frames.items()}
port = PortfolioBacktestEngine(weights=weights, max_positions=3, initial_capital=547.0, fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05)
res = port.run(frames_full)
trades = res['trades']
print(f"Total trades: {len(trades)}")

timeline = sorted(set().union(*[set(df.index) for df in frames_full.values()]))
for i, t in enumerate(trades[-15:], len(trades)-14):
    en_t = timeline[t['entry_idx']]
    ex_t = timeline[t['exit_idx']]
    print(f"#{i} | {t['symbol']} | dir={t['direction']} | entry_ts={en_t} | exit_ts={ex_t} | entry_p={t['entry_price']:.4f} | exit_p={t['exit_price']:.4f} | type={t['exit_type']} | net_ret={t['net_return']*100:+.2f}% | cap_ret={t['capital_return']*100:+.2f}%")
