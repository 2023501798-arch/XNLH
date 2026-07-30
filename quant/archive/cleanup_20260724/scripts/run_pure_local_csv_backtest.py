import pandas as pd
import numpy as np
import sys
sys.path.insert(0, 'D:/XNLH')
sys.path.insert(0, 'D:/XNLH/quant')
from backtest.backtest_oiv_6h import generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE

def main():
    print("=" * 75)
    print("      PURE LOCAL FULL DATA BACKTEST (UP TO 2026-07-22 TODAY)      ")
    print("=" * 75)

    symbols = ['BTC', 'HYPE', 'ZEC']
    weights = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

    all_recent_trades = []

    for sym in symbols:
        kline_path = f"quant/data/{sym}_ohlcv.csv"
        oi_path = f"quant/data/{sym}_oi.csv"

        df_k = pd.read_csv(kline_path)
        df_o = pd.read_csv(oi_path)

        df_k['ts'] = pd.to_datetime(df_k['ts'], format='mixed')
        df_o['ts'] = pd.to_datetime(df_o['ts'], format='mixed')

        df_o = df_o.rename(columns={'oi': 'sum_open_interest'})
        df = pd.merge_asof(df_k.sort_values('ts'), df_o[['ts', 'sum_open_interest']].sort_values('ts'), on='ts').set_index('ts')
        df = df[~df.index.duplicated(keep='first')].sort_index()
        df['factor'] = df['sum_open_interest'].pct_change(6)

        signals = generate_signals(df)
        df_price = df[['open', 'high', 'low', 'close']].copy()

        engine = SLTPEngine(
            fixed_sl=FIXED_SL,
            trailing_sl=TRAILING_SL,
            take_profit=TAKE_PROFIT,
            pos_size=weights[sym],
            fee=FEE,
            max_hold=MAX_HOLD,
            bars_per_year=1460,
        )

        results, trades, equity = engine.run(df_price, signals)

        today_start_ts = pd.to_datetime('2026-07-22 00:00:00')
        for t in trades:
            e_idx = t['entry_idx']
            x_idx = t['exit_idx']
            if e_idx < len(df_price.index) and x_idx < len(df_price.index):
                entry_time = df_price.index[e_idx]
                exit_time = df_price.index[x_idx]
                if entry_time >= today_start_ts or exit_time >= today_start_ts:
                    ret = (t['exit_price'] / t['entry_price'] - 1) if t['direction'] == 1 else (1 - t['exit_price'] / t['entry_price'])
                    net_ret = ret - FEE * 2
                    all_recent_trades.append({
                        'symbol': sym,
                        'entry_time': str(entry_time),
                        'exit_time': str(exit_time),
                        'direction': 'LONG' if t['direction'] == 1 else 'SHORT',
                        'entry_price': round(t['entry_price'], 3),
                        'exit_price': round(t['exit_price'], 3),
                        'exit_type': t['exit_type'],
                        'net_ret': f"{net_ret*100:+.2f}%",
                        'portfolio_pnl': f"{net_ret * weights[sym] * 100:+.2f}%"
                    })

    if not all_recent_trades:
        print("No today trades in pure local CSV backtest.")
        return

    trades_df = pd.DataFrame(all_recent_trades).sort_values('entry_time', ascending=False)
    print("\n" + "=" * 75)
    print(f"      LOCAL BACKTEST TODAY TRADES (2026-07-22)      ")
    print("=" * 75)
    print(trades_df.to_string(index=False))
    print("=" * 75)

if __name__ == '__main__':
    main()
