import sys
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, 'D:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
import os
from backtest.engine import SLTPEngine

def calc_compounding():
    os_db_path = '/opt/xnlh/data/alpha_os.db' if os.path.exists('/opt/xnlh/data/alpha_os.db') else 'D:/XNLH/data/alpha_os.db'
    conn = sqlite3.connect(os_db_path)

    symbols = ['BTC', 'HYPE', 'ZEC']
    data_dict = {}

    for sym in symbols:
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(sym,))
        price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(sym,))
        if len(oi) == 0 or len(price) == 0:
            continue
        oi['ts'] = pd.to_datetime(oi['ts'])
        price['ts'] = pd.to_datetime(price['ts'])
        merged = oi.set_index('ts').join(price.set_index('ts'), how='inner').dropna()
        merged_6h = merged.resample('6h').agg({
            'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'
        }).dropna()
        merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
        data_dict[sym] = merged_6h[(merged_6h.index >= '2026-06-25') & (merged_6h.index <= '2026-07-28')]

    conn.close()

    engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, pos_size=0.33, fee=0.0005, slippage=0.0001, max_hold=4)

    all_july_trades = []

    for sym, data in data_dict.items():
        factor = data['factor'].dropna()
        signals = pd.Series(0, index=factor.index)
        for i in range(24, len(factor)):
            current = factor.iloc[i]
            window = factor.iloc[i-24:i]
            p_high = np.percentile(window, 80)
            p_low = np.percentile(window, 20)
            if current >= p_high:
                signals.iloc[i] = 1
            elif current <= p_low:
                signals.iloc[i] = -1

        metrics, t_list, eq = engine.run(data, signals)
        for t in t_list:
            t_dict = dict(t) if isinstance(t, dict) else t.__dict__ if hasattr(t, '__dict__') else {}
            entry_idx = t_dict.get('entry_idx')
            if entry_idx is not None and entry_idx < len(data):
                entry_time = data.index[entry_idx]
                if entry_time >= pd.to_datetime('2026-07-01'):
                    t_dict['symbol'] = sym
                    t_dict['entry_time'] = entry_time
                    all_july_trades.append(t_dict)

    # 乱序交易按时间严格排序模拟真实复利账户
    df_trades = pd.DataFrame(all_july_trades).sort_values('entry_time').reset_index(drop=True)

    INITIAL_CAPITAL = 547.0
    equity = INITIAL_CAPITAL
    equity_curve = [equity]

    for idx, row in df_trades.iterrows():
        ret = row['return']
        # 每笔按当时账户总资金的 33% 动态建仓复利
        pos_usd = equity * 0.33
        pnl = pos_usd * ret
        equity += pnl
        equity_curve.append(equity)

    total_pnl = equity - INITIAL_CAPITAL
    total_ret_pct = (total_pnl / INITIAL_CAPITAL) * 100

    print("=========================================================================")
    print("       【以 547 USDT 初始本金在 7 月份 (07-01 ~ 07-27) 动态复利模拟报告】")
    print("=========================================================================")
    print(f"  - 初始账户本金  : {INITIAL_CAPITAL:.2f} USDT")
    print(f"  - 7月总交易笔数  : {len(df_trades)} 笔")
    print(f"  - 动态复利期末资金: {equity:.2f} USDT")
    print(f"  - 7月份净赚利润  : {total_pnl:+.2f} USDT")
    print(f"  - 7月份复利总收益: {total_ret_pct:+.2f} %")
    print("=========================================================================\n")

if __name__ == '__main__':
    calc_compounding()
