import sys
sys.path.insert(0, 'd:/XNLH')
import sqlite3, pandas as pd, numpy as np

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df = pd.read_sql('SELECT * FROM ohlcv_1h WHERE symbol="SNDK" ORDER BY ts ASC', con)
df['ts'] = pd.to_datetime(df['ts'])
con.close()

from quant.research.run_standard_sltp_engine_backtest import generate_unified_opening_signals
df_sig = generate_unified_opening_signals(df)

trade_indices = df_sig[df_sig['signal'] != 0].index
for idx in trade_indices[7:9]:
    r = df_sig.loc[idx]
    prev_r = df_sig.loc[idx - 1]
    open_bar = df_sig[(df_sig['date_utc'] == r['date_utc']) & (df_sig['hour_utc'] == 13)].iloc[0]
    next_bars = df_sig.loc[idx:idx+6]
    
    print("=" * 80)
    print(f"日期: {r['date_utc']} (周 {r['weekday']+1}) | 美股开盘时段实盘案例")
    print(f"1. 开盘基准 Bar (13:00 UTC / 21:00 北京时间): Open={open_bar['open']:.2f}, High={open_bar['high']:.2f}, Low={open_bar['low']:.2f}, Close={open_bar['close']:.2f}")
    print(f"2. 触发信号 Bar (时间: {r['ts']} UTC / 北京 {r['hour_utc']+8:02d}:00):")
    print(f"   • 开盘价={r['open']:.2f}, 最高={r['high']:.2f}, 最低={r['low']:.2f}, 收盘={r['close']:.2f}")
    print(f"   • 下影线比例: {r['lower_wick_ratio']*100:.1f}%, 上影线比例: {r['upper_wick_ratio']*100:.1f}%, EMA21: {r['ema_21']:.2f}")
    print(f"   • 触发类型: {'做多 LONG' if r['signal']==1 else '做空 SHORT'}")
    print(f"   • 入场成交价: {r['close']:.2f}")
    print(f"   • 初始止损位: {r['sl_price']:.2f} (风险: {abs(r['close'] - r['sl_price'])/r['close']*100:.2f}%)")
    print("3. 随后盘中逐小时演变与出场:")
    for _, b in next_bars.iterrows():
        pnl = ((b['close'] - r['close'])/r['close']) * 100 if r['signal']==1 else ((r['close']-b['close'])/r['close']) * 100
        pnl_h = ((b['high'] - r['close'])/r['close']) * 100 if r['signal']==1 else ((r['close']-b['low'])/r['close']) * 100
        print(f"   [Bar {str(b['ts'])[11:16]} UTC / 北京 {b['hour_utc']+8:02d}:00] O: {b['open']:6.2f} H: {b['high']:6.2f} L: {b['low']:6.2f} C: {b['close']:6.2f} | 最高浮盈: {pnl_h:+6.2f}% | 收盘浮盈: {pnl:+6.2f}%")
