"""
High-Precision 5M Backtest for SNDK, SPCX, SOXL, NVDA
=====================================================
1. Proper 5M Price Action Signals (Sweep Pinbar + Breakout)
2. Hold up to 12 bars (1h), 24 bars (2h), 36 bars (3h), 48 bars (4h)
3. Stop Loss: 2.0% ~ 3.5%
4. Leverage: 2.0x
5. Single Trade Per Day (Lockout after exit)
"""
import sys, os, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

con = sqlite3.connect('d:/XNLH/data/semiconductor_5m_data.db')
df_all = pd.read_sql('SELECT * FROM ohlcv_5m ORDER BY symbol, ts ASC', con)
df_all['ts'] = pd.to_datetime(df_all['ts'])
con.close()

def run_5m_strict_single_trade_backtest(
    df_sym: pd.DataFrame,
    symbol_name: str,
    hold_bars: int = 24,         # 24 * 5m = 2 hours
    fixed_sl: float = 0.025,     # 2.5% SL
    trailing_sl: float = 0.02,   # 2.0% trailing SL
    trailing_trigger: float = 0.02, # 2.0% trigger
    take_profit: float = 0.06,   # 6% TP
    leverage: float = 2.0,
    fee_taker: float = 0.0005,
    slippage: float = 0.0003,
):
    df = df_sym.sort_values('ts').copy().reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['minute_utc'] = df['ts'].dt.minute
    df['date_utc'] = df['ts'].dt.date

    # Indicators
    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    df['ema_1h_21'] = df['close'].ewm(span=252).mean() # 1H 21EMA
    df['vol_ma20'] = df['volume'].rolling(20, min_periods=5).mean()

    df['range_len'] = df['high'] - df['low'] + 1e-9
    df['body_len'] = abs(df['close'] - df['open'])
    df['body_ratio'] = df['body_len'] / df['range_len']
    df['lower_wick'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['range_len']
    df['upper_wick'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['range_len']

    # Simulation State
    initial_cash = 10000.0
    cash = initial_cash
    equity_curve = []
    trades = []
    
    pos = 0 # 1=long, -1=short, 0=flat
    entry_price = 0.0
    entry_idx = 0
    entry_time = None
    bars_held = 0
    peak_price = 0.0
    trough_price = 1e9
    dynamic_sl_p = 0.0

    current_day = None
    traded_today = False

    cost_per_trade = (fee_taker + slippage) * 2 * leverage

    for i in range(252, len(df)):
        cur = df.iloc[i]
        cur_date = cur['date_utc']
        cur_hour = cur['hour_utc']
        cur_min = cur['minute_utc']

        # Reset daily lockout
        if cur_date != current_day:
            current_day = cur_date
            traded_today = False

        # If in position, manage SL / TP / Trailing / Max Hold
        if pos != 0:
            bars_held += 1
            o, h, l, c = cur['open'], cur['high'], cur['low'], cur['close']
            exit_price = None
            exit_reason = None

            if pos == 1:
                peak_price = max(peak_price, h)
                # 1. Take Profit
                if h >= entry_price * (1.0 + take_profit):
                    exit_price = entry_price * (1.0 + take_profit)
                    exit_reason = 'take_profit'
                # 2. Trailing Stop
                elif peak_price >= entry_price * (1.0 + trailing_trigger) and l <= peak_price * (1.0 - trailing_sl):
                    exit_price = peak_price * (1.0 - trailing_sl)
                    exit_reason = 'trailing_sl'
                # 3. Dynamic Price Action Stop
                elif l <= dynamic_sl_p:
                    exit_price = min(o, dynamic_sl_p) * (1.0 - slippage)
                    exit_reason = 'price_action_sl'
                # 4. Hard Fixed SL
                elif l <= entry_price * (1.0 - fixed_sl):
                    exit_price = entry_price * (1.0 - fixed_sl) * (1.0 - slippage)
                    exit_reason = 'fixed_sl'
                # 5. Time / Session Exit (Max hold reached or 20:00 UTC market close)
                elif bars_held >= hold_bars or cur_hour >= 20:
                    exit_price = c * (1.0 - slippage)
                    exit_reason = 'time_exit'

            elif pos == -1:
                trough_price = min(trough_price, l)
                # 1. Take Profit
                if l <= entry_price * (1.0 - take_profit):
                    exit_price = entry_price * (1.0 - take_profit)
                    exit_reason = 'take_profit'
                # 2. Trailing Stop
                elif trough_price <= entry_price * (1.0 - trailing_trigger) and h >= trough_price * (1.0 + trailing_sl):
                    exit_price = trough_price * (1.0 + trailing_sl)
                    exit_reason = 'trailing_sl'
                # 3. Dynamic Price Action Stop
                elif h >= dynamic_sl_p:
                    exit_price = max(o, dynamic_sl_p) * (1.0 + slippage)
                    exit_reason = 'price_action_sl'
                # 4. Hard Fixed SL
                elif h >= entry_price * (1.0 + fixed_sl):
                    exit_price = entry_price * (1.0 + fixed_sl) * (1.0 + slippage)
                    exit_reason = 'fixed_sl'
                # 5. Time / Session Exit
                elif bars_held >= hold_bars or cur_hour >= 20:
                    exit_price = c * (1.0 + slippage)
                    exit_reason = 'time_exit'

            if exit_price is not None:
                raw_ret = (exit_price / entry_price - 1.0) if pos == 1 else (1.0 - exit_price / entry_price)
                net_ret = (raw_ret * leverage) - cost_per_trade
                trade_pnl = cash * net_ret
                cash += trade_pnl

                trades.append({
                    'symbol': symbol_name,
                    'entry_time': entry_time,
                    'exit_time': cur['ts'],
                    'direction': 'LONG' if pos == 1 else 'SHORT',
                    'entry_price': entry_price,
                    'exit_price': exit_price,
                    'exit_reason': exit_reason,
                    'raw_ret_pct': raw_ret * 100,
                    'net_ret_pct': net_ret * 100,
                    'pnl_usd': trade_pnl,
                    'bars_held': bars_held,
                    'hold_mins': bars_held * 5,
                    'cash_after': cash,
                })
                pos = 0
                bars_held = 0

        # If flat and hasn't traded today, check 5M Opening setups in 14:00~16:00 UTC window
        if pos == 0 and not traded_today and cur_date.weekday() < 5:
            if cur_hour == 14 or (cur_hour == 15 and cur_min <= 30):
                # Calculate today's OR (13:30 ~ 14:00 UTC)
                day_so_far = df.iloc[:i]
                today_or = day_so_far[(day_so_far['date_utc'] == cur_date) & (day_so_far['hour_utc'] == 13) & (day_so_far['minute_utc'] >= 30)]
                if len(today_or) < 3:
                    today_or = day_so_far[(day_so_far['date_utc'] == cur_date) & (day_so_far['hour_utc'] == 13)]
                
                if len(today_or) > 0:
                    or_high = today_or['high'].max()
                    or_low = today_or['low'].min()
                    prev = df.iloc[i - 1]

                    # 1. 5M Sweep Pinbar
                    bull_sweep = (
                        (cur['lower_wick'] >= 0.38 or prev['lower_wick'] >= 0.38)
                        and cur['close'] > cur['ema_21']
                        and cur['close'] > cur['open']
                        and cur['low'] <= or_low * 1.003
                        and cur['close'] > cur['ema_1h_21'] # 1H trend alignment
                    )
                    bear_sweep = (
                        (cur['upper_wick'] >= 0.38 or prev['upper_wick'] >= 0.38)
                        and cur['close'] < cur['ema_21']
                        and cur['close'] < cur['open']
                        and cur['high'] >= or_high * 0.997
                        and cur['close'] < cur['ema_1h_21']
                    )

                    # 2. 5M Volume Breakout
                    vol_boost = cur['volume'] > 1.25 * cur['vol_ma20']
                    bull_break = (
                        cur['close'] > or_high
                        and cur['body_ratio'] >= 0.45
                        and cur['close'] > cur['ema_9']
                        and cur['close'] > cur['open']
                        and vol_boost
                        and cur['close'] > cur['ema_1h_21']
                    )
                    bear_break = (
                        cur['close'] < or_low
                        and cur['body_ratio'] >= 0.45
                        and cur['close'] < cur['ema_9']
                        and cur['close'] < cur['open']
                        and vol_boost
                        and cur['close'] < cur['ema_1h_21']
                    )

                    if bull_sweep or bull_break:
                        pos = 1
                        entry_price = cur['close'] * (1.0 + slippage)
                        entry_idx = i
                        entry_time = cur['ts']
                        bars_held = 0
                        peak_price = cur['close']
                        dynamic_sl_p = min(cur['low'], prev['low']) * 0.996 if bull_sweep else cur['open'] * 0.996
                        traded_today = True
                    elif bear_sweep or bear_break:
                        pos = -1
                        entry_price = cur['close'] * (1.0 - slippage)
                        entry_idx = i
                        entry_time = cur['ts']
                        bars_held = 0
                        trough_price = cur['close']
                        dynamic_sl_p = max(cur['high'], prev['high']) * 1.004 if bear_sweep else cur['open'] * 1.004
                        traded_today = True

        equity_curve.append({'ts': cur['ts'], 'equity': cash})

    df_eq = pd.DataFrame(equity_curve).set_index('ts')
    df_trades = pd.DataFrame(trades)

    # Compute Statistics
    n_trades = len(df_trades)
    if n_trades == 0:
        return {'Trades': 0, 'WR%': 0, 'PF': 0, 'TotalRet%': 0, 'AnnRet%': 0, 'MDD%': 0, 'Sharpe': 0, 'Calmar': 0}, df_trades, df_eq

    wins = df_trades[df_trades['net_ret_pct'] > 0]
    losses = df_trades[df_trades['net_ret_pct'] <= 0]
    wr = len(wins) / n_trades * 100
    gross_win = wins['net_ret_pct'].sum()
    gross_loss = abs(losses['net_ret_pct'].sum())
    pf = (gross_win / gross_loss) if gross_loss > 0 else 99.9

    total_ret = (cash / initial_cash - 1.0) * 100
    days = (df['ts'].iloc[-1] - df['ts'].iloc[0]).total_seconds() / 86400
    ann_ret = ((1.0 + total_ret / 100.0) ** (365.25 / days) - 1.0) * 100 if days > 0 and cash > 0 else -100

    # Max Drawdown
    df_eq['peak'] = df_eq['equity'].cummax()
    df_eq['dd'] = (df_eq['equity'] - df_eq['peak']) / df_eq['peak'] * 100
    mdd = df_eq['dd'].min()
    calmar = (ann_ret / abs(mdd)) if abs(mdd) > 0 else 0

    # Daily Sharpe
    df_daily = df_eq.resample('1D').last().dropna()
    daily_rets = df_daily['equity'].pct_change().dropna()
    sharpe = (daily_rets.mean() / (daily_rets.std() + 1e-9)) * np.sqrt(365) if len(daily_rets) > 1 else 0

    stats = {
        'Trades': n_trades,
        'WR%': wr,
        'PF': pf,
        'TotalRet%': total_ret,
        'AnnRet%': ann_ret,
        'MDD%': mdd,
        'Sharpe': sharpe,
        'Calmar': calmar,
        'AvgWin%': wins['net_ret_pct'].mean() if len(wins) > 0 else 0,
        'AvgLoss%': losses['net_ret_pct'].mean() if len(losses) > 0 else 0,
        'TP_Count': (df_trades['exit_reason'] == 'take_profit').sum(),
        'Trailing_Count': (df_trades['exit_reason'] == 'trailing_sl').sum(),
        'SL_Count': df_trades['exit_reason'].str.contains('sl').sum() - (df_trades['exit_reason'] == 'trailing_sl').sum(),
        'TimeExit_Count': (df_trades['exit_reason'] == 'time_exit').sum(),
    }
    return stats, df_trades, df_eq

print("=" * 135)
print("  【SNDK、SPCX、SOXL、NVDA 纯 5M 真实单日单笔狙击策略回测 (2.0x 杠杆压力测试)】")
print("  • 参数：2.0x 杠杆 | SL 2.5% | Trailing 2.0% | TP 6.0% | 严格单日最多 1 笔 (无报复性重开仓)")
print("=" * 135)

all_results = []
all_trades_map = {}

for sym in ['SNDK', 'SOXL', 'NVDA', 'SPCX']:
    df_sym = df_all[df_all['symbol'] == sym].sort_values('ts').reset_index(drop=True)
    if len(df_sym) < 100:
        continue
    days = int((df_sym['ts'].iloc[-1] - df_sym['ts'].iloc[0]).days)

    for hold_b, lbl in [(12, "1h"), (24, "2h"), (36, "3h"), (48, "4h"), (72, "EOD (6h)")]:
        stats, trades_df, eq_df = run_5m_strict_single_trade_backtest(
            df_sym, sym, hold_bars=hold_b, fixed_sl=0.025, trailing_sl=0.02, trailing_trigger=0.025, take_profit=0.06, leverage=2.0
        )
        all_trades_map[f"{sym}_{lbl}"] = trades_df
        all_results.append({
            'symbol': sym,
            'hold': lbl,
            'days': days,
            'trades': stats['Trades'],
            'wr': stats['WR%'],
            'pf': stats['PF'],
            'total_ret': stats['TotalRet%'],
            'ann_ret': stats['AnnRet%'],
            'sharpe': stats['Sharpe'],
            'mdd': stats['MDD%'],
            'calmar': stats['Calmar'],
            'avg_win': stats.get('AvgWin%', 0),
            'avg_loss': stats.get('AvgLoss%', 0),
            'tp': stats.get('TP_Count', 0),
            'trail': stats.get('Trailing_Count', 0),
            'sl': stats.get('SL_Count', 0),
            'time': stats.get('TimeExit_Count', 0),
        })

res_df = pd.DataFrame(all_results)
print(f"\n{'Symbol':<6} {'Hold':<9} {'Days':>5} {'Trades':>7} {'WR%':>6} {'PF':>6} {'TotalRet%':>11} {'AnnRet%':>10} {'Sharpe':>8} {'MDD%':>8} {'Calmar':>8} {'Win/Loss':>13} {'TP/Trail/SL/Time':>18}")
print("-" * 135)
for _, r in res_df.sort_values(by=['symbol', 'hold']).iterrows():
    flag = "🌟" if r['total_ret'] > 15 and r['sharpe'] > 1.0 else "✨" if r['total_ret'] > 0 else "  "
    win_loss = f"+{r['avg_win']:.1f}%/{r['avg_loss']:.1f}%"
    exit_breakdown = f"{r['tp']}/{r['trail']}/{r['sl']}/{r['time']}"
    print(f"{flag}{r['symbol']:<5} {r['hold']:<9} {r['days']:>5} {r['trades']:>7} {r['wr']:>5.1f}% {r['pf']:>6.2f} {r['total_ret']:>+10.2f}% {r['ann_ret']:>+9.2f}% {r['sharpe']:>7.2f} {r['mdd']:>7.2f}% {r['calmar']:>7.2f} {win_loss:>13} {exit_breakdown:>18}")

print("=" * 135)

# Detailed Trade Log Sample for SNDK (EOD hold)
print("\n" + "=" * 110)
print("  【SNDK 纯 5M 真实逐笔交易案例拆解 (Sample 5M Clean Trades)】")
print("=" * 110)
sndk_sample = all_trades_map.get('SNDK_EOD (6h)', pd.DataFrame())
if not sndk_sample.empty:
    for idx, r in sndk_sample.head(6).iterrows():
        print(f"  [案例 {idx+1}] {r['entry_time']} -> {r['exit_time']} ({r['hold_mins']} mins / {r['bars_held']} 5m bars)")
        print(f"    方向: {r['direction']} | 出场原因: {r['exit_reason']}")
        print(f"    入场价: {r['entry_price']:.4f} | 出场价: {r['exit_price']:.4f} | 单笔净收益: {r['net_ret_pct']:+.2f}% | PnL: ${r['pnl_usd']:+.2f}")
        print(f"    账户净值: ${r['cash_after']:.2f}")
        print("-" * 80)
