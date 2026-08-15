"""
Analyze Trailing SL Mechanics
"""
import sys, os, sqlite3, pandas as pd
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='ETH' ORDER BY ts ASC", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest WHERE symbol='ETH' ORDER BY ts ASC", conn)
conn.close()

d6 = build_signal('ETH', ohlcv_raw, oi_raw, lookback=24, threshold=20)
d6_2022 = d6[(d6.index >= '2022-01-01') & (d6.index <= '2022-12-31')].copy()

engine = SLTPEngine(fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005, stop_slippage_mult=3.0, funding_rate_per_8h=0.0001, max_hold_hours=24, bar_hours=6, pos_size=0.33, fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05)
stats, trades, eq = engine.run(d6_2022[['open', 'high', 'low', 'close']], d6_2022['signal'])

ts_list = [t for t in trades if t['exit_type'] == 'trailing_sl']
print('Trailing SL 交易总数:', len(ts_list))
mfes = [t['mfe']*100 for t in ts_list]
rets = [t['net_return']*100 for t in ts_list]
print(f'平均最高浮盈 (MFE): +{sum(mfes)/len(mfes):.2f}%')
print(f'平均最终出场盈亏: {sum(rets)/len(rets):.2f}%')
print('\n前 5 笔 Trailing SL 案例详情:')
for i, t in enumerate(ts_list[:5], 1):
    print(f"  案例 {i}: 进场价 ${t['entry_price']:.1f} ──> 期间最高浮盈 +{t['mfe']*100:.2f}% ──> 从高点回撤4%打掉止损 ──> 出场价 ${t['exit_price']:.1f} (单笔最终: {t['net_return']*100:+.2f}%)")
