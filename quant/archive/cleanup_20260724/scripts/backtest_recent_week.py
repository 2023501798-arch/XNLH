import sys
sys.path.insert(0, 'D:/XNLH/quant')
from backtest.backtest_oiv_6h import load_data, generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE
import pandas as pd
import numpy as np

def run_standard_recent_week_backtest():
    start_date = '2026-07-15'
    end_date = '2026-07-22'
    symbols = ['BTC', 'HYPE', 'ZEC']
    weights = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

    print("=" * 80)
    print(f"      STANDARD BACKTEST ENGINE (PAST 7 DAYS: {start_date} ~ {end_date})      ")
    print("=" * 80)

    all_trades = []

    for sym in symbols:
        data = load_data(sym, '2026-01-01', end_date)
        if data is None or data.empty:
            print(f"Failed to load data for {sym}")
            continue

        signals = generate_signals(data)
        df = data[['open', 'high', 'low', 'close']].copy()

        engine = SLTPEngine(
            fixed_sl=FIXED_SL,
            trailing_sl=TRAILING_SL,
            take_profit=TAKE_PROFIT,
            pos_size=weights[sym],
            fee=FEE,
            max_hold=MAX_HOLD,
            bars_per_year=1460,
        )

        results, trades, equity = engine.run(df, signals)
        
        start_ts = pd.to_datetime(start_date)
        for t in trades:
            e_idx = t['entry_idx']
            x_idx = t['exit_idx']
            if e_idx < len(df.index) and x_idx < len(df.index):
                entry_time = df.index[e_idx]
                exit_time = df.index[x_idx]
                if entry_time >= start_ts:
                    ret = (t['exit_price'] / t['entry_price'] - 1) if t['direction'] == 1 else (1 - t['exit_price'] / t['entry_price'])
                    net_ret = ret - FEE * 2
                    all_trades.append({
                        'symbol': sym,
                        'entry_time': entry_time,
                        'exit_time': exit_time,
                        'direction': 'LONG' if t['direction'] == 1 else 'SHORT',
                        'entry_price': t['entry_price'],
                        'exit_price': t['exit_price'],
                        'exit_type': t['exit_type'],
                        'net_ret': net_ret,
                        'weight': weights[sym],
                        'portfolio_pnl': net_ret * weights[sym]
                    })

    if not all_trades:
        print("No trades executed in the past 7 days.")
        return

    trades_df = pd.DataFrame(all_trades).sort_values('entry_time')

    print("\n" + "=" * 80)
    print("      RECENT 7 DAYS TRADES LISTING (STANDARD ENGINE)      ")
    print("=" * 80)
    
    display_df = trades_df[['symbol', 'entry_time', 'exit_time', 'direction', 'entry_price', 'exit_price', 'exit_type', 'net_ret', 'portfolio_pnl']].copy()
    display_df['net_ret'] = display_df['net_ret'].apply(lambda x: f"{x*100:+.2f}%")
    display_df['portfolio_pnl'] = display_df['portfolio_pnl'].apply(lambda x: f"{x*100:+.2f}%")
    print(display_df.to_string(index=False))

    total_portfolio_pnl = trades_df['portfolio_pnl'].sum()
    win_count = (trades_df['net_ret'] > 0).sum()
    win_rate = win_count / len(trades_df)

    print("\n" + "=" * 80)
    print("      RECENT 7 DAYS PERFORMANCE SUMMARY      ")
    print("=" * 80)
    print(f"  Total Trades Executed : {len(trades_df)} 笔")
    print(f"  Win Rate (胜率)       : {win_rate:.1%} ({win_count}/{len(trades_df)})")
    print(f"  Portfolio Net Return  : {total_portfolio_pnl*100:+.2f}% (组合本周净收益)")
    print("=" * 80)

if __name__ == '__main__':
    run_standard_recent_week_backtest()
