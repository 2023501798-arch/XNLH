"""
冻结参数预设 — 回测侧唯一事实源
================================
v3.0 (5D_Macro_Sector_Swing) 冻结参数 (2026-08-19 终审)。
v2.0 (dual_mode_1h) 参数保留用于历史对照。

铁律:
  1. 改这里 = 改回测口径。必须同步 trading/strategy_config.py (实盘侧) 并重跑
     验证 + shadow 全流程。
  2. 历史教训: 同一组参数曾在 4 个文件重复定义, TP 0.99→0.15 时只改了 2 处
     (2026-08-16 P0 修复)。此后所有回测脚本从这里 import, 不再各自定义。
  3. 本模块零依赖 (不 import trading.*) — 回测层与实盘基础设施保持解耦。

用法:
    # v3.0 5D 波段
    from backtest.presets import SWING_V30, SWING_V30_SIGNAL, PARAM_HASH_V30
    engine = SLTPEngine(**SWING_V30)

    # v2.0 历史对照
    from backtest.presets import DUAL_MODE_V20, DUAL_MODE_V20_SIGNAL, PARAM_HASH
    engine = SLTPEngine(**DUAL_MODE_V20)
"""

# =====================================================================
# v3.0 — 5D_Macro_Sector_Swing (冻结 2026-08-19)
# =====================================================================
# SLTPEngine 构造参数 (与 trading/strategy_config.py v3.0 对齐)
SWING_V30 = dict(
    fixed_sl=0.05,            # 硬止损 5% (5D 波段宽止损, 非 3% 日内)
    trailing_sl=0.035,        # 移动止损 3.5% (核心锁盈收割机)
    take_profit=0.50,         # 硬止盈 50% (保险丝, 极少触发)
    pos_size=1.0,             # 单标的满仓名义 (组合权重在信号/组合层处理)
    leverage=1.0,             # 1.0x 纯现货无杠杆 (零借贷成本)
    fee_taker=0.0007,         # 市价单 taker 0.07%
    fee_maker=0.0002,         # TP 挂单 maker 0.02%
    slippage=0.0003,          # 单边滑点 0.03%
    stop_slippage_mult=3.0,   # 止损腿滑点放大 (STOP_MARKET 劣价成交)
    funding_rate_per_8h=0.0,  # 现货无资金费
    max_hold=5,               # 超时 5 bar (= 5D @ bar_hours=24, 日线级别)
    bar_hours=24.0,           # 日线 K 线 (5D 波段用日线)
    bars_per_year=252,        # 交易日
    reentry_block=True,       # 日桶去重 (每标的每日一笔)
)

# 信号层冻结参数 (build_5d_swing_signal 的 kwargs)
SWING_V30_SIGNAL = dict(
    hold_days=5,
    trailing_sl=0.035,
)

# 防接盘执行器参数 (AntiTrapExecutionFilter)
SWING_V30_GAP_FILTER = [0.005, 0.030]  # [直接入场上限 0.5%, 取消下限 3.0%]

# 仓位配置参数 (PositionSizer)
SWING_V30_ALLOCATION = dict(
    mode='aggressive_stepped',
    weights=[0.40, 0.30, 0.20, 0.05, 0.05],  # Top1-5 激进阶梯满仓
    cash_reserve=0.0,
    max_positions=5,
    max_sector_exposure=0.40,
    leverage=1.0,
)

# 参数指纹 — shadow 账本用它校验回放参数与冻结版本一致
PARAM_HASH_V30 = '5dsw_h5_ts35_sl5_tp50_1x_rb1'

# =====================================================================
# v2.0 — dual_mode_1h (历史对照, 冻结 2026-08-15)
# =====================================================================
DUAL_MODE_V20 = dict(
    fixed_sl=0.03,            # 硬止损 3% (动态 SL=极值±0.3% 优先, 由信号函数提供)
    trailing_sl=0.015,        # 移动止损 1.5% (峰值仅 bar 闭合时更新)
    take_profit=0.15,         # 硬止盈 15% (保险丝; TP=99% 口径的历史回测中从未触发)
    pos_size=1.0,             # 单标的满仓名义 (组合权重在信号/组合层处理)
    leverage=2.0,             # 账户杠杆
    fee_taker=0.0005,         # 市价单 taker 0.05%
    fee_maker=0.0002,         # TP 挂单 maker 0.02%
    slippage=0.0003,          # 单边滑点 0.03%
    stop_slippage_mult=3.0,   # 止损腿滑点放大 (STOP_MARKET 劣价成交)
    funding_rate_per_8h=0.0001,  # 资金费保守假设 0.01%/8h
    max_hold=3,               # 超时 3 bar (= 3h @ bar_hours=1)
    bar_hours=1.0,            # 1H K线
    bars_per_year=8760,
    reentry_block=True,       # 日桶去重 (每标的每日一笔, 与实盘 DB 去重语义一致)
)

# 信号层冻结参数 (build_dual_mode_opening_signal 的 kwargs)
DUAL_MODE_V20_SIGNAL = dict(
    hold_hours=3,
    wick_threshold=0.38,
    body_threshold=0.55,
)

# 参数指纹 — v2.0 shadow 账本用它校验回放参数与冻结版本一致
PARAM_HASH = 'dm1h_h3_w38_b55_sl3_ts15_2x_rb1'
