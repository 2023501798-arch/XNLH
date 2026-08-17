import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH')
sys.path.insert(0, 'd:/XNLH/quant')
import sqlite3
import pandas as pd
from trading.signal_builder import build_dual_mode_opening_signal
from backtest.presets import DUAL_MODE_V20, DUAL_MODE_V20_SIGNAL
from backtest.engine import SLTPEngine

conn = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')

for symbol in ['SNDK', 'SPCX']:
    raw_df = pd.read_sql(f"SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{symbol}' ORDER BY ts ASC", conn)
    if raw_df.empty:
        continue
    
    sig_df = build_dual_mode_opening_signal(
        sym=symbol,
        ohlcv_raw=raw_df,
        **DUAL_MODE_V20_SIGNAL
    )
    sig_df['ts'] = pd.to_datetime(sig_df['ts'], utc=True)
    sig_df.set_index('ts', inplace=True)
    
    sig_df_june = sig_df[sig_df.index >= '2026-06-01 00:00:00']
    
    engine = SLTPEngine(**DUAL_MODE_V20)
    stats, trades, eq = engine.run(
        df=sig_df_june[['open', 'high', 'low', 'close', 'volume']],
        signal=sig_df_june['signal'],
        sl_prices=sig_df_june['sl_price']
    )
    
    tdf = SLTPEngine.trades_to_df(trades)
    
    print(f"\n==========================================================================================")
    print(f"       【{symbol}】 6月~8月 完整交易账单明细清单 (共 {len(tdf)} 笔, 币安 USDT 永续合约)       ")
    print(f"==========================================================================================")
    print(f"{'序号':<4} | {'方向':<5} | {'入场时间 (UTC)':<17} | {'入场价':<9} | {'出场时间 (UTC)':<17} | {'出场价':<9} | {'出场类型':<14} | {'持仓':<5} | {'2x净盈亏':<9} | {'状态'}")
    print("-" * 115)
    
    for idx, r in tdf.iterrows():
        d_str = "LONG" if r['direction'] == 'LONG' else "SHORT"
        ret_2x = r['capital_return']
        flag = "🟢 WIN " if ret_2x > 0 else "🔴 LOSS"
        entry_t = str(sig_df_june.index[r['entry_idx']])[:16]
        exit_t = str(sig_df_june.index[r['exit_idx']])[:16]
        bars_held = f"{r['bars_held']}h"
        print(f"#{idx+1:02d}  | {d_str:<5} | {entry_t:<17} | {r['entry_price']:<9.2f} | {exit_t:<17} | {r['exit_price']:<9.2f} | {r['exit_type']:<14} | {bars_held:<5} | {ret_2x*100:+7.2f}% | {flag}")

conn.close()
