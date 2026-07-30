"""
Test Orderbook Backtesting Engine
==================================
Run the imbalance>0.5 strategy through the new engine.
Compare results with/without slippage and latency.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import sqlite3, pandas as pd, numpy as np
from backtest.ob_engine import OBEngine

DB = 'D:/XNLH/data/market_data_server.duckdb'


def load_orderbook(symbol='BTC/USDT:USDT'):
    import duckdb
    con = duckdb.connect(DB, read_only=True)
    df = con.execute(
        f"SELECT timestamp, last_price, imbalance, spread, bid, ask, "
        f"bid_wall_20, ask_wall_20, buy_ratio "
        f"FROM ob_snapshots WHERE symbol='{symbol}' ORDER BY timestamp"
    ).fetchdf()
    con.close()
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    df['gap'] = df['timestamp'].diff().dt.total_seconds()
    return df[df['gap'] < 10].copy().reset_index(drop=True)


def compute_signals(df, threshold=0.5):
    """Simple imbalance > threshold signal."""
    return (df['imbalance'] > threshold).astype(int)


def run_test(data, name, **engine_kwargs):
    """Run a single backtest configuration."""
    signals = compute_signals(data)
    engine = OBEngine(**engine_kwargs)
    trades, equity = engine.run(data, signals)
    stats = engine.summary(trades, equity)
    return stats, trades


def main():
    print('=' * 75)
    print('  Orderbook Backtesting Engine — Test Results')
    print('=' * 75)

    # Load BTC data
    data = load_orderbook('BTC/USDT:USDT')
    print(f'  BTC: {len(data)} bars, {data["timestamp"].min()} -> {data["timestamp"].max()}')

    # Test configurations
    configs = [
        {
            'name': 'Baseline (no slippage, no latency)',
            'fee_taker': 0.0005, 'fee_maker': 0.0002,
            'slippage_bps': 0, 'latency_bars': 0,
            'max_hold_hours': 4, 'trailing_stop': 0.10,
            'hard_stop': 0.15, 'pos_pct': 0.1, 'leverage': 2.0,
        },
        {
            'name': 'Realistic (1bps slippage, 1-bar latency)',
            'fee_taker': 0.0005, 'fee_maker': 0.0002,
            'slippage_bps': 1.0, 'latency_bars': 1,
            'max_hold_hours': 4, 'trailing_stop': 0.10,
            'hard_stop': 0.15, 'pos_pct': 0.1, 'leverage': 2.0,
        },
        {
            'name': 'Conservative (2bps slippage, 2-bar latency)',
            'fee_taker': 0.0005, 'fee_maker': 0.0002,
            'slippage_bps': 2.0, 'latency_bars': 2,
            'max_hold_hours': 4, 'trailing_stop': 0.10,
            'hard_stop': 0.15, 'pos_pct': 0.1, 'leverage': 2.0,
        },
        {
            'name': 'Tighter SL (5% hard stop)',
            'fee_taker': 0.0005, 'fee_maker': 0.0002,
            'slippage_bps': 1.0, 'latency_bars': 1,
            'max_hold_hours': 4, 'trailing_stop': 0.10,
            'hard_stop': 0.05, 'pos_pct': 0.1, 'leverage': 2.0,
        },
        {
            'name': 'Larger position (20%)',
            'fee_taker': 0.0005, 'fee_maker': 0.0002,
            'slippage_bps': 1.0, 'latency_bars': 1,
            'max_hold_hours': 4, 'trailing_stop': 0.10,
            'hard_stop': 0.15, 'pos_pct': 0.2, 'leverage': 2.0,
        },
        {
            'name': 'Higher leverage (5x)',
            'fee_taker': 0.0005, 'fee_maker': 0.0002,
            'slippage_bps': 1.0, 'latency_bars': 1,
            'max_hold_hours': 4, 'trailing_stop': 0.10,
            'hard_stop': 0.15, 'pos_pct': 0.1, 'leverage': 5.0,
        },
    ]

    print(f'\n  {"Config":<35} {"Trades":>7} {"WR%":>6} {"AvgRet":>8} {"PF":>6} {"Return":>8} {"MDD":>7} {"Sharpe":>7}')
    print(f'  {"-"*85}')

    for cfg in configs:
        name = cfg.pop('name')
        stats, trades = run_test(data, name, **cfg)
        cfg['name'] = name  # restore

        print(f'  {name:<35} {stats["trades"]:>7} {stats["win_rate"]:>5.1f}% '
              f'{stats["avg_return"]:>+7.3f}% {stats["profit_factor"]:>5.2f} '
              f'{stats["total_return"]:>+7.1f}% {stats["max_drawdown"]:>6.1f}% '
              f'{stats["sharpe"]:>6.3f}')

    # Best config detail
    print(f'\n  {"="*60}')
    print(f'  Best config detail (Realistic):')
    cfg = configs[1]  # Realistic
    name = cfg.pop('name')
    stats, trades = run_test(data, name, **cfg)

    # Exit reasons
    reasons = {}
    for t in trades:
        r = t['reason']
        if r not in reasons:
            reasons[r] = {'n': 0, 'ret': []}
        reasons[r]['n'] += 1
        reasons[r]['ret'].append(t['return'])

    print(f'  Exit reasons:')
    for r, s in sorted(reasons.items(), key=lambda x: -x[1]['n']):
        print(f'    {r:<15} {s["n"]:>4}  avg={np.mean(s["ret"])*100:+.2f}%')

    # Monthly
    equity_df = pd.DataFrame([(t['exit_time'], t['pnl']) for t in trades], columns=['time', 'pnl'])
    equity_df['time'] = pd.to_datetime(equity_df['time'])
    equity_df['month'] = equity_df['time'].dt.to_period('M')
    monthly = equity_df.groupby('month')['pnl'].sum()

    print(f'\n  Monthly P&L:')
    for m, pnl in monthly.items():
        bar = '+' * max(0, int(pnl * 1000)) if pnl > 0 else '-' * max(0, int(-pnl * 1000))
        print(f'    {m} {pnl*100:>+7.2f}%  {bar}')

    print(f'\n  {"="*60}')


if __name__ == '__main__':
    main()
