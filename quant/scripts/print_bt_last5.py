import sys
sys.path.insert(0, '/opt/xnlh')
import pandas as pd
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

db_path = find_db()
symbols = ['BTC', 'HYPE', 'ZEC']
engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, fee=0.0005, slippage=0.0001, pos_size=0.40)
ohlcv_raw, oi_raw = load_data(db_path, symbols, '2026-07-25', '2026-08-02')

all_trades = []
for sym in symbols:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is None: continue
    _, trades, _ = engine.run(d6, d6['signal'])
    for t in trades:
        t['symbol'] = sym
        t['entry_time'] = d6.index[t['entry_idx']]
        t['exit_time'] = d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1]
        all_trades.append(t)

# 过滤掉 force_close 末端强平截断，只保留真实完结交易
closed_trades = [t for t in all_trades if t['exit_type'] != 'force_close']
closed_trades.sort(key=lambda x: x['exit_time'])
last5 = closed_trades[-5:]

print("=== 回测引擎最新【真正完结】的最后 5 笔交易 ===")
for i, t in enumerate(last5, 1):
    en_utc = str(t['entry_time'])
    ex_utc = str(t['exit_time'])
    en_bj = str(t['entry_time'] + pd.Timedelta(hours=8))[:19]
    ex_bj = str(t['exit_time'] + pd.Timedelta(hours=8))[:19]
    dir_str = "LONG (多)" if t['direction'] == 1 else "SHORT (空)"
    ret_pct = t['net_return'] * 100
    print(f"\n【完结单 #{i}】标的: {t['symbol']:<5} | 方向: {dir_str:<9} | 收益率: {ret_pct:+.2f}% | 出场原因: {t['exit_type']}")
    print(f"  开仓时刻: UTC {en_utc[:19]}  (北京时间 {en_bj})")
    print(f"  平仓时刻: UTC {ex_utc[:19]}  (北京时间 {ex_bj})")
    print(f"  成交价格: 入场价 {t['entry_price']:.3f} -> 出场价 {t['exit_price']:.3f}")
