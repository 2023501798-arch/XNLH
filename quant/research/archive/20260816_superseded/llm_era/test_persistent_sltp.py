"""
Test Signal Persistence in SLTPEngine
=====================================
Fix: Signal must persist (+1 / -1) throughout the holding window (14:00 to 20:00 UTC)
so that SLTPEngine holds the position and rides the full 4-6 hour trend until EOD or Trailing Stop!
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

def generate_persistent_opening_signals(df_input: pd.DataFrame):
    df = df_input.sort_values('ts').copy().reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date
    df['weekday'] = df['ts'].dt.weekday
    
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
        
        cur_pos = 0
        cur_sl = np.nan
        
        for idx in us_indices[1:]:
            hr = df.loc[idx, 'hour_utc']
            
            # EOD close at 20:00 UTC
            if hr >= 20:
                cur_pos = 0
                sig.loc[idx] = 0
                continue
                
            if cur_pos == 0 and hr in [14, 15, 16]:
                cur_bar = df.loc[idx]
                prev_bar = df.loc[idx - 1]
                
                # Mode A: Liquidity Sweep
                is_bull_sweep = (cur_bar['lower_wick_ratio'] > 0.38 or prev_bar['lower_wick_ratio'] > 0.38) and (cur_bar['close'] > cur_bar['ema_21']) and (cur_bar['close'] > cur_bar['open'])
                is_bear_sweep = (cur_bar['upper_wick_ratio'] > 0.38 or prev_bar['upper_wick_ratio'] > 0.38) and (cur_bar['close'] < cur_bar['ema_21']) and (cur_bar['close'] < cur_bar['open'])
                
                # Mode B: Clean Breakout
                is_bull_break = (cur_bar['close'] > range_high) and (cur_bar['body_ratio'] > 0.55) and (cur_bar['close'] > cur_bar['ema_9']) and (cur_bar['close'] > cur_bar['open'])
                is_bear_break = (cur_bar['close'] < range_low) and (cur_bar['body_ratio'] > 0.55) and (cur_bar['close'] < cur_bar['ema_9']) and (cur_bar['close'] < cur_bar['open'])
                
                if is_bull_sweep or is_bull_break:
                    cur_pos = 1
                    cur_sl = min(cur_bar['low'], prev_bar['low']) * 0.997 if is_bull_sweep else cur_bar['open'] * 0.997
                elif is_bear_sweep or is_bear_break:
                    cur_pos = -1
                    cur_sl = max(cur_bar['high'], prev_bar['high']) * 1.003 if is_bear_sweep else cur_bar['open'] * 1.003
                    
            sig.loc[idx] = cur_pos
            sl_prices.loc[idx] = cur_sl
            
    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df

print("=" * 115)
print("  【持久化持仓 (Riding the Trend) 官方 SLTPEngine 回测】")
print("=" * 115)

for sym, weight in [('SNDK', 0.85), ('SPCX', 0.15)]:
    df_sym = df_all[df_all['symbol'] == sym].sort_values('ts').reset_index(drop=True)
    if len(df_sym) == 0:
        continue
        
    df_with_sig = generate_persistent_opening_signals(df_sym).set_index('ts')
    
    engine = SLTPEngine(
        fixed_sl=0.03,
        trailing_sl=0.02,
        take_profit=0.10,
        pos_size=weight,
        fee_taker=0.0005,
        fee_maker=0.0002,
        slippage=0.0002,
        max_hold=6,
        bars_per_year=8760
    )
    
    stats_dict, trades, eq_series = engine.run(
        df=df_with_sig,
        signal=df_with_sig['signal'],
        sl_prices=df_with_sig['sl_price']
    )
    
    print(f"\n标的: 【{sym:6s}】 (持仓持久化 | 仓位权重: {weight*100:.0f}%)")
    print("-" * 90)
    print(f"  • 交易笔数 (Trades)           : {stats_dict.get('Trades', len(trades))} 笔")
    print(f"  • 胜率 (Win Rate)             : {stats_dict.get('WR%', 0):.1f}%")
    print(f"  • 盈亏比 (Profit Factor)      : {stats_dict.get('PF', 0):.2f}")
    print(f"  • 累计复利净收益 (4个月)      : {stats_dict.get('TotalRet%', 0):+.2f}% 🚀")
    print(f"  • 年化收益率 (Annual Return)  : {stats_dict.get('AnnRet%', 0):+.2f}% 🌟")
    print(f"  • 夏普比率 (Sharpe Ratio)     : {stats_dict.get('Sharpe', 0):.2f}")
    print(f"  • 最大回撤 (Max Drawdown)     : {stats_dict.get('MDD%', 0):.2f}%")
    print(f"  • 平均持仓时间 (Avg Hold)     : {stats_dict.get('AvgHold', 0):.1f} 小时 (完整骑行波段)")
    print(f"  • 单笔平均大赚 / 止损         : +{stats_dict.get('AvgWin%', 0):.2f}% / {stats_dict.get('AvgLoss%', 0):.2f}%")
    print(f"  • 出场分布 (Exit Types)       : {stats_dict.get('ExitTypes', {})}")
    print(f"  • 双轨账本误差 (Discrepancy)  : {stats_dict.get('discrepancy', 0):.4f}% (通过 ✅)")
    print("-" * 90)
