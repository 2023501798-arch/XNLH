import sys
import sqlite3
import pandas as pd
import numpy as np

sys.path.insert(0, '/opt/xnlh')
from backtest.engine import SLTPEngine

LOOKBACK = 24
THRESHOLD = 20
FIXED_SL = 0.05
TRAILING_SL = 0.04
TAKE_PROFIT = 0.05
MAX_HOLD = 4
FEE = 0.0007

SYMBOLS = ['BTC', 'HYPE', 'ZEC']
WEIGHTS = {'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366}

START_DATE = '2026-06-25'
END_DATE = '2026-07-25'

DB_PATH = '/opt/xnlh/data/alpha_os.db'

def load_data(symbol, start, end):
    conn = sqlite3.connect(DB_PATH)
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(symbol,))
    if len(oi) == 0:
        conn.close()
        return None

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts')

    price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(symbol,))
    conn.close()

    if len(price) == 0:
        return None

    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts')

    merged = oi.join(price, how='inner').dropna()

    merged_6h = merged.resample('6h').agg({
        'oi_value': 'last',
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
    }).dropna()

    merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
    merged_6h = merged_6h[start:end]
    return merged_6h

def generate_signals(data):
    factor = data['factor'].dropna()
    if len(factor) < LOOKBACK + 1:
        return pd.Series(0, index=data.index, name='signal')

    signals = pd.Series(0, index=factor.index, name='signal')
    for i in range(LOOKBACK, len(factor)):
        current = factor.iloc[i]
        window = factor.iloc[i - LOOKBACK:i]
        if len(window) < 10:
            continue
        p_high = np.percentile(window, 100 - THRESHOLD)
        p_low = np.percentile(window, THRESHOLD)

        if current >= p_high:
            signals.iloc[i] = 1
        elif current <= p_low:
            signals.iloc[i] = -1

    return signals

def run_month_detailed_backtest():
    all_trades_list = []

    for sym in SYMBOLS:
        w = WEIGHTS[sym]
        data = load_data(sym, '2026-06-15', END_DATE)  # Load extra lookback
        if data is None or len(data) < LOOKBACK + 10:
            continue

        signals = generate_signals(data)
        df = data[['open', 'high', 'low', 'close']].copy()

        engine = SLTPEngine(
            fixed_sl=FIXED_SL,
            trailing_sl=TRAILING_SL,
            take_profit=TAKE_PROFIT,
            pos_size=w,
            fee=FEE,
            max_hold=MAX_HOLD,
            bars_per_year=1460,
        )

        res, trades, eq = engine.run(df, signals)
        if len(trades) > 0:
            for t in trades:
                t['symbol'] = sym
                t['weight'] = w
                t['entry_time'] = df.index[t['entry_idx']]
                t['exit_time'] = df.index[t['exit_idx']]
                all_trades_list.append(t)

    if len(all_trades_list) == 0:
        print("未找到任何交易记录！")
        return

    full_trades = pd.DataFrame(all_trades_list)
    full_trades['entry_dt'] = pd.to_datetime(full_trades['entry_time'])
    full_trades = full_trades[full_trades['entry_dt'] >= '2026-06-25'].sort_values('entry_dt').reset_index(drop=True)

    print(f"=== 2026-06-25 至 2026-07-25 (最近一个月) 回测全部交易明细 (共 {len(full_trades)} 笔) ===")
    print(f"{'序号':<3} | {'开仓时间 (UTC)':<16} | {'开仓时间 (北京时间)':<19} | {'标的':<5} | {'方向':<5} | {'开仓价':<9} | {'平仓时间 (北京时间)':<19} | {'平仓价':<9} | {'平仓类型':<16} | {'收益率%':<8}")
    print("-" * 145)

    total_pnl = 0.0
    wins = 0

    for idx, row in full_trades.iterrows():
        entry_utc = pd.to_datetime(row['entry_time'])
        exit_utc = pd.to_datetime(row['exit_time'])
        entry_bj = entry_utc + pd.Timedelta(hours=8)
        exit_bj = exit_utc + pd.Timedelta(hours=8)
        
        sym = row['symbol']
        direction = 'LONG' if row['direction'] == 1 else 'SHORT'
        entry_p = row['entry_price']
        exit_p = row['exit_price']
        exit_type = row['exit_type']
        pnl_pct = row['return'] * 100
        total_pnl += row['return']
        if row['return'] > 0:
            wins += 1

        print(f"{idx+1:<3} | {str(entry_utc)[:16]:<16} | {str(entry_bj)[:19]:<19} | {sym:<5} | {direction:<5} | {entry_p:<9.2f} | {str(exit_bj)[:19]:<19} | {exit_p:<9.2f} | {exit_type:<16} | {pnl_pct:+7.2f}%")

    print("-" * 145)
    win_rate = (wins / len(full_trades)) * 100 if len(full_trades) > 0 else 0
    print(f"最近一个月总交易数: {len(full_trades)} 笔 | 胜率: {win_rate:.1f}% | 累计总收益率: {total_pnl*100:+.2f}%")

if __name__ == '__main__':
    run_month_detailed_backtest()
