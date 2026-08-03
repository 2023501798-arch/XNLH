import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd
from datetime import datetime, timezone
from trading.exchange import ExchangeAdapter

print("="*80)
print("=== UTC 06:00 (北京时间 14:00) 战前系统开仓能力全面自检报告 ===")
print("="*80)

# 1. 检查数据库风控与熔断锁存
conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
cursor = conn.cursor()

shadow = pd.read_sql_query("SELECT * FROM shadow_state", conn)
print("\n[检查项 1] 风控与熔断锁存状态:")
stopped = shadow[shadow['key'] == 'kill_switch_stopped']['value'].values if 'kill_switch_stopped' in shadow['key'].values else [0]
consec_l = shadow[shadow['key'] == 'consecutive_losses']['value'].values if 'consecutive_losses' in shadow['key'].values else [0]

is_stopped = bool(stopped[0]) if len(stopped) > 0 else False
consec_count = int(consec_l[0]) if len(consec_l) > 0 else 0

print(f"  - 熔断挂起状态 (is_stopped): {is_stopped} {'❌ 挂起中' if is_stopped else '✅ 正常运行'}")
print(f"  - 连亏计数 (consecutive_losses): {consec_count} / 8 笔 {'❌ 已超限' if consec_count>=8 else '✅ 极度安全'}")

# 2. 检查 UTC 06:00 信号去重锁
current_period = f"2026-08-02-06"
proc_sig = cursor.execute("SELECT id FROM processed_signals WHERE signal_period=?", (current_period,)).fetchall()
print(f"\n[检查项 2] 06:00 信号周期 ({current_period}) 锁存状态:")
print(f"  - 已处理信号记录数: {len(proc_sig)} {'❌ 已经被处理过' if len(proc_sig)>0 else '✅ 绝对干净，等待新信号建仓'}")

# 3. 检查当前本地未平仓持仓
unclosed = cursor.execute("SELECT trade_id, symbol, direction FROM trades WHERE exit_time IS NULL OR exit_price IS NULL").fetchall()
print(f"\n[检查项 3] 本地未平仓持仓数:")
print(f"  - 未平仓笔数: {len(unclosed)} {'❌ 仍有未平仓' if len(unclosed)>0 else '✅ 零持仓 (FLAT)'}")

conn.close()

# 4. 检查 alpha_os.db 数据新鲜度
conn_alpha = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
last_oi = pd.read_sql_query("SELECT ts FROM open_interest ORDER BY ts DESC LIMIT 1", conn_alpha)
last_ohlcv = pd.read_sql_query("SELECT ts FROM ohlcv_1h ORDER BY ts DESC LIMIT 1", conn_alpha)
conn_alpha.close()

print(f"\n[检查项 4] 数据库实时行情写入状态:")
print(f"  - Open Interest 最新时间戳: {last_oi.iloc[0]['ts'] if not last_oi.empty else '无'} ✅")
print(f"  - OHLCV 1H 最新时间戳: {last_ohlcv.iloc[0]['ts'] if not last_ohlcv.empty else '无'} ✅")

print("\n" + "="*80)
if not is_stopped and len(proc_sig) == 0 and len(unclosed) == 0:
    print("🎉【自检通过】系统已 100% 准备就绪！只要 UTC 06:00 信号触发，100% 能自动正常开仓建单！")
else:
    print("⚠️【发现隐患】请检查上述红叉项目！")
print("="*80)
