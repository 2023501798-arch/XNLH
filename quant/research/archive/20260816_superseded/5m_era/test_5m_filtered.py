"""
5M Opening Strategy with Single-Trade Lockout & 1H Macro Filter
==============================================================
Comparing:
1. Unfiltered 5M (Repeated Re-entry churn)
2. Daily-Locked 5M (Max 1 trade per day, no re-entry after SL)
3. 1H Trend-Gated 5M (Only take 5M signals aligning with 1H Trend)
"""
import sys, os, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from quant.backtest.engine import SLTPEngine

con = sqlite3.connect('d:/XNLH/data/semiconductor_5m_data.db')
df_all = pd.read_sql('SELECT * FROM ohlcv_5m ORDER BY symbol, ts ASC', con)
df_all['ts'] = pd.to_datetime(df_all['ts'])
con.close()

def generate_strict_5m_signals(df_input: pd.DataFrame, max_hold_bars: int = 12, use_1h_filter: bool = True):
    """
    True single entry per day:
    Emit signal ONLY on the exact trigger bar (1-bar impulse signal),
    and rely on SLTPEngine max_hold to hold the position without re-triggering!
    """
    df = df_input.sort_values('ts').copy().reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['minute_utc'] = df['ts'].dt.minute
    df['date_utc'] = df['ts'].dt.date

    # 5M Indicators
    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    # 1H equivalent EMA on 5M data (12 bars per hour, 21 * 12 = 252 bars)
    df['ema_1h_21'] = df['close'].ewm(span=252).mean()
    df['vol_ma20'] = df['volume'].rolling(20, min_periods=5).mean()

    df['range_len'] = df['high'] - df['low'] + 1e-9
    df['body_len'] = abs(df['close'] - df['open'])
    df['body_ratio'] = df['body_len'] / df['range_len']
    df['lower_wick'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['range_len']
    df['upper_wick'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['range_len']

    sig = pd.Series(0, index=df.index)
    sl_prices = pd.Series(np.nan, index=df.index)

    for cur_date in sorted(df['date_utc'].unique()):
        if cur_date.weekday() >= 5:
            continue

        day_mask = df['date_utc'] == cur_date
        day_df = df[day_mask]

        # 13:30 to 14:00 UTC (Opening 30m range)
        or_mask = (day_df['hour_utc'] == 13) & (day_df['minute_utc'] >= 30)
        or_df = day_df[or_mask]
        if len(or_df) < 3:
            or_mask = (day_df['hour_utc'] == 13)
            or_df = day_df[or_mask]
        if len(or_df) == 0:
            continue

        or_high = or_df['high'].max()
        or_low = or_df['low'].min()

        # Entry window: 14:00 to 15:30 UTC
        entry_mask = (day_df['hour_utc'] >= 14) & ((day_df['hour_utc'] < 15) | ((day_df['hour_utc'] == 15) & (day_df['minute_utc'] <= 30)))
        entry_df = day_df[entry_mask]

        for idx in entry_df.index:
            if idx < 2:
                continue

            cur = df.loc[idx]
            prev = df.loc[idx - 1]

            # 1H Trend filter
            trend_ok_long = (cur['close'] > cur['ema_1h_21']) if use_1h_filter else True
            trend_ok_short = (cur['close'] < cur['ema_1h_21']) if use_1h_filter else True

            # 1. Sweep Pinbar
            bull_sweep = (
                (cur['lower_wick'] >= 0.38 or prev['lower_wick'] >= 0.38)
                and cur['close'] > cur['ema_21']
                and cur['close'] > cur['open']
                and cur['low'] <= or_low * 1.002
                and trend_ok_long
            )
            bear_sweep = (
                (cur['upper_wick'] >= 0.38 or prev['upper_wick'] >= 0.38)
                and cur['close'] < cur['ema_21']
                and cur['close'] < cur['open']
                and cur['high'] >= or_high * 0.998
                and trend_ok_short
            )

            # 2. Volume Breakout
            vol_boost = cur['volume'] > 1.2 * cur['vol_ma20']
            bull_break = (
                cur['close'] > or_high
                and cur['body_ratio'] >= 0.50
                and cur['close'] > cur['ema_9']
                and cur['close'] > cur['open']
                and vol_boost
                and trend_ok_long
            )
            bear_break = (
                cur['close'] < or_low
                and cur['body_ratio'] >= 0.50
                and cur['close'] < cur['ema_9']
                and cur['close'] < cur['open']
                and vol_boost
                and trend_ok_short
            )

            if bull_sweep or bull_break:
                sig.loc[idx] = 1
                sl_prices.loc[idx] = min(cur['low'], prev['low']) * 0.995
                break  # Exactly ONE signal per day!
            elif bear_sweep or bear_break:
                sig.loc[idx] = -1
                sl_prices.loc[idx] = max(cur['high'], prev['high']) * 1.005
                break  # Exactly ONE signal per day!

    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df

print("=" * 125)
print("  【单日单笔锁定 (Single-Entry Lockout) + 1H 趋势宏观共振 5M 压力测试】")
print("  • 参数：2.0x 杠杆 | SL 2.5% | TP 6.0% | Trailing SL 1.5% | 单日严格最多 1 笔")
print("=" * 125)

results = []
for sym in ['SNDK', 'SOXL', 'NVDA', 'SPCX']:
    df_sym = df_all[df_all['symbol'] == sym].sort_values('ts').reset_index(drop=True)
    if len(df_sym) < 100:
        continue
    days = (df_sym['ts'].iloc[-1] - df_sym['ts'].iloc[0]).days

    for bars, lbl in [(6, "30m"), (12, "1h"), (24, "2h"), (36, "3h")]:
        for use_filter in [True, False]:
            df_sig = generate_strict_5m_signals(df_sym, max_hold_bars=bars, use_1h_filter=use_filter).set_index('ts')
            
            engine = SLTPEngine(
                fixed_sl=0.025,       # 2.5% fixed SL
                trailing_sl=0.015,   # 1.5% trailing stop
                take_profit=0.06,    # 6% TP
                pos_size=1.0,
                fee_taker=0.0005,
                fee_maker=0.0002,
                slippage=0.0003,
                max_hold=bars,       # Exact hold bars without repeated re-entry
                leverage=2.0,
                bars_per_year=8760 * 12,
                bar_hours=5/60,
                funding_rate_per_8h=0.0001,
            )

            stats, trades, eq = engine.run(
                df=df_sig,
                signal=df_sig['signal'],
                sl_prices=df_sig['sl_price'],
            )

            results.append({
                'symbol': sym,
                'hold': lbl,
                'filter': '1H Gated' if use_filter else 'No Gate',
                'trades': stats.get('Trades', 0),
                'wr': stats.get('WR%', 0),
                'pf': stats.get('PF', 0),
                'total_ret': stats.get('TotalRet%', 0),
                'ann_ret': stats.get('AnnRet%', 0),
                'sharpe': stats.get('Sharpe', 0),
                'mdd': stats.get('MDD%', 0),
                'calmar': stats.get('Calmar', 0),
                'avg_win': stats.get('AvgWin%', 0),
                'avg_loss': stats.get('AvgLoss%', 0),
            })

df_res = pd.DataFrame(results)
print(f"\n{'Symbol':<6} {'Hold':<5} {'Filter':<10} {'Trades':>7} {'WR%':>6} {'PF':>6} {'TotalRet%':>11} {'AnnRet%':>10} {'Sharpe':>8} {'MDD%':>8} {'Calmar':>8} {'AvgWin/Loss':>14}")
print("-" * 115)
for _, r in df_res.sort_values(by=['symbol', 'hold', 'filter']).iterrows():
    flag = "🌟" if r['total_ret'] > 0 and r['sharpe'] > 1.0 else "✨" if r['total_ret'] > 0 else "  "
    win_loss = f"+{r['avg_win']:.1f}%/{r['avg_loss']:.1f}%"
    print(f"{flag}{r['symbol']:<5} {r['hold']:<5} {r['filter']:<10} {r['trades']:>7} {r['wr']:>5.1f}% {r['pf']:>6.2f} {r['total_ret']:>+10.2f}% {r['ann_ret']:>+9.2f}% {r['sharpe']:>7.2f} {r['mdd']:>7.2f}% {r['calmar']:>7.2f} {win_loss:>14}")

