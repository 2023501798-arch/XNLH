"""
冻结参数预设 — 回测侧唯一事实源
================================
v2.0 dual_mode_1h 冻结参数 (2026-08-15 终审, 108 组稳健性扫描确认平原中心)。

铁律:
  1. 改这里 = 改回测口径。必须同步 trading/strategy_config.py (实盘侧) 并重跑
     108 组扫描 + 交叉验证 + shadow 全流程。
  2. 历史教训: 同一组参数曾在 4 个文件重复定义, TP 0.99→0.15 时只改了 2 处
     (2026-08-16 P0 修复)。此后所有回测脚本从这里 import, 不再各自定义。
  3. 本模块零依赖 (不 import trading.*) — 回测层与实盘基础设施保持解耦。

用法:
    from backtest.presets import DUAL_MODE_V20, PARAM_HASH
    engine = SLTPEngine(**DUAL_MODE_V20)
"""

# dual_mode_1h v2.0 — SLTPEngine 构造参数 (与 trading/strategy_config.py v2.0 对齐)
DUAL_MODE_V20 = dict(
    fixed_sl=0.03,            # 硬止损 3% (动态 SL=极值±0.3% 优先, 由信号函数提供)
    trailing_sl=0.015,        # 移动止损 1.5% (峰值仅 bar 闭合时更新)
    be_threshold=0.015,       # 三段式保本启动门槛 (最高浮盈 >= 1.5% 启动保本锁)
    be_buffer=0.002,          # 保本缓冲点位 (+0.2% 覆盖手续费与滑点)
    take_profit=0.08,         # 硬止盈 8% (保险丝; 与 trading/strategy_config.py v2.0 对齐)
    pos_size=1.0,             # 单标的满仓名义 (组合权重在信号/组合层处理)
    leverage=2.0,             # 账户杠杆
    fee_taker=0.0005,         # 市价单 taker 0.05%
    fee_maker=0.0002,         # TP 挂单 maker 0.02%
    slippage=0.0003,          # 单边滑点 0.03%
    stop_slippage_mult=3.0,   # 止损腿滑点放大 (STOP_MARKET 劣价成交)
    funding_rate_per_8h=0.0001,  # 资金费保守假设 0.01%/8h
    # max_hold_hours 未传 → 代码走 else 分支: self.max_hold = max_hold = 3
    # (max_hold_hours > 0 时会覆盖 max_hold; 此处不传 max_hold_hours 是故意的,
    #  因为 max_hold=3 + bar_hours=1.0 已正确表达 "3 bar = 3h")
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

# 参数指纹 — shadow 账本用它校验回放参数与冻结版本一致
PARAM_HASH = 'dm1h_h3_w38_b55_sl3_ts15_2x_rb1'
