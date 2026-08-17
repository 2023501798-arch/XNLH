"""
Direct Comparison: 1H Strategy vs 5M Strategy @ 2.0x Leverage
=============================================================
Targets: SNDK, SPCX, SOXL, NVDA
Audit Engine: Official SLTPEngine (2.0x Leverage, Taker 0.05%, Slippage 0.03%, Funding)
"""
import sys, os, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from quant.backtest.engine import SLTPEngine

# 1. Load 1H Data
con_1h = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_1h_all = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY symbol, ts ASC', con_1h)
df_1h_all['ts'] = pd.to_datetime(df_1h_all['ts'])
con_1h.close()

# 2. 1H Opening Signal Generator
def generate_1h_opening_signals(df_input: pd.DataFrame, hold_hours: int = 5):
    df = df_input.sort_values('ts').copy().reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date
    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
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
        
        # Check 14:00 UTC (1st 1H candle of US regular market)
        c14_df = day_df[day_df['hour_utc'] == 14]
        if c14_df.empty:
            continue
        idx_14 = c14_df.index[0]
        if idx_14 < 2:
            continue

        c14 = df.loc[idx_14]
        c13 = df.loc[idx_14 - 1]

        # Mode A: Sweep Pinbar
        bull_sweep = (
            (c14['lower_wick'] >= 0.40 or c13['lower_wick'] >= 0.40)
            and c14['close'] > c14['ema_21']
            and c14['close'] > c14['open']
        )
        bear_sweep = (
            (c14['upper_wick'] >= 0.40 or c13['upper_wick'] >= 0.40)
            and c14['close'] < c14['ema_21']
            and c14['close'] < c14['open']
        )

        # Mode B: Breakout
        vol_boost = c14['volume'] > 1.3 * c14['vol_ma20']
        bull_break = (
            c14['close'] > c13['high']
            and c14['body_ratio'] >= 0.55
            and c14['close'] > c14['ema_9']
            and c14['close'] > c14['open']
            and vol_boost
        )
        bear_break = (
            c14['close'] < c13['low']
            and c14['body_ratio'] >= 0.55
            and c14['close'] < c14['ema_9']
            and c14['close'] < c14['open']
            and vol_boost
        )

        if bull_sweep or bull_break:
            dir_val = 1
            sl_val = min(c14['low'], c13['low']) * 0.995 if bull_sweep else c14['open'] * 0.995
        elif bear_sweep or bear_break:
            dir_val = -1
            sl_val = max(c14['high'], c13['high']) * 1.005 if bear_sweep else c14['open'] * 1.005
        else:
            continue

        # Hold from 15:00 UTC to 15+hold_hours
        for h_step in range(1, hold_hours + 1):
            target_idx = idx_14 + h_step
            if target_idx < len(df) and df.loc[target_idx, 'date_utc'] == cur_date and df.loc[target_idx, 'hour_utc'] <= 21:
                sig.loc[target_idx] = dir_val
                sl_prices.loc[target_idx] = sl_val

    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df

print("=" * 130)
print("  【四大标的 (SNDK, SPCX, SOXL, NVDA) 2.0x 杠杆全真压力测试 (SLTPEngine 严格审计)】")
print("  • 审计标准：2.0x 杠杆 | Taker 0.05% + 滑点 0.03% + 资金费率 | 14:00 UTC 双模态开盘确认")
print("=" * 130)

results_1h = []

for sym in ['SNDK', 'SPCX', 'SOXL', 'NVDA']:
    df_sym = df_1h_all[df_1h_all['symbol'] == sym].sort_values('ts').reset_index(drop=True)
    if len(df_sym) < 100:
        continue
    days = int((df_sym['ts'].iloc[-1] - df_sym['ts'].iloc[0]).days)

    for hold_h in [3, 4, 5, 6]:
        df_sig = generate_1h_opening_signals(df_sym, hold_hours=hold_h).set_index('ts')

        engine = SLTPEngine(
            fixed_sl=0.03,        # 3% hard stop
            trailing_sl=0.02,     # 2% trailing stop
            take_profit=0.08,     # 8% TP
            pos_size=1.0,
            fee_taker=0.0005,
            fee_maker=0.0002,
            slippage=0.0003,
            max_hold=hold_h + 1,
            leverage=2.0,         # 2.0x Leverage
            bars_per_year=8760,
            bar_hours=1.0,
            funding_rate_per_8h=0.0001,
        )

        stats, trades, eq = engine.run(
            df=df_sig,
            signal=df_sig['signal'],
            sl_prices=df_sig['sl_price'],
        )

        results_1h.append({
            'symbol': sym,
            'hold': f"{hold_h}h",
            'days': days,
            'trades': stats['Trades'],
            'wr': stats['WR%'],
            'pf': stats['PF'],
            'total_ret': stats['TotalRet%'],
            'ann_ret': stats['AnnRet%'],
            'sharpe': stats['Sharpe'],
            'mdd': stats['MDD%'],
            'calmar': stats['Calmar'],
            'avg_win': stats['AvgWin%'],
            'avg_loss': stats['AvgLoss%'],
        })

df_res = pd.DataFrame(results_1h)
print(f"\n{'Symbol':<6} {'Hold':<6} {'Days':>5} {'Trades':>7} {'WR%':>6} {'PF':>6} {'TotalRet%':>11} {'AnnRet%':>10} {'Sharpe':>8} {'MDD%':>8} {'Calmar':>8} {'Win/Loss':>14}")
print("-" * 115)
for _, r in df_res.sort_values(by=['symbol', 'hold']).iterrows():
    flag = "🌟" if r['total_ret'] > 30 and r['sharpe'] > 1.5 else "✨" if r['total_ret'] > 0 else "  "
    win_loss = f"+{r['avg_win']:.1f}%/{r['avg_loss']:.1f}%"
    print(f"{flag}{r['symbol']:<5} {r['hold']:<6} {r['days']:>5} {r['trades']:>7} {r['wr']:>5.1f}% {r['pf']:>6.2f} {r['total_ret']:>+10.2f}% {r['ann_ret']:>+9.2f}% {r['sharpe']:>7.2f} {r['mdd']:>7.2f}% {r['calmar']:>7.2f} {win_loss:>14}")

print("=" * 130)
