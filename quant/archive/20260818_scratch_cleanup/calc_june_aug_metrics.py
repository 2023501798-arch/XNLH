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
    
    # 构造信号 (必须用全量数据计算均线，然后切片 6~8 月)
    sig_df = build_dual_mode_opening_signal(
        sym=symbol,
        ohlcv_raw=raw_df,
        **DUAL_MODE_V20_SIGNAL
    )
    sig_df['ts'] = pd.to_datetime(sig_df['ts'], utc=True)
    sig_df.set_index('ts', inplace=True)
    
    # 切片 2026-06-01 之后
    sig_df_june = sig_df[sig_df.index >= '2026-06-01 00:00:00']
    
    engine = SLTPEngine(**DUAL_MODE_V20)
    stats, trades, eq = engine.run(
        df=sig_df_june[['open', 'high', 'low', 'close', 'volume']],
        signal=sig_df_june['signal'],
        sl_prices=sig_df_june['sl_price']
    )
    
    tdf = SLTPEngine.trades_to_df(trades)
    
    print(f"\n=======================================================")
    print(f"       【{symbol}】 6月~8月 真实回测指标 (2026-06-01 至 2026-08-15)       ")
    print(f"=======================================================")
    print(f"交易笔数: {stats.get('Trades', 0)} 笔")
    print(f"胜率 (Win Rate): {stats.get('WR%', 0):.1f}%")
    print(f"总收益率 (2x 杠杆全扣费): {stats.get('TotalRet%', 0):+.2f}%")
    print(f"盈亏比 (Profit Factor): {stats.get('PF', 0):.2f}")
    print(f"最大回撤 (Max Drawdown): {stats.get('MDD%', 0):.2f}%")
    print(f"夏普比率 (Sharpe): {stats.get('Sharpe', 0):.2f}")
    
    # 按月统计
    if not tdf.empty:
        tdf['month'] = [str(sig_df_june.index[t['entry_idx']])[:7] for t in trades]
        print("\n--- 按月份拆解胜率与收益 ---")
        for m, grp in tdf.groupby('month'):
            m_wins = len(grp[grp['capital_return'] > 0])
            m_total = len(grp)
            m_wr = m_wins / m_total * 100
            m_ret = grp['capital_return'].sum() * 100
            print(f"  • {m} 月: {m_total:2d} 笔 | 胜率: {m_wr:5.1f}% ({m_wins}胜/{m_total-m_wins}负) | 单利收益: {m_ret:+6.2f}%")

conn.close()
