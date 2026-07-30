import sys
sys.path.insert(0, 'D:/XNLH/quant')
from backtest.backtest_oiv_6h import load_data, generate_signals, SLTPEngine, LOOKBACK, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE
import pandas as pd
import numpy as np

def analyze_symbol(symbol):
    print("=" * 65)
    print(f"      SINGLE TRADE PNL DISTRIBUTION ANALYSIS ({symbol})     ")
    print("=" * 65)
    
    data = load_data(symbol, '2026-01-01', '2026-07-20')
    if data is None:
        return
    signals = generate_signals(data)
    df = data[['open', 'high', 'low', 'close']].copy()

    engine = SLTPEngine(
        fixed_sl=FIXED_SL,
        trailing_sl=TRAILING_SL,
        take_profit=TAKE_PROFIT,
        pos_size=0.33,
        fee=FEE,
        max_hold=MAX_HOLD,
        bars_per_year=1460,
    )

    results, trades, equity = engine.run(df, signals)
    
    if len(trades) > 0:
        trades_df = pd.DataFrame(trades)
        trades_df['real_pnl_pct'] = np.where(
            trades_df['direction'] == 1,
            (trades_df['exit_price'] / trades_df['entry_price'] - 1),
            -(trades_df['exit_price'] / trades_df['entry_price'] - 1)
        ) - FEE*2
        
        print(f"Total Trades: {len(trades_df)}")
        print(f"Win Rate   : {(trades_df['real_pnl_pct'] > 0).mean():.1%}")
        
        print("\nSingle Trade Return (PnL %) Statistics:")
        print(f"  Min Single PnL   : {trades_df['real_pnl_pct'].min()*100:.2f}%")
        print(f"  25th Percentile  : {trades_df['real_pnl_pct'].quantile(0.25)*100:.2f}%")
        print(f"  Median Single PnL: {trades_df['real_pnl_pct'].median()*100:.2f}%")
        print(f"  75th Percentile  : {trades_df['real_pnl_pct'].quantile(0.75)*100:.2f}%")
        print(f"  Max Single PnL   : {trades_df['real_pnl_pct'].max()*100:.2f}%")
        print(f"  Average PnL      : {trades_df['real_pnl_pct'].mean()*100:.2f}%")

        print("\nExit Reason Breakdown:")
        print(trades_df['exit_type'].value_counts())
        print()

def main():
    for sym in ['BTC', 'HYPE', 'ZEC']:
        analyze_symbol(sym)

if __name__ == '__main__':
    main()
