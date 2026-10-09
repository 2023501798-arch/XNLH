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
    from backtest.presets import BREAKOUT_V20, PARAM_HASH
    engine = SLTPEngine(**BREAKOUT_V20)
"""

# dual_mode_1h v2.0 — SLTPEngine 构造参数 (与 trading/strategy_config.py v2.0 对齐)
BREAKOUT_V20 = dict(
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

# 信号层冻结参数 (build_breakout_opening_signal 的 kwargs)
# enable_sweep=False: Mode A 插针洗盘已退役。HL 基线实测 (2026-09-15):
#   含 Mode A 138 笔 / +21.21% / MDD -8.62% / PF 1.53 / WR 51.4%
#   纯 Mode B  76 笔 / +20.09% / MDD -5.73% / PF 1.99 / WR 57.9%
#   即 62 笔插针单只换来 ~1.1pp 收益, 却让回撤恶化 2.9pp。
# 保留槽位是为了让参数指纹能区分"含 Mode A"与"纯 Mode B"两种历史口径。
BREAKOUT_V20_SIGNAL = dict(
    hold_hours=3,
    wick_threshold=0.38,
    body_threshold=0.55,
    enable_sweep=False,
)

def build_param_hash(engine=None, signal=None):
    """Versioned provenance of all parameters, including TP/BE/fees.

    Old ledger stamps remain untouched; new records use this fingerprint.
    """
    import hashlib
    import json

    e = BREAKOUT_V20 if engine is None else engine
    s = BREAKOUT_V20_SIGNAL if signal is None else signal
    payload = json.dumps({'engine': e, 'signal': s}, sort_keys=True,
                         separators=(',', ':'), allow_nan=False)
    digest = hashlib.sha256(payload.encode('utf-8')).hexdigest()[:12]
    # T-52 后续: 指纹格式串必须覆盖 enable_sweep 槽位, 否则"含 Mode A"的历史账本
    # 与"纯 Mode B"的新账本会得到逐字符相同的指纹, 溯源链断裂。
    # .get() 兜底保证旧格式 signal dict 调用方仍可生成指纹。
    return (f"mb1h_h{s['hold_hours']:g}_w{s['wick_threshold'] * 100:g}"
            f"_b{s['body_threshold'] * 100:g}_sl{e['fixed_sl'] * 100:g}"
            f"_ts{e['trailing_sl'] * 1000:g}_tp{e['take_profit'] * 100:g}"
            f"_{e['leverage']:g}x_rb{int(e['reentry_block'])}"
            f"_sw{int(s.get('enable_sweep', False))}_{digest}")


PARAM_HASH = build_param_hash()

# C-09 / L-02 跨端参数统合: 与 Rust 生产引擎 config.rs::EXPECTED_PARAM_HASH 逐位同源
EXPECTED_REAL_PARAM_HASH = (
    "bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85"
)


def calculate_real_params_hash(
    leverage: float = 2.0,
    weight_per_asset: float = 0.20,
    max_positions: int = 5,
    fixed_sl: float = 0.03,
    be_threshold: float = 0.015,
    be_buffer: float = 0.002,
    trailing_sl: float = 0.015,
    take_profit: float = 0.08,
    max_hold_hours: int = 3,
    enable_sweep: bool = False,
    fee_taker: float = 0.000086,
    max_drawdown_limit: float = 0.10,
    daily_loss_limit: float = 0.05,
    consecutive_loss_limit: int = 6,
    cooldown_hours: int = 12,
) -> str:
    """与 Rust 生产引擎 bins/xnlh-real/src/config.rs::calculate_params_hash 逐字节同源的 15 字段 SHA256 签名。

    L2 规范: 保证回测与实盘参数签名算法统合，可相互自证。
    """
    import hashlib

    sweep_str = "true" if enable_sweep else "false"
    s = (
        f"lev={leverage:.2f};w={weight_per_asset:.2f};max_p={max_positions};"
        f"sl={fixed_sl:.4f};be_th={be_threshold:.4f};be_buf={be_buffer:.4f};"
        f"trail={trailing_sl:.4f};tp={take_profit:.4f};hold={max_hold_hours};"
        f"sweep={sweep_str};fee={fee_taker:.6f};mdd={max_drawdown_limit:.2f};"
        f"daily={daily_loss_limit:.2f};consec={consecutive_loss_limit};cooldown={cooldown_hours}"
    )
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


REAL_PARAM_HASH = calculate_real_params_hash(
    leverage=BREAKOUT_V20["leverage"],
    weight_per_asset=0.20,
    max_positions=5,
    fixed_sl=BREAKOUT_V20["fixed_sl"],
    be_threshold=BREAKOUT_V20["be_threshold"],
    be_buffer=BREAKOUT_V20["be_buffer"],
    trailing_sl=BREAKOUT_V20["trailing_sl"],
    take_profit=BREAKOUT_V20["take_profit"],
    max_hold_hours=BREAKOUT_V20["max_hold"],
    enable_sweep=BREAKOUT_V20_SIGNAL["enable_sweep"],
    fee_taker=0.000086,
    max_drawdown_limit=0.10,
    daily_loss_limit=0.05,
    consecutive_loss_limit=6,
    cooldown_hours=12,
)


def assert_real_params_hash() -> None:
    """L2 运行时断言: 回测与实盘 15 字段 SHA256 签名必须严格等于 EXPECTED_REAL_PARAM_HASH。"""
    actual = REAL_PARAM_HASH
    if actual != EXPECTED_REAL_PARAM_HASH:
        raise ValueError(
            f"回测参数签名漂移 (L2 fail-closed)!\n"
            f"  期望: {EXPECTED_REAL_PARAM_HASH}\n"
            f"  实际: {actual}\n"
            f"  若为有意改动，请同步更新 Rust config.rs 与 presets.py 中的 EXPECTED_REAL_PARAM_HASH。"
        )

