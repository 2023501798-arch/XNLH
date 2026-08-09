"""
BTC Trend Strategy 配置

参数来源：hardening.py Sprint Hardening 1
所有参数经过 Walk-Forward OOS 验证。
"""

# === 均线参数 ===
MA_FAST = 20           # 快线周期
MA_SLOW = 100          # 慢线周期
DAILY_MA = 200         # 日线趋势过滤（200 bars on 4H ≈ 33天）

# === ATR 止损 ===
ATR_PERIOD = 14        # ATR 计算周期
ATR_MULT = 3.0         # ATR 止损倍数

# === MA 斜率过滤 ===
SLOPE_LOOKBACK = 10    # 斜率计算回看周期
SLOPE_MIN = 0.0        # 最小斜率（>0 表示上升趋势）

# === 出场模式 ===
# hardening.py 原始逻辑：只用 MA100 出场，不用 ATR trailing
# ATR trailing 是可选增强（来自 btc_system.py）
# 默认关闭以匹配 hardening.py 行为
USE_ATR_TRAILING = False

# === 成交模型 ===
# 入场价 = 下一根 K 线开盘价（避免未来函数）
# 这是 hardening.py 的关键修复
ENTRY_NEXT_BAR = True
