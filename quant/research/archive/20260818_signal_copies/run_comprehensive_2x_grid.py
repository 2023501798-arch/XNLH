"""
Comprehensive Multi-Asset & Multi-Horizon 2x Leverage Stress Test
==================================================================
Tests:
1. Signal Logic: Opening Price Action (Sweep Mode + Breakout Mode)
2. Holding Windows:
   - 1-Bar Fast Pulse (1-hour high-momentum capture)
   - 2-Bar Hold (2-hour impulse follow-through)
   - 3-Bar Hold (3-hour mid-session trend)
   - Full EOD Hold (until 20:00 UTC / 04:00 Beijing close)
3. Asset Coverage: SNDK, SPCX, MU, SOXL, NVDA, ETH, BTC
4. Risk/Reward Metrics: Total Return, Ann Return, Sharpe, MDD, Win Rate, Profit Factor, Calmar.
"""
import sys, os, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from quant.backtest.engine import SLTPEngine

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_all = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY symbol, ts ASC', con)
df_all['ts'] = pd.to_datetime(df_all['ts'])
con.close()

def generate_signals_with_hold_bars(df_input: pd.DataFrame, hold_bars: int = 1):
    """
    Generate signals with exact hold duration (1 to 6 bars).
    hold_bars = 1: Pulse (1 bar)
    hold_bars = 2..5: Holds for N bars then exits
    hold_bars = 6: Holds until 20:00 UTC EOD
    """
    df = df_input.sort_values('ts').copy().reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date
    df['weekday'] = df['ts'].dt.weekday

    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    df['range_len'] = df['high'] - df['low'] + 1e-9
    df['body_len'] = abs(df['close'] - df['open'])
    df['body_ratio'] = df['body_len'] / df['range_len']
    df['lower_wick'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['range_len']
    df['upper_wick'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['range_len']

    sig = pd.Series(0, index=df.index)
    sl_prices = pd.Series(np.nan, index=df.index)

    US_HOURS = set(range(13, 21))
    ENTRY_HOURS = {14, 15, 16}

    for cur_date in sorted(df['date_utc'].unique()):
        if cur_date.weekday() >= 5:
            continue

        day_mask = df['date_utc'] == cur_date
        day_df = df[day_mask]
        us_mask = day_df['hour_utc'].isin(US_HOURS)
        us_df = day_df[us_mask]
        if len(us_df) < 2:
            continue

        first_us = us_df.iloc[0]
        or_high = first_us['high']
        or_low = first_us['low']

        entered_today = False

        for idx in us_df.index:
            hr = df.loc[idx, 'hour_utc']

            if entered_today or hr not in ENTRY_HOURS or idx < 1:
                continue

            cur_bar = df.loc[idx]
            prev_bar = df.loc[idx - 1]

            # Mode A: Sweep
            bull_sweep = (
                (cur_bar['lower_wick'] > 0.38 or prev_bar['lower_wick'] > 0.38)
                and cur_bar['close'] > cur_bar['ema_21']
                and cur_bar['close'] > cur_bar['open']
            )
            bear_sweep = (
                (cur_bar['upper_wick'] > 0.38 or prev_bar['upper_wick'] > 0.38)
                and cur_bar['close'] < cur_bar['ema_21']
                and cur_bar['close'] < cur_bar['open']
            )

            # Mode B: Breakout
            bull_break = (
                cur_bar['close'] > or_high
                and cur_bar['body_ratio'] > 0.55
                and cur_bar['close'] > cur_bar['ema_9']
                and cur_bar['close'] > cur_bar['open']
            )
            bear_break = (
                cur_bar['close'] < or_low
                and cur_bar['body_ratio'] > 0.55
                and cur_bar['close'] < cur_bar['ema_9']
                and cur_bar['close'] < cur_bar['open']
            )

            if bull_sweep or bull_break:
                dir_val = 1
                sl_val = min(cur_bar['low'], prev_bar['low']) * 0.997 if bull_sweep else cur_bar['open'] * 0.997
            elif bear_sweep or bear_break:
                dir_val = -1
                sl_val = max(cur_bar['high'], prev_bar['high']) * 1.003 if bear_sweep else cur_bar['open'] * 1.003
            else:
                continue

            # Populate signal for exact hold_bars
            for k in range(hold_bars):
                target_idx = idx + k
                if target_idx < len(df) and df.loc[target_idx, 'date_utc'] == cur_date and df.loc[target_idx, 'hour_utc'] < 20:
                    sig.loc[target_idx] = dir_val
                    sl_prices.loc[target_idx] = sl_val
            entered_today = True

    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df

ALL_SYMBOLS = ['SNDK', 'SPCX', 'MU', 'SOXL', 'NVDA', 'ETH', 'BTC']
HOLD_OPTIONS = [1, 2, 3, 5]

print("=" * 125)
print("  【全标的 2x 杠杆多持仓周期压力测试 (Multi-Horizon Stress Test @ 2.0x Leverage)】")
print("  • 审计标准：标准 SLTPEngine | 2.0x 杠杆 | Taker 0.05% + 滑点 0.03% + 资金费 0.01%/8h")
print("=" * 125)

grid_results = []

for sym in ALL_SYMBOLS:
    df_sym = df_all[df_all['symbol'] == sym].sort_values('ts').reset_index(drop=True)
    if len(df_sym) < 50:
        continue

    days = (df_sym['ts'].iloc[-1] - df_sym['ts'].iloc[0]).days

    for h in HOLD_OPTIONS:
        df_sig = generate_signals_with_hold_bars(df_sym, hold_bars=h).set_index('ts')
        n_entries = ((df_sig['signal'] != 0) & (df_sig['signal'].shift(1) == 0)).sum()

        engine = SLTPEngine(
            fixed_sl=0.035,
            trailing_sl=0.02,
            take_profit=0.08,
            pos_size=1.0,
            fee_taker=0.0005,
            fee_maker=0.0002,
            slippage=0.0003,
            max_hold=6,
            leverage=2.0,
            bars_per_year=8760,
            bar_hours=1,
            funding_rate_per_8h=0.0001,
            stop_slippage_mult=3.0,
        )

        stats, trades, eq = engine.run(
            df=df_sig,
            signal=df_sig['signal'],
            sl_prices=df_sig['sl_price'],
        )

        grid_results.append({
            'symbol': sym,
            'days': days,
            'hold_bars': h,
            'entries': n_entries,
            'trades': stats.get('Trades', 0),
            'wr': stats.get('WR%', 0),
            'pf': stats.get('PF', 0),
            'total_ret': stats.get('TotalRet%', 0),
            'ann_ret': stats.get('AnnRet%', 0),
            'sharpe': stats.get('Sharpe', 0),
            'mdd': stats.get('MDD%', 0),
            'calmar': stats.get('Calmar', 0),
            'avg_hold': stats.get('AvgHold', 0),
            'avg_win': stats.get('AvgWin%', 0),
            'avg_loss': stats.get('AvgLoss%', 0),
            'discrepancy': stats.get('discrepancy', 0),
        })

# Format and display
res_df = pd.DataFrame(grid_results)
print(f"\n{'Symbol':<7} {'Hold':<6} {'Days':>5} {'Trades':>7} {'WR%':>7} {'PF':>6} {'TotalRet%':>11} {'AnnRet%':>10} {'Sharpe':>8} {'MDD%':>8} {'Calmar':>8} {'AvgWin/Loss':>14}")
print("-" * 115)

for _, r in res_df.sort_values(by=['symbol', 'hold_bars']).iterrows():
    flag = "🌟" if r['total_ret'] > 10 and r['sharpe'] > 1.0 else "✨" if r['total_ret'] > 0 else "  "
    win_loss = f"+{r['avg_win']:.1f}%/{r['avg_loss']:.1f}%"
    print(f"{flag}{r['symbol']:<5} {r['hold_bars']}h     {r['days']:>5} {r['trades']:>7} {r['wr']:>6.1f}% {r['pf']:>6.2f} {r['total_ret']:>+10.2f}% {r['ann_ret']:>+9.2f}% {r['sharpe']:>7.2f} {r['mdd']:>7.2f}% {r['calmar']:>7.2f} {win_loss:>14}")

print("=" * 125)
