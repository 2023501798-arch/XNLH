#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Parameter Audit — 运行时白盒参数一致性审计脚本 (T-14)
=====================================================
背景: 历史曾发生因各层构造入参分散默认值且缺乏断言，导致 RiskController 默认
     max_positions=2 覆盖了 strategy_config 中的 5，引发实盘并发信号丢弃。
功能:
  1. 实例化 RiskController (无实参) 断言生产风控默认值与配置 100% 对齐
  2. 实例化 TradingEngine (shadow 模式) 断言各子系统动态注入与组合管理上限同步
  3. 审计 strategy_config.CURRENT_VERSION 冻结参数完整性
  4. 审计 backtest.presets.BREAKOUT_V20 回测冻结参数完整性
  5. 严格断言实盘侧与回测侧对应参数逐比特全等 (Cross-Domain Parity)
  6. 挂入 quant/scripts/code_check.py 门禁，任何漂移一票否决阻止上线

用法:
  python quant/scripts/param_audit.py
"""

import sys
import os
from pathlib import Path
from typing import List, Tuple

# 强制 UTF-8 输出
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 路径对齐
_HERE = Path(__file__).resolve().parent
_QUANT_DIR = _HERE.parent
_PROJECT_DIR = _QUANT_DIR.parent

for p in [str(_QUANT_DIR), str(_PROJECT_DIR)]:
    if p not in sys.path:
        sys.path.insert(0, p)

AUDIT_RESULTS: List[Tuple[str, bool, str]] = []


def record(check_name: str, passed: bool, detail: str = ""):
    AUDIT_RESULTS.append((check_name, passed, detail))
    flag = "PASS ✅" if passed else "FAIL ❌"
    print(f"  [{flag}] {check_name:<40} {detail}")


def _audit_rust_config():
    """解析 Rust 生产引擎 bins/xnlh-real/src/config.rs 的常量并逐项断言。

    T-75: 该二进制此前不在任何自动门禁内 —— 改其中任意风控/信号常量
    (SL/TP/BE/持仓上限/熔断线) 十道门禁全绿照过。本项目已出过两次参数漂移
    事故 (T-14 max_positions、T-65 pos_size/slippage/funding 内联)。
    """
    import re

    root = Path(__file__).resolve().parents[2]
    cfg = root / "quant-rs" / "bins" / "xnlh-real" / "src" / "config.rs"
    if not cfg.exists():
        record("RUST_CFG_PRESENT", False, f"未找到 {cfg}")
        return

    src = cfg.read_text(encoding="utf-8", errors="replace")
    generated = cfg.with_name("strategy_profiles_generated.rs")
    if not generated.is_file():
        record("RUST_CFG_PRESENT", False, f"缺少派生常量 {generated}")
        return
    const_source = src + "\n" + generated.read_text(encoding="utf-8")
    consts = {}
    for name, ty, val in re.findall(r"pub const (\w+)\s*:\s*(\w+)\s*=\s*([^;]+);", const_source):
        v = val.strip()
        try:
            if ty in ("f64", "f32"):
                consts[name] = float(v)
            elif ty[0] in "ui":
                consts[name] = int(float(v))
            elif ty == "bool":
                consts[name] = (v == "true")
        except ValueError:
            pass
    record("RUST_CFG_PRESENT", True, f"解析到 {len(consts)} 个常量")

    from backtest.presets import BREAKOUT_V20, BREAKOUT_V20_SIGNAL

    # (常量名, 期望值, 说明)。费率不取 BREAKOUT_V20 —— 那是币安残留,
    # 实际生效的是 rolling_engine.py 覆盖的 HL 费率。
    checks = [
        ("FIXED_SL", BREAKOUT_V20["fixed_sl"], "硬止损"),
        ("BE_THRESHOLD", BREAKOUT_V20["be_threshold"], "保本启动"),
        ("BE_BUFFER", BREAKOUT_V20["be_buffer"], "保本缓冲"),
        ("TRAILING_SL", BREAKOUT_V20["trailing_sl"], "移动止损"),
        ("TAKE_PROFIT", BREAKOUT_V20["take_profit"], "硬止盈"),
        ("MAX_HOLD_HOURS", BREAKOUT_V20["max_hold"], "超时 bar"),
        ("LEVERAGE", BREAKOUT_V20["leverage"], "杠杆"),
        ("WICK_THRESHOLD", BREAKOUT_V20_SIGNAL["wick_threshold"], "影线阈值"),
        ("BODY_THRESHOLD", BREAKOUT_V20_SIGNAL["body_threshold"], "实体阈值"),
        ("FEE_TAKER", 0.000086, "HL taker 费率"),
        ("FEE_MAKER", 0.000029, "HL maker 费率"),
    ]
    for name, expect, desc in checks:
        if name not in consts:
            record(f"RUST_CFG_{name}", False, f"config.rs 缺少 {name}")
            continue
        got = consts[name]
        ok = (got == expect) if isinstance(expect, int) else abs(got - expect) < 1e-9
        record(f"RUST_CFG_{name}", ok, f"{desc}: rust={got} == expect={expect}")

    # R2: 仓位与熔断类常量。Python 冻结层不跑实盘, 这些没有逐项孪生可对 ——
    # 权威值取自现行风控体系的成文决策 (DECISIONS.md:443 熔断6笔/MDD 10%/日亏5%,
    # R-10 的 12h 冷却) 与 Python 参考实现 (risk.py:22 max_positions=5 /
    # hl/broker.py:689 T-23 触发单滑点 2%)、presets.BREAKOUT_V20_SIGNAL['enable_sweep']。
    # 改这些值必须同步改本门禁 + 文档, 门禁红就是逼一次显式确认 ——
    # 本项目两次参数漂移事故 (T-14 max_positions / T-65 内联) 都发生在无人看守处。
    extra_checks = [
        ("MAX_POSITIONS", 5, "最大并发持仓 (risk.py:22 默认)"),
        ("MAX_DRAWDOWN_LIMIT", 0.10, "熔断 MDD (DECISIONS.md:443)"),
        ("DAILY_LOSS_LIMIT", 0.05, "日亏熔断 (DECISIONS.md:443 / risk.py:22)"),
        ("CONSECUTIVE_LOSS_LIMIT", 6, "连亏熔断笔数 (DECISIONS.md:443)"),
        ("COOLDOWN_HOURS", 12, "熔断冷却小时 (DECISIONS.md R-10)"),
        ("SL_SLIPPAGE_RATE", 0.02, "触发单滑点上限 (hl/broker.py:689 T-23)"),
        ("ENABLE_SWEEP", False, "插针模式开关 (BREAKOUT_V20_SIGNAL['enable_sweep'])"),
        ("ORPHAN_CONFIRM_ROUNDS", 2, "孤儿单确认轮数 (config.rs:30 注释: 防抖动误撤)"),
    ]
    for name, expect, desc in extra_checks:
        if name not in consts:
            record(f"RUST_CFG_{name}", False, f"config.rs 缺少 {name}")
            continue
        got = consts[name]
        ok = (got == expect) if isinstance(expect, int) else abs(got - expect) < 1e-9
        record(f"RUST_CFG_{name}", ok, f"{desc}: rust={got} == expect={expect}")

    # WEIGHT_PER_ASSET: Top5 等权不变量 = 1/MAX_POSITIONS (无 Python 孪生, 按不变量断言)
    if "WEIGHT_PER_ASSET" in consts and "MAX_POSITIONS" in consts:
        expect_w = 1.0 / consts["MAX_POSITIONS"]
        got_w = consts["WEIGHT_PER_ASSET"]
        ok_w = abs(got_w - expect_w) < 1e-9
        record("RUST_CFG_WEIGHT_PER_ASSET", ok_w,
               f"单标的权重: rust={got_w} == 1/MAX_POSITIONS={expect_w}")
    else:
        record("RUST_CFG_WEIGHT_PER_ASSET", False, "config.rs 缺少 WEIGHT_PER_ASSET/MAX_POSITIONS")

    # 常量总数护栏: 新增常量必须在这里显式登记, 否则门禁红 (防再出现无人看守的常量)
    expected_total = 20
    if len(consts) != expected_total:
        record("RUST_CFG_COUNT", False,
               f"config.rs 常量数 {len(consts)} != 预期 {expected_total}: 新增常量请在 param_audit 登记")
    else:
        record("RUST_CFG_COUNT", True, f"常量数 {len(consts)} 与门禁登记一致")

    # L2: 回测与实盘 15 字段 SHA256 签名统合审计
    from backtest.presets import (
        EXPECTED_REAL_PARAM_HASH,
        REAL_PARAM_HASH,
    )
    rust_hash_match = re.search(r'pub const EXPECTED_PARAM_HASH\s*:\s*&str\s*=\s*"([^"]+)";', src)
    if rust_hash_match:
        rust_expected_hash = rust_hash_match.group(1).strip()
        ok_rust_py_expected = (rust_expected_hash == EXPECTED_REAL_PARAM_HASH)
        record("PARITY_RUST_EXPECTED_PARAM_HASH", ok_rust_py_expected,
               f"Rust EXPECTED_PARAM_HASH ({rust_expected_hash}) == Python ({EXPECTED_REAL_PARAM_HASH})")
        ok_real_calc = (REAL_PARAM_HASH == rust_expected_hash)
        record("PARITY_REAL_PARAM_SHA256", ok_real_calc,
               f"Python REAL_PARAM_HASH ({REAL_PARAM_HASH}) == Rust ({rust_expected_hash})")
    else:
        record("PARITY_RUST_EXPECTED_PARAM_HASH", False, "未在 config.rs 解析到 EXPECTED_PARAM_HASH")


def run_audit() -> bool:
    print("=" * 78)
    print("  🔍 XNLH 运行时白盒参数一致性审计 (Parameter Whitebox Audit)")
    print("=" * 78)

    all_passed = True

    # 1. 导入权威事实源
    try:
        from trading.strategy_config import CURRENT_VERSION
        from backtest.presets import BREAKOUT_V20, BREAKOUT_V20_SIGNAL
        record("IMPORT_AUTHORITATIVE_PRESETS", True, "strategy_config ↔ presets 模块导入成功")
    except Exception as e:
        record("IMPORT_AUTHORITATIVE_PRESETS", False, f"导入异常: {e}")
        return False

    # 2. 审计 RiskController 默认构造 (无参实例化)
    try:
        from trading.risk import RiskController
        ctrl = RiskController()

        ok_max_pos = ctrl.max_positions == 5
        record("RISK_CTRL_DEFAULT_MAX_POS", ok_max_pos, f"max_positions={ctrl.max_positions} (期望: 5)")

        ok_sl = abs(ctrl.default_sl - 0.03) < 1e-6
        record("RISK_CTRL_DEFAULT_SL", ok_sl, f"default_sl={ctrl.default_sl} (期望: 0.03)")

        ok_trailing = abs(ctrl.default_trailing - 0.015) < 1e-6
        record("RISK_CTRL_DEFAULT_TRAILING", ok_trailing, f"default_trailing={ctrl.default_trailing} (期望: 0.015)")

        ok_be_thresh = abs(ctrl.default_be_threshold - 0.015) < 1e-6
        record("RISK_CTRL_DEFAULT_BE_THRESH", ok_be_thresh, f"default_be_threshold={ctrl.default_be_threshold} (期望: 0.015)")

        ok_be_buffer = abs(ctrl.default_be_buffer - 0.002) < 1e-6
        record("RISK_CTRL_DEFAULT_BE_BUFFER", ok_be_buffer, f"default_be_buffer={ctrl.default_be_buffer} (期望: 0.002)")

        ok_timeout = ctrl.default_timeout == 3
        record("RISK_CTRL_DEFAULT_TIMEOUT", ok_timeout, f"default_timeout={ctrl.default_timeout} (期望: 3)")

        ok_pm_sync = ctrl.portfolio_manager.max_concurrent_positions == 5
        record("RISK_CTRL_PM_MAX_POS_SYNC", ok_pm_sync, f"pm.max_concurrent_positions={ctrl.portfolio_manager.max_concurrent_positions} (期望: 5)")
    except Exception as e:
        record("RISK_CONTROLLER_AUDIT", False, f"RiskController 实例化异常: {e}")

    # 3. 审计 TradingEngine 运行时参数动态注入
    try:
        from trading.engine import TradingEngine
        engine = TradingEngine(mode="shadow")

        ok_eng_max_pos = engine.risk.max_positions == 5
        record("ENGINE_INJECT_RISK_MAX_POS", ok_eng_max_pos, f"engine.risk.max_positions={engine.risk.max_positions} (期望: 5)")

        ok_eng_pm_sync = engine.risk.portfolio_manager.max_concurrent_positions == 5
        record("ENGINE_INJECT_PM_MAX_POS", ok_eng_pm_sync, f"engine.pm.max_concurrent_positions={engine.risk.portfolio_manager.max_concurrent_positions} (期望: 5)")

        ok_eng_sl = abs(engine.risk.default_sl - 0.03) < 1e-6
        record("ENGINE_INJECT_RISK_SL", ok_eng_sl, f"engine.risk.default_sl={engine.risk.default_sl} (期望: 0.03)")

        ok_eng_tp = abs(engine.risk.default_tp - 0.08) < 1e-6
        record("ENGINE_INJECT_RISK_TP", ok_eng_tp, f"engine.risk.default_tp={engine.risk.default_tp} (期望: 0.08)")


        ok_eng_trailing = abs(engine.risk.default_trailing - 0.015) < 1e-6
        record("ENGINE_INJECT_RISK_TRAILING", ok_eng_trailing, f"engine.risk.default_trailing={engine.risk.default_trailing} (期望: 0.015)")

        ok_eng_be_thresh = abs(engine.risk.default_be_threshold - 0.015) < 1e-6
        record("ENGINE_INJECT_RISK_BE_THRESH", ok_eng_be_thresh, f"engine.risk.default_be_threshold={engine.risk.default_be_threshold} (期望: 0.015)")

        ok_eng_alpha_hold = engine.alpha.hold_hours == 3
        record("ENGINE_INJECT_ALPHA_HOLD", ok_eng_alpha_hold, f"engine.alpha.hold_hours={engine.alpha.hold_hours} (期望: 3)")

        ok_eng_alpha_wick = abs(engine.alpha.wick_threshold - 0.38) < 1e-6
        record("ENGINE_INJECT_ALPHA_WICK", ok_eng_alpha_wick, f"engine.alpha.wick_threshold={engine.alpha.wick_threshold} (期望: 0.38)")

        ok_eng_alpha_body = abs(engine.alpha.body_threshold - 0.55) < 1e-6
        record("ENGINE_INJECT_ALPHA_BODY", ok_eng_alpha_body, f"engine.alpha.body_threshold={engine.alpha.body_threshold} (期望: 0.55)")

        ok_eng_alpha_sweep = engine.alpha.enable_sweep is False
        record("ENGINE_INJECT_ALPHA_SWEEP", ok_eng_alpha_sweep, f"engine.alpha.enable_sweep={engine.alpha.enable_sweep} (期望: False, Mode A 已退役)")
    except Exception as e:
        record("TRADING_ENGINE_AUDIT", False, f"TradingEngine 实例化异常: {e}")

    # 4. 跨端事实源严格对齐 (strategy_config vs presets)
    rp = CURRENT_VERSION.risk_params
    fp = CURRENT_VERSION.factor_params

    parity_sl = abs(rp["fixed_sl"] - BREAKOUT_V20["fixed_sl"]) < 1e-6
    record("PARITY_FIXED_SL", parity_sl, f"real={rp['fixed_sl']} == bt={BREAKOUT_V20['fixed_sl']}")

    parity_trailing = abs(rp["trailing_sl"] - BREAKOUT_V20["trailing_sl"]) < 1e-6
    record("PARITY_TRAILING_SL", parity_trailing, f"real={rp['trailing_sl']} == bt={BREAKOUT_V20['trailing_sl']}")

    parity_be_thresh = abs(rp["be_threshold"] - BREAKOUT_V20["be_threshold"]) < 1e-6
    record("PARITY_BE_THRESHOLD", parity_be_thresh, f"real={rp['be_threshold']} == bt={BREAKOUT_V20['be_threshold']}")

    parity_be_buffer = abs(rp["be_buffer"] - BREAKOUT_V20["be_buffer"]) < 1e-6
    record("PARITY_BE_BUFFER", parity_be_buffer, f"real={rp['be_buffer']} == bt={BREAKOUT_V20['be_buffer']}")

    parity_tp = abs(rp["take_profit"] - BREAKOUT_V20["take_profit"]) < 1e-6
    record("PARITY_TAKE_PROFIT", parity_tp, f"real={rp['take_profit']} == bt={BREAKOUT_V20['take_profit']}")

    parity_timeout = rp["max_hold_hours"] == BREAKOUT_V20["max_hold"]
    record("PARITY_TIMEOUT_HOURS", parity_timeout, f"real={rp['max_hold_hours']} == bt={BREAKOUT_V20['max_hold']}")

    parity_hold = fp["hold_hours"] == BREAKOUT_V20_SIGNAL["hold_hours"]
    record("PARITY_SIGNAL_HOLD", parity_hold, f"real={fp['hold_hours']} == bt={BREAKOUT_V20_SIGNAL['hold_hours']}")

    parity_wick = abs(fp["wick_threshold"] - BREAKOUT_V20_SIGNAL["wick_threshold"]) < 1e-6
    record("PARITY_SIGNAL_WICK", parity_wick, f"real={fp['wick_threshold']} == bt={BREAKOUT_V20_SIGNAL['wick_threshold']}")

    parity_body = abs(fp["body_threshold"] - BREAKOUT_V20_SIGNAL["body_threshold"]) < 1e-6
    record("PARITY_SIGNAL_BODY", parity_body, f"real={fp['body_threshold']} == bt={BREAKOUT_V20_SIGNAL['body_threshold']}")

    # Mode A 开关跨端对齐 (实盘 factor_params vs 回测 presets): 必须同时为 False,
    # 否则实盘跑纯 Mode B 而回测含 Mode A (或反之), 物理同源立即断裂。
    parity_sweep = bool(fp.get("enable_sweep", False)) == bool(BREAKOUT_V20_SIGNAL.get("enable_sweep", False))
    record("PARITY_SIGNAL_SWEEP", parity_sweep,
           f"real={fp.get('enable_sweep', False)} == bt={BREAKOUT_V20_SIGNAL.get('enable_sweep', False)} (Mode A 开关)")

    # 5. Rust 生产引擎常量 vs 回测预设 (T-75)
    #    bins/xnlh-real/src/config.rs 此前**不在任何门禁内** —— 改其中任意风控/信号
    #    常量 (SL/TP/BE/持仓上限/熔断线) 十道门禁全绿照过。本项目已出过两次
    #    参数漂移事故 (T-14 max_positions、T-65 pos_size/slippage/funding 内联)。
    #    注意: BREAKOUT_V20 的 fee_taker/slippage 仍是币安残留值, 实际生效的
    #    是 rolling_engine.py 里覆盖的 HL 费率, 故费率单独按 HL 值断言。
    _audit_rust_config()

    # 汇总
    print("-" * 78)
    failed = [name for name, passed, _ in AUDIT_RESULTS if not passed]
    if failed:
        print(f"  ❌ 审计未通过: {len(failed)} 项失败: {failed}")
        return False
    print(f"  🎉 审计全部通过: {len(AUDIT_RESULTS)}/{len(AUDIT_RESULTS)} 项参数 100% 吻合！实盘与回测无断链。")
    print("=" * 78)
    return True


if __name__ == "__main__":
    success = run_audit()
    sys.exit(0 if success else 1)
