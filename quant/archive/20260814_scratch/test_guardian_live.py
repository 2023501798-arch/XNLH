"""
Live Test: Let MiMo-V2.5-Pro 'SEE' 5-Minute Micro-Market and Make Real-Time Exit/Hold Decisions
"""
import sys, pandas as pd
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from trading.mimo_engine import MiMoDecisionEngine

engine = MiMoDecisionEngine()

print("=" * 115)
print("  【让 MiMo-V2.5-Pro 大模型实时“看见” 5 分钟分时量价与持仓，现场实战裁决】")
print("=" * 115)

# -------------------------------------------------------------
# 场景 1: 多头买入后，5 分钟出现冲高回落、长上影线与巨量反向砸盘 (危险盘口)
# -------------------------------------------------------------
print("\n▶ 场景 1：【多单遭遇 5 分钟分时恶化与巨量反向下砸】")
pos1 = {
    "symbol": "SNDK",
    "side": "LONG",
    "entry_price": 1640.0,
    "current_price": 1637.5, # 仅亏损 -0.15%，还远未达到 -3% 硬止损
    "max_profit_pct": 0.45,
    "duration_mins": 35
}

# 构造恶化的 5 分钟分时流数据
bars_adverse = pd.DataFrame([
    {"ts": "2026-08-14 14:00:00", "open": 1640.0, "high": 1643.0, "low": 1639.5, "close": 1642.5, "volume": 12000},
    {"ts": "2026-08-14 14:05:00", "open": 1642.5, "high": 1647.5, "low": 1641.0, "close": 1646.0, "volume": 15000},
    {"ts": "2026-08-14 14:10:00", "open": 1646.0, "high": 1648.0, "low": 1643.0, "close": 1644.0, "volume": 28000}, # 长上影冲高受阻
    {"ts": "2026-08-14 14:15:00", "open": 1644.0, "high": 1644.5, "low": 1639.0, "close": 1640.0, "volume": 42000}, # 放量阴线吞没
    {"ts": "2026-08-14 14:20:00", "open": 1640.0, "high": 1640.5, "low": 1637.0, "close": 1637.5, "volume": 65000}  # 突发 3.5 倍巨量跳水砸盘
])

cluster_ctx1 = {"MU_5m_ret_pct": -0.75, "SOXL_5m_ret_pct": -1.2} # 美光与半导体大盘同步跳水

print("  • 持仓实况: 做多 SNDK 入场价 $1640.00 | 当前价 $1637.50 (微亏 -0.15%) | 距硬止损还很远")
print("  • 正在将 5 分钟分时量价全息切片喂入 MiMo-V2.5-Pro 进行视界研判...")
res1 = engine.evaluate_5m_position_guardian(pos1, bars_adverse, cluster_ctx1)

print(f"  👉 MiMo 最终裁决: 【{res1['action']}】 (置信度: {res1['confidence']:.2f})")
print(f"  🧠 MiMo 盘面洞察: {res1['micro_diagnosis']}")


# -------------------------------------------------------------
# 场景 2: 多头买入后，5 分钟分时顺畅主升，无异常上影线 (健康持仓)
# -------------------------------------------------------------
print("\n" + "-" * 115)
print("\n▶ 场景 2：【多单 5 分钟分时顺畅主升，成交量健康递增】")
pos2 = {
    "symbol": "SNDK",
    "side": "LONG",
    "entry_price": 1600.0,
    "current_price": 1642.0, # 浮盈 +2.62%
    "max_profit_pct": 2.70,
    "duration_mins": 45
}

bars_healthy = pd.DataFrame([
    {"ts": "2026-08-14 14:00:00", "open": 1600.0, "high": 1610.0, "low": 1598.0, "close": 1608.0, "volume": 20000},
    {"ts": "2026-08-14 14:05:00", "open": 1608.0, "high": 1618.0, "low": 1606.0, "close": 1616.0, "volume": 22000},
    {"ts": "2026-08-14 14:10:00", "open": 1616.0, "high": 1625.0, "low": 1615.0, "close": 1624.0, "volume": 25000},
    {"ts": "2026-08-14 14:15:00", "open": 1624.0, "high": 1635.0, "low": 1622.0, "close": 1633.0, "volume": 27000},
    {"ts": "2026-08-14 14:20:00", "open": 1633.0, "high": 1645.0, "low": 1631.0, "close": 1642.0, "volume": 31000}
])

cluster_ctx2 = {"MU_5m_ret_pct": +1.10, "SOXL_5m_ret_pct": +1.8}

print("  • 持仓实况: 做多 SNDK 入场价 $1600.00 | 当前价 $1642.00 (浮盈 +2.62%)")
print("  • 正在将 5 分钟健康分时流喂入 MiMo-V2.5-Pro 进行视界研判...")
res2 = engine.evaluate_5m_position_guardian(pos2, bars_healthy, cluster_ctx2)

print(f"  👉 MiMo 最终裁决: 【{res2['action']}】 (置信度: {res2['confidence']:.2f})")
print(f"  🧠 MiMo 盘面洞察: {res2['micro_diagnosis']}")
if res2.get('new_stop_price'):
    print(f"  🛡️ 移动止损新价位: ${res2['new_stop_price']:.2f}")

print("\n" + "=" * 115)
