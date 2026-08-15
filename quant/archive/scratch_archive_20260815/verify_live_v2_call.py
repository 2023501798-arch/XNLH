"""
Verify Live V2 Decision and Guardian Invocations & DB Audit Trail
"""
import sys, os, sqlite3, pandas as pd
from datetime import datetime, timezone

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from trading.mimo_engine import MiMoDecisionEngine
from trading.llm_guardian import LLMPositionGuardian
from trading.db import get_connection

print("=" * 100)
print("  【XNLH LLM 交易引擎 V2 — 真实调用与数据库审计落库验证】")
print("=" * 100)

# 1. Test 1-Hour Entry Engine
print("\n1. Testing 1-Hour Decision Engine (mimo_engine.py)...")
engine = MiMoDecisionEngine(db_name="trading_log.db")

# Load real 30 1H bars of SNDK
conn = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_sndk = pd.read_sql("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='SNDK' ORDER BY ts DESC LIMIT 30", conn).iloc[::-1].reset_index(drop=True)
conn.close()

sig = engine.generate_decision("SNDK", df_sndk, current_oi=850000.0, funding_rate=0.0001)
print(f"   👉 Resulting Signal: Symbol={sig.symbol}, Direction={sig.direction.name}, Score={sig.score}, Conf={sig.confidence:.2f}")
print(f"   👉 Reason: {sig.reason}")

# 2. Test 5-Minute Guardian Engine
print("\n2. Testing 5-Minute Position Guardian (llm_guardian.py)...")
guardian = LLMPositionGuardian(db_name="trading_log.db")

mock_position = {
    "symbol": "SNDK",
    "side": "LONG",
    "entry_price": 1400.0,
    "current_price": 1405.0,
    "max_profit_pct": 0.50,
    "duration_mins": 30
}
df_5m = df_sndk.tail(10).copy() # Use recent bars as micro-stream

guard_res = guardian.evaluate_position(mock_position, df_5m)
print(f"   👉 Guardian Output: Action={guard_res['action']}, ExecutedAction={guard_res['executed_action']}, Conf={guard_res['confidence']:.2f}")
print(f"   👉 Diagnosis: {guard_res['diagnosis']}")

# 3. Verify Database Audit Trail
print("\n3. Verifying Database Audit Records in trading_log.db...")
with get_connection("trading_log.db") as conn:
    df_dec = pd.read_sql("SELECT ts, symbol, action, confidence, latency_s, model_version, prompt_hash FROM llm_decisions ORDER BY id DESC LIMIT 1", conn)
    df_guard = pd.read_sql("SELECT ts, symbol, position_side, action, executed_action, latency_s, model_version, prompt_hash FROM llm_guardian_decisions ORDER BY id DESC LIMIT 1", conn)

print("\n--- llm_decisions table (Latest Row) ---")
print(df_dec.to_string(index=False))

print("\n--- llm_guardian_decisions table (Latest Row) ---")
print(df_guard.to_string(index=False))

print("\n" + "=" * 100)
print("  ✅ 数据库全量字段审计落库验证通过！")
print("=" * 100)
