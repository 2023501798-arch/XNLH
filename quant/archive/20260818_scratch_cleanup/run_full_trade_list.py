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
    
    # 构造信号
    sig_df = build_dual_mode_opening_signal(
        sym=symbol,
        ohlcv_raw=raw_df,
        **DUAL_MODE_V20_SIGNAL
    )
    
    sig_df['ts'] = pd.to_datetime(sig_df['ts'], utc=True)
    sig_df.set_index('ts', inplace=True)
    
    # 执行标准回测引擎
    engine = SLTPEngine(**DUAL_MODE_V20)
    stats, trades, eq = engine.run(
        df=sig_df[['open', 'high', 'low', 'close', 'volume']],
        signal=sig_df['signal'],
        sl_prices=sig_df['sl_price']
    )
    
    tdf = SLTPEngine.trades_to_df(trades)
    
    print(f"\n=========================================================================================")
    print(f"       【{symbol}】 历史标准回测逐笔交易明细 (SLTPEngine v2.0 - 2026-04 至 2026-08)       ")
    print(f"=========================================================================================")
    print(f"标的: {symbol}")
    print(f"数据总 K 线: {len(sig_df)} 根 1H Bar ({sig_df.index.min()} ~ {sig_df.index.max()})")
    print(f"总交易笔数: {stats.get('Trades', 0)} 笔")
    print(f"胜率 (Win Rate): {stats.get('WR%', 0):.1f}%")
    print(f"总收益率 (2x 杠杆全扣费): {stats.get('TotalRet%', 0):+.2f}%")
    print(f"最大回撤 (Max Drawdown): {stats.get('MDD%', 0):.2f}%")
    print(f"盈亏比 (Profit Factor): {stats.get('PF', 0):.2f}")
    print(f"夏普比率 (Sharpe Ratio): {stats.get('Sharpe', 0):.2f}")
    print(f"出场分布: {stats.get('ExitTypes', {})}")
    
    print(f"\n--- 【{symbol}】 最近 20 笔逐笔明细清单 ---")
    print(f"{'序号':<4} | {'方向':<5} | {'入场时间 (UTC)':<17} | {'入场价':<9} | {'出场时间 (UTC)':<17} | {'出场价':<9} | {'出场类型':<14} | {'持仓':<5} | {'2x净盈亏':<9} | {'胜负'}")
    print("-" * 115)
    
    sample_trades = tdf.tail(20) if len(tdf) > 20 else tdf
    for idx, r in sample_trades.iterrows():
        d_str = str(r['direction'])
        ret_2x = r['capital_return']
        flag = "[WIN ]" if ret_2x > 0 else "[LOSS]"
        entry_t = str(sig_df.index[r['entry_idx']])[:16]
        exit_t = str(sig_df.index[r['exit_idx']])[:16]
        bars_held = f"{r['bars_held']}h"
        print(f"#{idx+1:02d}  | {d_str:<5} | {entry_t:<17} | {r['entry_price']:<9.2f} | {exit_t:<17} | {r['exit_price']:<9.2f} | {r['exit_type']:<14} | {bars_held:<5} | {ret_2x*100:+7.2f}% | {flag}")

conn.close()
