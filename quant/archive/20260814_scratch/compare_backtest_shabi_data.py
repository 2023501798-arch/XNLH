import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

import sqlite3
import pandas as pd
from trading.signal_builder import build_signal
from backtest.portfolio_engine import PortfolioBacktestEngine

V18_PARAMS = dict(
    weights={'HYPE': 1/3, 'ZEC': 1/3, 'ETH': 1/3},
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
    stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    max_positions=3, sweep_last_position=True, sweep_reserve=0.98,
    kill_switch_dd=0.10, kill_switch_daily_loss=0.05,
    kill_switch_cooldown_bars=2, initial_capital=547.4,
)

def run_db_backtest(db_path, label):
    conn = sqlite3.connect(db_path)
    ohlcv = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
    oi = pd.read_sql("SELECT * FROM open_interest", conn)
    conn.close()
    
    data_dict = {}
    for sym in ['HYPE', 'ZEC', 'ETH']:
        d6 = build_signal(sym, ohlcv, oi, lookback=24, threshold=20)
        if d6 is not None:
            data_dict[sym] = d6
            
    engine = PortfolioBacktestEngine(**V18_PARAMS)
    res = engine.run(data_dict)
    eq = res['equity']
    trades = res['trades']
    n = len(trades)
    wins = len([t for t in trades if t.get('capital_return', 0) > 0])
    wr = wins / n * 100 if n else 0
    ret = (eq.iloc[-1] / 547.4 - 1) * 100
    
    print(f"\n▶ 【{label}】")
    print(f"  初始资金: $547.40 -> 期末权益: ${eq.iloc[-1]:.2f} (累计: {ret:+.2f}%)")
    print(f"  交易总数: {n} 笔 | 胜率: {wr:.1f}% | 熔断: {res['kill_switch']['triggers']} 次")

print("=" * 80)
print("  回测结果横向对账: shabi/alpha_os.db VS data/alpha_os.db")
print("=" * 80)

run_db_backtest('D:/XNLH/shabi/alpha_os.db', 'shabi/alpha_os.db (包含本地采集器实时段)')
run_db_backtest('D:/XNLH/data/alpha_os.db', 'data/alpha_os.db (官方 Binance Vision 归档)')
