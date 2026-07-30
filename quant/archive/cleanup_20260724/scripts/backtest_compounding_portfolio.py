import sys
sys.path.insert(0, 'D:/XNLH/quant')
from backtest.backtest_oiv_6h import load_data, generate_signals, SLTPEngine, FIXED_SL, TRAILING_SL, TAKE_PROFIT, MAX_HOLD, FEE
import pandas as pd
import numpy as np

def run_portfolio_compounding(start_date, end_date, initial_capital=547.0):
    symbols = ['BTC', 'HYPE', 'ZEC']
    weights = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

    # Load 6H data for each symbol
    sym_data = {}
    sym_signals = {}
    
    # We load data with extra lookback prior to start_date for indicator warm-up
    warmup_start = '2026-01-01' if start_date > '2026-02-01' else '2025-11-01'
    
    for sym in symbols:
        data = load_data(sym, '2026-01-01', end_date)
        if data is None or data.empty:
            print(f"Failed to load data for {sym}")
            return None
        signals = generate_signals(data)
        
        # Filter data from start_date to end_date
        sym_data[sym] = data
        sym_signals[sym] = signals

    # Standard SLTPEngine execution per symbol
    sym_trades = []
    
    for sym in symbols:
        data = sym_data[sym]
        signals = sym_signals[sym]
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
                    sym_trades.append({
                        'symbol': sym,
                        'entry_time': entry_time,
                        'exit_time': exit_time,
                        'direction': 'LONG' if t['direction'] == 1 else 'SHORT',
                        'entry_price': t['entry_price'],
                        'exit_price': t['exit_price'],
                        'exit_type': t['exit_type'],
                        'net_ret': net_ret,
                        'weight': weights[sym]
                    })

    if not sym_trades:
        print("No trades found in interval.")
        return None

    # Chronologically sort all portfolio trades for compounding execution
    trades_df = pd.DataFrame(sym_trades).sort_values('exit_time')

    # Compounding Equity Curve calculation
    current_equity = initial_capital
    equity_curve = [initial_capital]
    trade_logs = []

    win_count = 0
    for _, t in trades_df.iterrows():
        allocated = current_equity * t['weight']
        pnl = allocated * t['net_ret']
        current_equity += pnl
        equity_curve.append(current_equity)
        
        is_win = t['net_ret'] > 0
        if is_win:
            win_count += 1
            
        trade_logs.append({
            'symbol': t['symbol'],
            'entry_time': t['entry_time'],
            'exit_time': t['exit_time'],
            'direction': t['direction'],
            'net_ret': t['net_ret'],
            'pnl_usdt': pnl,
            'equity_after': current_equity
        })

    # Max Drawdown calculation on Compounding Equity Curve
    eq_series = pd.Series(equity_curve)
    peak = eq_series.cummax()
    drawdown = (eq_series - peak) / peak
    mdd = drawdown.min()

    total_return_pct = (current_equity - initial_capital) / initial_capital
    win_rate = win_count / len(trades_df)

    return {
        'start_date': start_date,
        'end_date': end_date,
        'initial_capital': initial_capital,
        'final_equity': current_equity,
        'net_profit': current_equity - initial_capital,
        'total_return_pct': total_return_pct,
        'total_trades': len(trades_df),
        'win_rate': win_rate,
        'mdd': mdd,
        'trade_logs': trade_logs
    }

def main():
    print("=" * 80)
    print("      COMPOUNDING PORTFOLIO PERFORMANCE ($547 INITIAL CAPITAL)      ")
    print("=" * 80)

    # 1. Half Year: 2026-01-01 to 2026-07-20
    half_year = run_portfolio_compounding('2026-01-01', '2026-07-20', 547.0)
    if half_year:
        print("\n" + "🟢 [近半年 1.1 ~ 7.20 复利回测报告]")
        print(f"  初始本金 (Initial Capital)   : ${half_year['initial_capital']:.2f} USDT")
        print(f"  复利后最终本金 (Final Equity): ${half_year['final_equity']:.2f} USDT")
        print(f"  净利润 (Net Profit)          : +${half_year['net_profit']:.2f} USDT")
        print(f"  累计净收益率 (Total Return)  : {half_year['total_return_pct']*100:+.2f}%")
        print(f"  总交易笔数 (Total Trades)    : {half_year['total_trades']} 笔")
        print(f"  胜率 (Win Rate)              : {half_year['win_rate']:.1%}")
        print(f"  最大复利回撤 (Max Drawdown)  : {half_year['mdd']*100:.2f}%")

    # 2. Past Two Months: 2026-05-20 to 2026-07-20
    two_months = run_portfolio_compounding('2026-05-20', '2026-07-20', 547.0)
    if two_months:
        print("\n" + "🔵 [近两个月 5.20 ~ 7.20 复利回测报告]")
        print(f"  初始本金 (Initial Capital)   : ${two_months['initial_capital']:.2f} USDT")
        print(f"  复利后最终本金 (Final Equity): ${two_months['final_equity']:.2f} USDT")
        print(f"  净利润 (Net Profit)          : +${two_months['net_profit']:.2f} USDT")
        print(f"  累计净收益率 (Total Return)  : {two_months['total_return_pct']*100:+.2f}%")
        print(f"  总交易笔数 (Total Trades)    : {two_months['total_trades']} 笔")
        print(f"  胜率 (Win Rate)              : {two_months['win_rate']:.1%}")
        print(f"  最大复利回撤 (Max Drawdown)  : {two_months['mdd']*100:.2f}%")
    print("=" * 80)

if __name__ == '__main__':
    main()
