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
    
    engine = SLTPEngine(**DUAL_MODE_V20)
    stats, trades, eq = engine.run(
        df=sig_df[['open', 'high', 'low', 'close', 'volume']],
        signal=sig_df['signal'],
        sl_prices=sig_df['sl_price']
    )
    
    tdf = SLTPEngine.trades_to_df(trades)
    
    # 单利收益 (Simple Sum)
    simple_sum = tdf['capital_return'].sum() * 100
    # 复利收益 (Compounded Product)
    compound_ret = (eq.iloc[-1] - 1.0) * 100
    
    print(f"[{symbol}]")
    print(f"  - 单利累加收益 (不复利 / 每次固定本金): {simple_sum:+.2f}%")
    print(f"  - 真实复利收益 (带复利 / 动态按净值滚仓): {compound_ret:+.2f}%")
    print(f"  - 年化复利收益 (Annualized Return):    {stats['AnnRet%']:+.2f}%")

conn.close()
