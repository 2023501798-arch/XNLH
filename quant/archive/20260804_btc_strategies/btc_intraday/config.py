"""
BTC Intraday 15m 策略配置

参数设计原则：
- 15m 是执行器，不是预测器
- 所有参数经过回测验证
- 与 4H btc_trend 共用 engine.py
"""

# === 均线参数 (15m) ===
EMA_FAST = 20           # 快线周期
EMA_SLOW = 60           # 慢线周期

# === ATR 参数 ===
ATR_PERIOD = 14         # ATR 计算周期
ATR_MULT_SL = 2.0       # ATR 止损倍数 (15m 用较小倍数)
ATR_MULT_TP = 3.0       # ATR 止盈倍数

# === 入场条件 ===
# A. EMA20 回踩
PULLBACK_THRESHOLD = 0.002  # 回踩阈值 (0.2% = 接近 EMA20)
PULLBACK_WICK_RATIO = 0.6   # 下影线比例 (止跌 K 确认)

# B. 突破回测
BREAKOUT_LOOKBACK = 20      # 前高/前低回看周期
RETEST_TOLERANCE = 0.001    # 回测容忍度 (0.1%)

# C. ATR 压缩扩张
ATR_COMPRESSION_PERIOD = 20  # ATR 压缩判断周期
ATR_COMPRESSION_RATIO = 0.7  # ATR 低于均值的比例 (70%)
ATR_EXPANSION_RATIO = 1.2    # ATR 扩张比例 (120%)

# === 禁止交易条件 ===
ATR_MIN_THRESHOLD = 0.005    # ATR 最低阈值 (0.5% of price)
EMA_CONVERGENCE_RATIO = 0.002  # EMA 收敛阈值 (0.2%)
WHIPSAW_COUNT_LIMIT = 3      # 连续假突破次数限制

# === 出场条件 ===
EXIT_EMA_BARS = 3            # 连续 N 根 K 线跌破 EMA60
MOMENTUM_DECAY_BARS = 5      # 动量衰减判断周期

# === 状态机 ===
STATE_IDLE = 0          # 空闲
STATE_ARMED = 1         # 等待入场条件
STATE_TRIGGERED = 2     # 已触发入场
STATE_IN_POSITION = 3   # 持仓中
