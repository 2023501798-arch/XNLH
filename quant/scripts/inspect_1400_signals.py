import sqlite3
import pandas as pd
import sys
sys.path.insert(0, '/opt/xnlh')
from trading.signal_builder import build_signal

print("="*90)
print("=== 14:00 (UTC 06:00) 实时信号全流程诊断脚本 ===")
print("="*90)

conn_alpha = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
df_k = pd.read_sql_query("SELECT * FROM ohlcv_1h WHERE ts >= datetime('now', '-10 days')", conn_alpha)
df_oi = pd.read_sql_query("SELECT * FROM open_interest WHERE ts >= datetime('now', '-10 days')", conn_alpha)
conn_alpha.close()

print(f"1. 行情数据库获取状况: OHLCV 1H {len(df_k)} 行 | Open Interest {len(df_oi)} 行")
if not df_k.empty:
    print(f"   OHLCV 最新时间戳: {df_k['ts'].max()}")
if not df_oi.empty:
    print(f"   Open Interest 最新时间戳: {df_oi['ts'].max()}")

print("\n2. 计算三个标的的 6H 信号:")
for sym in ['BTC', 'HYPE', 'ZEC']:
    d6 = build_signal(sym, df_k, df_oi, lookback=24, threshold=20)
    if d6 is not None and not d6.empty:
        latest = d6.iloc[-1]
        print(f"   - {sym:<5}: 最新 6H 时间戳={d6.index[-1]} | 因子变化率={latest['chg']:+.4f} | p_high={latest['ph']:.6f} | p_low={latest['pl']:.6f} | 信号={int(latest['signal'])}")
    else:
        print(f"   - {sym:<5}: ⚠️ build_signal 返回为空")

print("\n3. 检查 trading_log.db 中最新的 signals 与 decision_log:")
conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
conn_log.row_factory = sqlite3.Row
signals = conn_log.execute("SELECT * FROM signals ORDER BY ts DESC LIMIT 5").fetchall()
decisions = conn_log.execute("SELECT * FROM decision_log ORDER BY ts DESC LIMIT 5").fetchall()
trades = conn_log.execute("SELECT * FROM trades ORDER BY rowid DESC LIMIT 5").fetchall()
conn_log.close()

print("   --- 最近 5 条 signals 记录 ---")
for s in signals:
    print(f"     [{s['ts']}] {s['symbol']} -> {s['direction']} (score={s['score']:.4f}, reason={s['reason']})")

print("   --- 最近 5 条 decision_log 记录 ---")
for d in decisions:
    print(f"     [{d['ts']}] risk={d['risk']} portfolio={d['portfolio']} reason={d['reason']}")

print("   --- 最近 5 条 trades 记录 ---")
for t in trades:
    print(f"     {t['trade_id']} | {t['symbol']} | {t['direction']} | entry={t['entry_price']} | exit={t['exit_price']} ({t['exit_type']})")

print("="*90)
