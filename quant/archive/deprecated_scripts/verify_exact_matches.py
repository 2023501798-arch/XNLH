import sqlite3
import pandas as pd

conn_os = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
conn_log.row_factory = sqlite3.Row

# Get live signals for last 2 days
signals = conn_log.execute('''
    SELECT ts, symbol, direction, score 
    FROM signals 
    WHERE ts >= '2026-07-23' 
    ORDER BY ts DESC
''').fetchall()

# Prepare 6H factor series
factor_dfs = {}
for sym in ['BTC', 'HYPE', 'ZEC']:
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts ASC', conn_os, params=(sym,))
    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts')
    oi_1h = oi.resample('1h').last().dropna()
    oi_6h = oi_1h.resample('6h').last().dropna()
    factor = oi_6h['oi_value'].pct_change(1).dropna()
    factor_dfs[sym] = factor

print("=== 检查实盘Score在6H回测因子中是否有精确到8位小数的100%匹配 ===")
for s in signals:
    live_ts = s['ts']
    sym = s['symbol']
    live_dir = s['direction']
    live_score = s['score']
    
    if sym in factor_dfs:
        factor = factor_dfs[sym]
        # Exact match check
        diffs = (factor - live_score).abs()
        min_diff = diffs.min()
        best_bar_ts = diffs.idxmin()
        best_val = factor.loc[best_bar_ts]
        
        match_str = "100% 精确匹配 (0偏差)" if min_diff < 1e-8 else f"偏差 {min_diff:.8f}"
        print(f"实盘触发时间: {live_ts[:19]} | 标的: {sym:<4} | 实盘Score: {live_score:+.8f} ==> 对应6H K线: [{best_bar_ts}] Score: {best_val:+.8f} | {match_str}")

conn_os.close()
conn_log.close()
