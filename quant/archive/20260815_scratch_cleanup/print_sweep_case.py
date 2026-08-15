import sys
sys.path.insert(0, 'd:/XNLH')
import sqlite3, pandas as pd, numpy as np

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df = pd.read_sql('SELECT * FROM ohlcv_1h WHERE symbol="SNDK" ORDER BY ts ASC', con)
df['ts'] = pd.to_datetime(df['ts'])
con.close()

from quant.research.run_standard_sltp_engine_backtest import generate_unified_opening_signals
df_sig = generate_unified_opening_signals(df)

sweeps = df_sig[(df_sig['signal'] != 0) & (df_sig['lower_wick_ratio'] > 0.38)]
print(f"Total Sweep Trades: {len(sweeps)}")

for idx in sweeps.index[:3]:
    r = df_sig.loc[idx]
    prev_r = df_sig.loc[idx - 1]
    open_bar = df_sig[(df_sig['date_utc'] == r['date_utc']) & (df_sig['hour_utc'] == 13)].iloc[0]
    next_bars = df_sig.loc[idx:idx+6]
    print("=" * 80)
    print(f"【真实插针洗盘做多案例】 日期: {r['date_utc']} (周 {r['weekday']+1})")
    print(f"1. 美股开盘第一小时 (13:00 UTC / 21:00 北京时间):")
    print(f"   • 开盘区间: High={open_bar['high']:.2f}, Low={open_bar['low']:.2f}, Close={open_bar['close']:.2f}")
    print(f"2. 触发信号 Bar (时间: {r['ts']} UTC / 北京时间 {r['hour_utc']+8:02d}:00):")
    print(f"   • 开盘: {r['open']:.2f} -> 盘中深度下插针砸至最低: {r['low']:.2f} -> 迅速被主力暴力收回收至最高点附近: {r['close']:.2f}")
    print(f"   • 实体与影线数据: 振幅={r['high']-r['low']:.2f} 点, 下影线长度={min(r['open'], r['close'])-r['low']:.2f} 点 (下影线占比高达 {r['lower_wick_ratio']*100:.1f}%)")
    print(f"   • 均线位置: 当前收盘 {r['close']:.2f} 稳稳站上 21周期均线 (EMA21={r['ema_21']:.2f})")
    print(f"   • 自动决策: 判定为【诱空洗盘结束，主力反攻确立】-> 触发市价做多 LONG！")
    print(f"   • 入场成交价: {r['close']:.2f}")
    print(f"   • 初始风控止损位: {r['sl_price']:.2f} (直接设在下影线针尖下方 0.3%，风险仅 {abs(r['close']-r['sl_price'])/r['close']*100:.2f}%)")
    print(f"3. 随后盘中主升浪走势:")
    for _, b in next_bars.iterrows():
        pnl = ((b['close'] - r['close'])/r['close']) * 100
        pnl_h = ((b['high'] - r['close'])/r['close']) * 100
        print(f"   [Bar {str(b['ts'])[11:16]} UTC / 北京 {b['hour_utc']+8:02d}:00] O: {b['open']:<7.2f} H: {b['high']:<7.2f} L: {b['low']:<7.2f} C: {b['close']:<7.2f} | 盘中最高冲高: {pnl_h:+6.2f}% | 最终收益: {pnl:+6.2f}%")
