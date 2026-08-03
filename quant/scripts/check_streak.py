import sqlite3
import pandas as pd

conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
df = pd.read_sql_query(
    "SELECT ts, symbol, direction, entry_price, exit_price, pnl, pnl_pct, exit_type FROM trades WHERE exit_type IS NOT NULL AND exit_type != 'reconciliation' ORDER BY ts DESC LIMIT 15", conn)
conn.close()

print("=== 最近 15 笔已平仓交易 (按时间倒序) ===")
streak = 0
for idx, r in df.iterrows():
    p = float(r['pnl_pct'] or 0) * 100
    pnl = float(r['pnl'] or 0)
    win = "✅ 盈" if pnl > 0 else "❌ 亏"
    print(f"{r['ts'][:16]} | {r['symbol']:<5} | {r['direction']:<5} | {p:+.2f}% (${pnl:+.2f}) | {r['exit_type']:<12} | {win}")

# 计算当前连亏
df_asc = df.iloc[::-1]
consecutive_losses = 0
for idx, r in df.iterrows():
    pnl = float(r['pnl'] or 0)
    if pnl < 0:
        consecutive_losses += 1
    else:
        break

print(f"\n当前连续亏损笔数: {consecutive_losses}")
print(f"熔断阈值: 8 笔连亏")
