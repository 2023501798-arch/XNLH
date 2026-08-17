"""
Official Single-Symbol 2.0x Leverage Stress Test using SLTPEngine
================================================================
Evaluates 2.0x Leverage on SNDK, SPCX, SOXL, NVDA independently.
Tests different holding horizons (1h, 2h, 3h, 4h, EOD Close).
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

def generate_opening_signals(df_input: pd.DataFrame, hold_bars: int = 1):
    """
    Dual-mode Opening Signal:
    Mode A: Liquidity Sweep (Pinbar lower/upper wick > 38%, EMA21 reclaim)
    Mode B: Clean Breakout (Range break, body > 55%, EMA9 alignment)
    Hold for `hold_bars` (1 to 6 hours), hard exit at 20:00 UTC.
    """
    df = df_input.sort_values('ts').copy().reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date
    
    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    df['range_len'] = df['high'] - df['low'] + 1e-6
    df['body_len'] = abs(df['close'] - df['open'])
    df['body_ratio'] = df['body_len'] / df['range_len']
    df['lower_wick_ratio'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['range_len']
    df['upper_wick_ratio'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['range_len']
    
    sig = pd.Series(0, index=df.index)
    sl_prices = pd.Series(np.nan, index=df.index)
    
    unique_dates = sorted(df['date_utc'].unique())
    US_SESSION_HOURS = set(range(13, 21))
    
    for cur_date in unique_dates:
        if cur_date.weekday() >= 5:
            continue
        day_indices = df[df['date_utc'] == cur_date].index
        us_indices = [i for i in day_indices if df.loc[i, 'hour_utc'] in US_SESSION_HOURS]
        if len(us_indices) < 2:
            continue
            
        open_idx = us_indices[0]
        range_high = df.loc[open_idx, 'high']
        range_low = df.loc[open_idx, 'low']
        
        has_entered_today = False
        
        for idx in us_indices[1:]:
            hr = df.loc[idx, 'hour_utc']
            
            # EOD Hard Exit: close all at 20:00 UTC
            if hr >= 20:
                sig.loc[idx] = 0
                continue
                
            if not has_entered_today and hr in [14, 15, 16]:
                cur_bar = df.loc[idx]
                prev_bar = df.loc[idx - 1]
                
                # Mode A: Liquidity Sweep
                is_bull_sweep = (cur_bar['lower_wick_ratio'] > 0.38 or prev_bar['lower_wick_ratio'] > 0.38) and (cur_bar['close'] > cur_bar['ema_21']) and (cur_bar['close'] > cur_bar['open'])
                is_bear_sweep = (cur_bar['upper_wick_ratio'] > 0.38 or prev_bar['upper_wick_ratio'] > 0.38) and (cur_bar['close'] < cur_bar['ema_21']) and (cur_bar['close'] < cur_bar['open'])
                
                # Mode B: Clean Breakout
                is_bull_break = (cur_bar['close'] > range_high) and (cur_bar['body_ratio'] > 0.55) and (cur_bar['close'] > cur_bar['ema_9']) and (cur_bar['close'] > cur_bar['open'])
                is_bear_break = (cur_bar['close'] < range_low) and (cur_bar['body_ratio'] > 0.55) and (cur_bar['close'] < cur_bar['ema_9']) and (cur_bar['close'] < cur_bar['open'])
                
                if is_bull_sweep or is_bull_break:
                    dir_val = 1
                    sl_val = min(cur_bar['low'], prev_bar['low']) * 0.997 if is_bull_sweep else cur_bar['open'] * 0.997
                    has_entered_today = True
                elif is_bear_sweep or is_bear_break:
                    dir_val = -1
                    sl_val = max(cur_bar['high'], prev_bar['high']) * 1.003 if is_bear_sweep else cur_bar['open'] * 1.003
                    has_entered_today = True
                else:
                    continue

                # Set signal for hold_bars
                for h in range(hold_bars):
                    target_idx = idx + h
                    if target_idx < len(df) and df.loc[target_idx, 'date_utc'] == cur_date and df.loc[target_idx, 'hour_utc'] < 20:
                        sig.loc[target_idx] = dir_val
                        sl_prices.loc[target_idx] = sl_val
                    
    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df

print("=" * 135)
print("  【单标的 2.0x 杠杆全真压力测试 (Single-Symbol 2.0x Leverage Audit)】")
print("  • 审计引擎：官方 SLTPEngine 双轨账本 | 2.0x 杠杆 | Taker 0.05% + 滑点 0.03% + 资金费率严格审计")
print("=" * 135)

results = []
trades_by_key = {}

symbols = ['SNDK', 'SPCX', 'SOXL', 'NVDA']
holding_options = [
    (1, "1小时 (1 bar)"),
    (2, "2小时 (2 bars)"),
    (3, "3小时 (3 bars)"),
    (4, "4小时 (4 bars)"),
    (6, "日内全时段 (Hold to Close)")
]

for sym in symbols:
    df_sym = df_all[df_all['symbol'] == sym].sort_values('ts').reset_index(drop=True)
    if len(df_sym) < 50:
        continue
    days = int((df_sym['ts'].iloc[-1] - df_sym['ts'].iloc[0]).days)

    for hold_b, hold_lbl in holding_options:
        df_sig = generate_opening_signals(df_sym, hold_bars=hold_b).set_index('ts')

        engine = SLTPEngine(
            fixed_sl=0.03,            # 3% maximum SL
            trailing_sl=0.015,        # 1.5% trailing SL
            take_profit=0.08,         # 8% Take profit
            pos_size=1.0,             # 100% position
            leverage=2.0,             # 2.0x Leverage
            fee_taker=0.0005,         # 0.05% Taker fee
            fee_maker=0.0002,         # 0.02% Maker fee
            slippage=0.0003,          # 0.03% Slippage
            max_hold=hold_b + 1,      # Max hold bars
            bars_per_year=8760,
            bar_hours=1.0,
            funding_rate_per_8h=0.0001
        )

        stats_dict, trades, eq_series = engine.run(
            df=df_sig,
            signal=df_sig['signal'],
            sl_prices=df_sig['sl_price']
        )

        k = f"{sym}_{hold_b}h"
        trades_by_key[k] = trades

        results.append({
            'symbol': sym,
            'hold': hold_lbl,
            'hold_b': hold_b,
            'days': days,
            'trades': stats_dict.get('Trades', len(trades)),
            'wr': stats_dict.get('WR%', 0),
            'pf': stats_dict.get('PF', 0),
            'total_ret': stats_dict.get('TotalRet%', 0),
            'ann_ret': stats_dict.get('AnnRet%', 0),
            'sharpe': stats_dict.get('Sharpe', 0),
            'mdd': stats_dict.get('MDD%', 0),
            'calmar': stats_dict.get('Calmar', 0),
            'avg_win': stats_dict.get('AvgWin%', 0),
            'avg_loss': stats_dict.get('AvgLoss%', 0),
            'discrepancy': stats_dict.get('discrepancy', 0)
        })

df_res = pd.DataFrame(results)

print(f"\n{'标的':<6} {'持仓周期':<20} {'回测天数':>6} {'交易数':>6} {'胜率':>6} {'盈亏比':>6} {'累计收益%':>10} {'年化收益%':>10} {'夏普比率':>8} {'最大回撤%':>9} {'Calmar':>7} {'单笔盈亏比':>14}")
print("-" * 125)

for _, r in df_res.sort_values(by=['symbol', 'hold_b']).iterrows():
    flag = "🌟" if r['total_ret'] > 30 and r['calmar'] > 2.0 else "✨" if r['total_ret'] > 0 else "  "
    win_loss = f"+{r['avg_win']:.2f}%/{r['avg_loss']:.2f}%"
    print(f"{flag}{r['symbol']:<5} {r['hold']:<20} {r['days']:>6}天 {r['trades']:>6}笔 {r['wr']:>5.1f}% {r['pf']:>6.2f} {r['total_ret']:>+9.2f}% {r['ann_ret']:>+9.2f}% {r['sharpe']:>8.2f} {r['mdd']:>8.2f}% {r['calmar']:>7.2f} {win_loss:>14}")

print("=" * 125)

# Detailed Trade Log for SNDK (1h)
print("\n" + "=" * 115)
print("  【SNDK 2.0x 杠杆真实逐笔交易案例拆解 (Sample 1H Trades)】")
print("=" * 115)
sndk_trades = trades_by_key.get('SNDK_1h', [])
for i, t in enumerate(sndk_trades[:5]):
    pos_val = t.get('pos', t.get('direction', 1))
    pos_str = "做多 (LONG)" if pos_val == 1 else "做空 (SHORT)"
    ret_pct = ((t['exit_price'] / t['entry_price'] - 1.0) * pos_val * 2.0) * 100
    print(f"  [案例 {i+1}] Bar {t['entry_idx']} -> Bar {t['exit_idx']} (持仓 {t['bars_held']} 根 1H Bar)")
    print(f"    方向: {pos_str} | 出场方式: {t['exit_type']}")
    print(f"    入场价: {t['entry_price']:.4f} | 出场价: {t['exit_price']:.4f} | 杠杆净收益: {ret_pct:+.2f}%")
    print(f"    最大浮亏 (MAE): {t.get('mae', 0)*100:.2f}% | 最大浮盈 (MFE): {t.get('mfe', 0)*100:.2f}%")
    print("-" * 80)
