"""
IC 胜率 + 交易分布分析
"""
import sqlite3
import pandas as pd
import numpy as np
from scipy.stats import spearmanr
import sys
sys.path.insert(0, '/opt/xnlh')

DB_TRADING = '/opt/xnlh/data/trading_log.db'
DB_ALPHA = '/opt/xnlh/data/alpha_os.db'

# ===== 1. 获取所有历史交易 =====
conn_t = sqlite3.connect(DB_TRADING)
trades = pd.read_sql("""
    SELECT trade_id, symbol, direction, alpha_name, 
           entry_price, exit_price, entry_time, exit_time,
           exit_type, pnl, pnl_pct, score, confidence, reason
    FROM trades 
    ORDER BY entry_time
""", conn_t)
conn_t.close()

print(f"=== 历史交易 ===")
print(f"总交易数: {len(trades)}")
print(f"时间范围: {trades['entry_time'].min()} ~ {trades['exit_time'].max()}")
print(f"标的: {trades['symbol'].unique().tolist()}")
print()

# ===== 2. 计算每笔交易入场时的 IC =====
def calc_ic_at_ts(sym, ts):
    conn = sqlite3.connect(DB_ALPHA)
    data = pd.read_sql('''
        SELECT oi.ts, oi.oi_value, p.close
        FROM open_interest oi
        JOIN ohlcv_1h p ON oi.ts = p.ts AND oi.symbol = p.symbol
        WHERE oi.symbol=? AND oi.ts <= ?
        ORDER BY oi.ts DESC
        LIMIT 250
    ''', conn, params=(sym, ts))
    conn.close()
    
    if len(data) < 200:
        return None
    
    data['ts'] = pd.to_datetime(data['ts'], format='mixed', utc=True)
    data = data.set_index('ts').sort_index()
    if data.index.has_duplicates:
        data = data[~data.index.duplicated(keep='last')]
    
    d6 = data.resample('6h').last().dropna()
    d6['oi_chg'] = d6['oi_value'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6 = d6.dropna(subset=['oi_chg', 'fwd_ret'])
    
    if len(d6) < 28:
        return None
    
    recent = d6.iloc[-28:]
    ic, p = spearmanr(recent['oi_chg'], recent['fwd_ret'])
    return ic if not np.isnan(ic) else None

print("计算每笔交易入场时 IC...")
trades['entry_ts_dt'] = pd.to_datetime(trades['entry_time'], format='mixed', utc=True)
ic_values = []
for _, row in trades.iterrows():
    ic = calc_ic_at_ts(row['symbol'], row['entry_time'])
    ic_values.append(ic)
trades['ic_at_entry'] = ic_values

valid_ic = trades.dropna(subset=['ic_at_entry'])
print(f"有效 IC 数据: {len(valid_ic)}/{len(trades)} 笔")

# ===== 3. IC 区间统计 =====
print(f"\n{'='*70}")
print(f"=== IC 区间胜率分析 ===")
print(f"{'='*70}")
bins = [(-999, -0.1), (-0.1, 0), (0, 0.05), (0.05, 0.10), (0.10, 0.15), (0.15, 0.19), (0.19, 0.30), (0.30, 999)]
labels = ['IC<-0.1', '-0.1~0', '0~0.05', '0.05~0.10', '0.10~0.15', '0.15~0.19', '0.19~0.30', 'IC>0.30']

print(f"{'IC区间':<14} {'笔数':>4} {'胜率':>6} {'平均PnL%':>10} {'总PnL%':>10} {'盈利因子':>8} {'胜数':>4} {'负数':>4}")
print("-" * 75)

for (lo, hi), label in zip(bins, labels):
    mask = (trades['ic_at_entry'] > lo) & (trades['ic_at_entry'] <= hi)
    subset = trades[mask]
    n = len(subset)
    if n == 0:
        print(f"{label:<14} {n:>4}   {'--':>6} {'--':>10} {'--':>10} {'--':>8} {'--':>4} {'--':>4}")
        continue
    
    wins = subset[subset['pnl'] > 0]
    losses = subset[subset['pnl'] <= 0]
    win_rate = len(wins) / n * 100
    
    avg_pnl = subset['pnl_pct'].mean() * 100
    total_pnl = subset['pnl_pct'].sum() * 100
    
    gross_profit = wins['pnl'].sum() if len(wins) > 0 else 0
    gross_loss = abs(losses['pnl'].sum()) if len(losses) > 0 else 0
    pf = gross_profit / gross_loss if gross_loss > 0 else float('inf')
    
    print(f"{label:<14} {n:>4} {win_rate:>5.1f}% {avg_pnl:>9.2f}% {total_pnl:>9.2f}% {pf:>8.2f} {len(wins):>4} {len(losses):>4}")

# ===== 4. 按标的分布 =====
print(f"\n{'='*70}")
print(f"=== 按标的分布 ===")
print(f"{'='*70}")
for sym in trades['symbol'].unique():
    sub = trades[trades['symbol'] == sym]
    wins = len(sub[sub['pnl'] > 0])
    total = len(sub)
    wr = wins / total * 100 if total > 0 else 0
    total_pnl = sub['pnl'].sum()
    avg_ic = sub['ic_at_entry'].mean()
    long_trades = len(sub[sub['direction'] == 'LONG'])
    short_trades = len(sub[sub['direction'] == 'SHORT'])
    print(f"  {sym}: {total}笔 (L:{long_trades} S:{short_trades}) 胜率={wr:.1f}% 总PnL={total_pnl:.2f} 平均IC={avg_ic:.4f}")

# ===== 5. IC 与 PnL 相关性 =====
valid = trades.dropna(subset=['ic_at_entry', 'pnl'])
if len(valid) >= 5:
    corr = np.corrcoef(valid['ic_at_entry'], valid['pnl'])[0, 1]
    print(f"\n=== IC 与 PnL 相关性 ===")
    print(f"  Pearson 相关系数: {corr:.4f}")
    print(f"  含义: {'IC越高PnL越高' if corr > 0 else 'IC越高PnL越低'}")

# ===== 6. 月度交易分布 =====
print(f"\n{'='*70}")
print(f"=== 月度交易分布 ===")
print(f"{'='*70}")
trades['month'] = trades['entry_ts_dt'].dt.strftime('%Y-%m')
monthly = trades.groupby('month').agg(
    count=('pnl', 'count'),
    wins=('pnl', lambda x: (x > 0).sum()),
    total_pnl=('pnl', 'sum'),
    avg_ic=('ic_at_entry', 'mean'),
).reset_index()
monthly['win_rate'] = (monthly['wins'] / monthly['count'] * 100).round(1)
print(f"{'月份':<8} {'笔数':>4} {'胜率':>6} {'总PnL':>10} {'平均IC':>8}")
print("-" * 45)
for _, r in monthly.iterrows():
    ic_str = f"{r['avg_ic']:.4f}" if pd.notna(r['avg_ic']) else "N/A"
    print(f"{r['month']:<8} {r['count']:>4} {r['win_rate']:>5.1f}% {r['total_pnl']:>9.2f} {ic_str:>8}")

# ===== 7. 出场方式分布 =====
print(f"\n{'='*70}")
print(f"=== 出场方式分布 ===")
print(f"{'='*70}")
exit_types = trades.groupby('exit_type').agg(
    count=('pnl', 'count'),
    wins=('pnl', lambda x: (x > 0).sum()),
    total_pnl=('pnl', 'sum'),
    avg_pnl=('pnl_pct', lambda x: x.mean() * 100),
).reset_index()
exit_types['win_rate'] = (exit_types['wins'] / exit_types['count'] * 100).round(1)
for _, r in exit_types.iterrows():
    print(f"  {r['exit_type']}: {r['count']}笔 胜率={r['win_rate']:.1f}% 总PnL={r['total_pnl']:.2f} 均PnL={r['avg_pnl']:.2f}%")
