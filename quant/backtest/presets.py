"""
冻结参数预设 — 共用契约的回测兼容入口
================================
v2.0 dual_mode_1h 冻结参数 (2026-08-15 终审, 108 组稳健性扫描确认平原中心)。

铁律:
  1. 改 contracts/strategy-profiles.rules.json = 改对应参数口径。必须同步 trading/strategy_config.py (实盘侧) 并重跑
     108 组扫描 + 交叉验证 + shadow 全流程。
  2. 历史教训: 同一组参数曾在 4 个文件重复定义, TP 0.99→0.15 时只改了 2 处
     (2026-08-16 P0 修复)。此后所有回测脚本从这里 import, 不再各自定义。
  3. 本模块仅依赖纯生成数据 (不 import trading.*) — 回测层与实盘基础设施保持解耦。

用法:
    from backtest.presets import BREAKOUT_V20, PARAM_HASH
    engine = SLTPEngine(**BREAKOUT_V20)
"""

# Author input lives in contracts; imports remain pure and preserve this public API.
from .strategy_profiles_generated import get_profile

_RESEARCH_PROFILE = get_profile('research_default')
_LIVE_PROFILE = get_profile('live_hl')
BREAKOUT_V20 = _RESEARCH_PROFILE['engine']
BREAKOUT_V20_SIGNAL = _RESEARCH_PROFILE['signal']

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
    leverage: float = _LIVE_PROFILE['leverage'],
    weight_per_asset: float = _LIVE_PROFILE['weight_per_asset'],
    max_positions: int = _LIVE_PROFILE['max_positions'],
    fixed_sl: float = _LIVE_PROFILE['fixed_sl'],
    be_threshold: float = _LIVE_PROFILE['be_threshold'],
    be_buffer: float = _LIVE_PROFILE['be_buffer'],
    trailing_sl: float = _LIVE_PROFILE['trailing_sl'],
    take_profit: float = _LIVE_PROFILE['take_profit'],
    max_hold_hours: int = _LIVE_PROFILE['max_hold_hours'],
    enable_sweep: bool = _LIVE_PROFILE['enable_sweep'],
    fee_taker: float = _LIVE_PROFILE['fee_taker'],
    max_drawdown_limit: float = _LIVE_PROFILE['max_drawdown_limit'],
    daily_loss_limit: float = _LIVE_PROFILE['daily_loss_limit'],
    consecutive_loss_limit: int = _LIVE_PROFILE['consecutive_loss_limit'],
    cooldown_hours: int = _LIVE_PROFILE['cooldown_hours'],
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


REAL_PARAM_HASH = calculate_real_params_hash()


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

