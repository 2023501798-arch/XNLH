"""
XNLH Opening Price Action Strategy v2 - Fixed Signal Logic
============================================================
Key fixes vs v1:
  1. Signal goes flat (0) AFTER trailing_sl/fixed_sl exit within same day.
     Implementation: Use a "one-shot" flag per day. Once entered, if SLTPEngine
     exits via SL, the signal should NOT re-enter. We achieve this by only setting
     signal=direction on the FIRST bar after entry detection, and then switching
     to signal_exit control via EOD flat.
     
     ACTUALLY: The real fix is simpler. SLTPEngine re-enters because signal stays +1.
     We need signal to go 0 after the FIRST entry's expected exit.
     Since we can't know when SLTPEngine will exit, the cleanest approach is:
     Signal only fires on the entry bar itself, then use max_hold to hold the position.
     
  2. Trailing SL widened to 2.5% to avoid being shaken out by normal 1h noise.
  3. Fixed SL widened to 4% as outer safety net.
  4. Use dynamic SL from price action (wick-based) as primary SL.
  
  FINAL APPROACH: Signal is a PULSE (+1/-1 on entry bar only, 0 elsewhere).
  SLTPEngine holds the position until trailing_sl / fixed_sl / max_hold / take_profit exits.
  This prevents re-entry because signal goes back to 0 immediately.
"""
import sys, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from quant.backtest.engine import SLTPEngine

# ── Data ──
con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_all = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY symbol, ts ASC', con)
df_all['ts'] = pd.to_datetime(df_all['ts'])
con.close()

def generate_opening_signals_v2(df_input: pd.DataFrame) -> pd.DataFrame:
    """
    v2 Signal Logic: Pulse-based entry + engine-managed exit.
    
    Signal is +1/-1 ONLY on the bar where entry condition triggers.
    All other bars are 0.
    SLTPEngine will:
      - Enter on next bar's open (reads signal[i-1])
      - Hold until trailing_sl / fixed_sl / max_hold / TP exits naturally
      - NOT re-enter because subsequent signal is 0
    
    EOD exit is handled by max_hold (set to 6 bars = 6 hours).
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
                sig.loc[idx] = 1
                if bull_sweep:
                    sl_prices.loc[idx] = min(cur_bar['low'], prev_bar['low']) * 0.997
                else:
                    sl_prices.loc[idx] = cur_bar['open'] * 0.997
                entered_today = True

            elif bear_sweep or bear_break:
                sig.loc[idx] = -1
                if bear_sweep:
                    sl_prices.loc[idx] = max(cur_bar['high'], prev_bar['high']) * 1.003
                else:
                    sl_prices.loc[idx] = cur_bar['open'] * 1.003
                entered_today = True

    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df


# ══════════════════════════════════════════════════════════════════════
#  Single-asset 2x backtest
# ══════════════════════════════════════════════════════════════════════
ALL_SYMBOLS = ['SNDK', 'SPCX', 'MU', 'SOXL', 'NVDA', 'ETH', 'BTC']

print("=" * 120)
print("  XNLH v2 单标的 2x 杠杆回测 (Pulse Signal + Engine-Managed Exit)")
print("  修复: 脉冲信号防重复入场 | trailing_sl 放宽至 2.5% | max_hold=6h 日内自动清仓")
print("=" * 120)

results_summary = []

for sym in ALL_SYMBOLS:
    df_sym = df_all[df_all['symbol'] == sym].sort_values('ts').reset_index(drop=True)
    if len(df_sym) < 50:
        continue

    df_sig = generate_opening_signals_v2(df_sym).set_index('ts')
    n_entries = (df_sig['signal'] != 0).sum()

    engine = SLTPEngine(
        fixed_sl=0.04,           # 4% outer safety net
        trailing_sl=0.025,       # 2.5% trailing (wider, avoids noise shakeout)
        take_profit=0.10,        # 10% TP
        pos_size=1.0,
        fee_taker=0.0005,
        fee_maker=0.0002,
        slippage=0.0003,
        max_hold=6,              # 6 hours max → forces EOD exit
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

    start_date = df_sym['ts'].iloc[0].strftime('%Y-%m-%d')
    end_date = df_sym['ts'].iloc[-1].strftime('%Y-%m-%d')
    n_days = (df_sym['ts'].iloc[-1] - df_sym['ts'].iloc[0]).days

    print(f"\n{'─'*120}")
    print(f"  标的: 【{sym}】 | {start_date} ~ {end_date} ({n_days}天) | 入场信号 {n_entries} 次 | 2x 杠杆")
    print(f"{'─'*120}")
    print(f"  交易笔数          : {stats.get('Trades', 0)} 笔")
    print(f"  胜率 (Win Rate)   : {stats.get('WR%', 0):.1f}%")
    print(f"  盈亏比 (PF)       : {stats.get('PF', 0):.2f}")
    print(f"  累计净收益        : {stats.get('TotalRet%', 0):+.2f}%")
    print(f"  年化收益          : {stats.get('AnnRet%', 0):+.2f}%")
    print(f"  夏普比率 (Sharpe) : {stats.get('Sharpe', 0):.3f}")
    print(f"  最大回撤 (MDD)    : {stats.get('MDD%', 0):.2f}%")
    print(f"  Calmar Ratio      : {stats.get('Calmar', 0):.2f}")
    print(f"  平均持仓 (bars)   : {stats.get('AvgHold', 0):.1f}")
    print(f"  盈利/亏损 per trade: +{stats.get('AvgWin%', 0):.2f}% / {stats.get('AvgLoss%', 0):.2f}%")
    print(f"  出场分布          : {stats.get('ExitTypes', {})}")
    print(f"  双轨误差          : {stats.get('discrepancy', 0):.4f}%")

    results_summary.append({
        'symbol': sym, 'days': n_days, 'entries': n_entries,
        'trades': stats.get('Trades', 0),
        'wr': stats.get('WR%', 0), 'pf': stats.get('PF', 0),
        'total_ret': stats.get('TotalRet%', 0),
        'ann_ret': stats.get('AnnRet%', 0),
        'sharpe': stats.get('Sharpe', 0),
        'mdd': stats.get('MDD%', 0),
        'calmar': stats.get('Calmar', 0),
        'avg_hold': stats.get('AvgHold', 0),
        'avg_win': stats.get('AvgWin%', 0),
        'avg_loss': stats.get('AvgLoss%', 0),
    })

print("\n" + "=" * 120)
print("  【v2 全标的 2x 杠杆横向对比排行榜】")
print("=" * 120)
print(f"  {'Symbol':<8} {'Days':>5} {'Entries':>8} {'Trades':>7} {'WR%':>7} {'PF':>7} {'TotalRet%':>11} {'AnnRet%':>10} {'Sharpe':>8} {'MDD%':>8} {'Calmar':>8} {'AvgHold':>8}")
print("  " + "─" * 110)
for r in sorted(results_summary, key=lambda x: x['total_ret'], reverse=True):
    flag = "🌟" if r['total_ret'] > 5 and r['sharpe'] > 0.5 else "⚠️" if r['total_ret'] < 0 else "  "
    print(f"  {flag}{r['symbol']:<6} {r['days']:>5} {r['entries']:>8} {r['trades']:>7} {r['wr']:>6.1f}% {r['pf']:>6.2f} {r['total_ret']:>+10.2f}% {r['ann_ret']:>+9.2f}% {r['sharpe']:>7.3f} {r['mdd']:>7.2f}% {r['calmar']:>7.2f} {r['avg_hold']:>7.1f}h")
print("=" * 120)
