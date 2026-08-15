"""
Live System Data Correctness & Health Audit
===========================================
Audits:
1. Database Connectivity & Table Sizes (alpha_os.db, trading_log.db)
2. Time Freshness & Latest Record Timestamps (UTC)
3. Price & OI Invariant Integrity (No inverted bars, no nulls, no duplicates)
4. Gap / Missing Bar Check for Live Universe (HYPE, ZEC, ETH, BTC)
5. Live Signal Generation Verification (AlphaEngine)
6. RegimeGate Current State & Metrics (Activity, 7D IC)
7. Trading Log & Position State Audit
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timezone

from trading.strategy_config import UNIVERSE as SYMBOLS, WEIGHTS
from trading.alpha_engine import AlphaEngine
from trading.regime_gate import regime_gate

ALPHA_DB = 'd:/XNLH/data/alpha_os.db'
TRADING_DB = 'd:/XNLH/data/trading_log.db'

print("=" * 95)
print("  【实盘系统数据与运行状态全景审计】")
print(f"  当前时间: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC")
print("=" * 95)

# ------------------------------------------------------------------------------
# 1. 数据库物理文件与表结构统计
# ------------------------------------------------------------------------------
print("\n[1. 核心数据库文件与表结构统计]")
for db_file in [ALPHA_DB, TRADING_DB]:
    if os.path.exists(db_file):
        sz_mb = os.path.getsize(db_file) / (1024 * 1024)
        print(f"  • 文件: {db_file} (大小: {sz_mb:.2f} MB)")
        conn = sqlite3.connect(db_file)
        tables = [t[0] for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        for tbl in tables:
            cnt = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            print(f"    - 表 {tbl:<20}: {cnt:>10,d} 行")
        conn.close()
    else:
        print(f"  • [ERROR] 数据库不存在: {db_file}")

# ------------------------------------------------------------------------------
# 2. 实盘 Universe 各标的最新时间与数据完整性
# ------------------------------------------------------------------------------
print("\n" + "-" * 95)
print("[2. 实盘 Universe 标的数据新鲜度与时序连续性]")
print("-" * 95)
print(f"  {'标的':<6} {'K线最新时间(UTC)':<22} {'OI最新时间(UTC)':<22} {'K线总数':>9} {'OI总数':>9} {'缺失空洞(近30天)'}")
print("  " + "-" * 91)

conn_a = sqlite3.connect(ALPHA_DB)

for sym in ['HYPE', 'ZEC', 'ETH', 'BTC']:
    k_res = conn_a.execute("SELECT MIN(ts), MAX(ts), COUNT(*) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
    oi_res = conn_a.execute("SELECT MIN(ts), MAX(ts), COUNT(*) FROM open_interest WHERE symbol=?", (sym,)).fetchone()
    
    # Check 30-day gaps
    df_k30 = pd.read_sql("SELECT ts FROM ohlcv_1h WHERE symbol=? AND ts >= datetime('now', '-30 days') ORDER BY ts", conn_a, params=(sym,))
    if not df_k30.empty:
        df_k30['dt'] = pd.to_datetime(df_k30['ts'])
        diffs = df_k30['dt'].diff().dropna()
        gaps = (diffs > pd.Timedelta(hours=1)).sum()
        gap_str = f"0 处断点 (100% 连续)" if gaps == 0 else f"⚠️ 发现 {gaps} 处断点"
    else:
        gap_str = "无近期数据"
        
    print(f"  {sym:<6} {str(k_res[1]):<22} {str(oi_res[1]):<22} {k_res[2]:>9,d} {oi_res[2]:>9,d} {gap_str}")

# ------------------------------------------------------------------------------
# 3. 价格与持仓量物理约束检查 (Invariant Sanity Check)
# ------------------------------------------------------------------------------
print("\n" + "-" * 95)
print("[3. 价格与持仓量物理约束检查 (坏点扫描)]")
print("-" * 95)

inv_high_low = conn_a.execute("SELECT COUNT(*) FROM ohlcv_1h WHERE high < low").fetchone()[0]
inv_neg_price = conn_a.execute("SELECT COUNT(*) FROM ohlcv_1h WHERE close <= 0 OR open <= 0").fetchone()[0]
inv_neg_oi = conn_a.execute("SELECT COUNT(*) FROM open_interest WHERE oi <= 0 OR oi_value <= 0").fetchone()[0]
inv_null_k = conn_a.execute("SELECT COUNT(*) FROM ohlcv_1h WHERE ts IS NULL OR symbol IS NULL OR close IS NULL").fetchone()[0]
inv_null_oi = conn_a.execute("SELECT COUNT(*) FROM open_interest WHERE ts IS NULL OR symbol IS NULL OR oi_value IS NULL").fetchone()[0]
inv_dup_k = conn_a.execute("SELECT COUNT(*) FROM (SELECT ts, symbol, COUNT(*) FROM ohlcv_1h GROUP BY ts, symbol HAVING COUNT(*) > 1)").fetchone()[0]
inv_dup_oi = conn_a.execute("SELECT COUNT(*) FROM (SELECT ts, symbol, COUNT(*) FROM open_interest GROUP BY ts, symbol HAVING COUNT(*) > 1)").fetchone()[0]

print(f"  • 价格倒挂 (High < Low)     : {inv_high_low:>6} 处 (正常: 0)")
print(f"  • 非正价格 (Close/Open <= 0): {inv_neg_price:>6} 处 (正常: 0)")
print(f"  • 非正持仓 (OI/OI_Val <= 0) : {inv_neg_oi:>6} 处 (正常: 0)")
print(f"  • K线主键/关键列为 NULL      : {inv_null_k:>6} 处 (正常: 0)")
print(f"  • OI主键/关键列为 NULL       : {inv_null_oi:>6} 处 (正常: 0)")
print(f"  • K线主键重复记录            : {inv_dup_k:>6} 处 (正常: 0)")
print(f"  • OI主键重复记录             : {inv_dup_oi:>6} 处 (正常: 0)")

all_inv_ok = (inv_high_low == 0 and inv_neg_price == 0 and inv_neg_oi == 0 and 
              inv_null_k == 0 and inv_null_oi == 0 and inv_dup_k == 0 and inv_dup_oi == 0)
print(f"  --> 物理约束审计结论: {'✔ 100% 物理健康，无任何坏点！' if all_inv_ok else '❌ 发现坏点需要清洗！'}")

conn_a.close()

# ------------------------------------------------------------------------------
# 4. 实盘信号生成与门控状态测试 (Live AlphaEngine & RegimeGate)
# ------------------------------------------------------------------------------
print("\n" + "-" * 95)
print("[4. 实盘信号引擎与 RegimeGate 状态实时计算]")
print("-" * 95)

alpha_eng = AlphaEngine(ALPHA_DB)
signals = alpha_eng.generate_signals(SYMBOLS)

print(f"  当前生成信号状态 (共 {len(signals)} 个标的):")
for sig in signals:
    # Check regime gate
    allowed = regime_gate.check(sig.symbol)
    state_info = regime_gate.states.get(sig.symbol, {})
    act = state_info.get('activity', 0)
    ic_7d = state_info.get('ic_7d', 0)
    st = state_info.get('state', 'UNKNOWN')
    
    gate_status = "✔ 放行 (ACTIVE)" if allowed else f"🛡️ 阻断 ({st})"
    sig_name = sig.direction.name
    print(f"  • {sig.symbol:<5}: 信号={sig_name:<6} (得分={sig.score:+.2%}) | 门控={gate_status:<16} | 活跃度={act:.3%} | 7D_IC={ic_7d:+.3f}")

# ------------------------------------------------------------------------------
# 5. 实盘交易日志与持仓状态检查 (trading_log.db)
# ------------------------------------------------------------------------------
print("\n" + "-" * 95)
print("[5. 实盘交易日志、权益与持仓状态]")
print("-" * 95)

conn_t = sqlite3.connect(TRADING_DB)
try:
    recent_signals = pd.read_sql("SELECT ts, symbol, direction, score, status FROM signals ORDER BY ts DESC LIMIT 5", conn_t)
    print("  最新 5 条实盘信号记录:")
    print(recent_signals.to_string(index=False) if not recent_signals.empty else "  (无历史信号，等待实盘周期运行)")
except Exception as e:
    print(f"  查询 signals 表: {e}")

try:
    active_pos = pd.read_sql("SELECT * FROM shadow_positions WHERE side IS NOT NULL", conn_t)
    print(f"\n  当前影子持仓 (shadow_positions): {len(active_pos)} 个")
    if not active_pos.empty:
        print(active_pos.to_string(index=False))
except Exception as e:
    print(f"  查询 shadow_positions 表: {e}")

conn_t.close()

print("\n" + "=" * 95)
print("  实盘系统数据健康检查完毕。")
print("=" * 95)
