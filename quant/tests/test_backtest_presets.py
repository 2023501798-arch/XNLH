# -*- coding: utf-8 -*-
"""
回测冻结参数单一事实源守卫 (2026-08-16 架构迭代)
==================================================
P-1: presets 值与 v2.0 冻结口径逐字段钉死 (漂移即测试失败)
P-2: presets 零依赖 — 不 import trading.*, 回测层与实盘基础设施解耦
P-3: 活跃消费方不得再各自定义冻结参数 (历史教训: 4 处重复, TP 0.99→0.15 只改了 2 处)
P-4: 公共 API 从 backtest 包根可导入
"""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backtest.presets import BREAKOUT_V20, BREAKOUT_V20_SIGNAL, PARAM_HASH  # noqa: E402

def test_p1_frozen_values_pinned():
    assert BREAKOUT_V20 == dict(
        fixed_sl=0.03, trailing_sl=0.015, take_profit=0.08,
        be_threshold=0.015, be_buffer=0.002,


        pos_size=1.0, leverage=2.0,
        fee_taker=0.0005, fee_maker=0.0002,
        slippage=0.0003, stop_slippage_mult=3.0,
        funding_rate_per_8h=0.0001,
        max_hold=3, bar_hours=1.0, bars_per_year=8760,
        reentry_block=True), '引擎冻结参数被改动! 需重跑 108 组扫描 + shadow 全流程'
    assert BREAKOUT_V20_SIGNAL == dict(
        hold_hours=3, wick_threshold=0.38, body_threshold=0.55,
        enable_sweep=False), '信号冻结参数被改动!'
    # Mode A 退役后指纹必须带 _sw0 (含 Mode A 的历史账本为 _sw1, 两者不可混淆)
    assert PARAM_HASH.startswith('mb1h_h3_w38_b55_sl3_ts15_tp8_2x_rb1_sw0_')
    assert len(PARAM_HASH.rsplit('_', 1)[1]) == 12


def test_p2_presets_zero_dependency_on_trading():
    import ast
    src = (PROJECT_ROOT / 'backtest' / 'presets.py').read_text(encoding='utf-8')
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            for a in node.names:
                assert not a.name.startswith('trading'), f'presets 不得依赖 trading.{a.name}'
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or '').startswith('trading'), \
                f'presets 不得依赖 trading.{node.module}'


def test_p3_active_consumers_use_presets_not_local_dicts():
    # 候选 = **真实在跑的 presets 消费方**。
    candidates = [
        PROJECT_ROOT / 'scripts' / 'backtest_hl_baseline.py',
    ]
    consumers = [f for f in candidates if f.exists()]
    assert len(consumers) >= 1, '未找到预期的 presets 消费方文件'
    for f in consumers:
        src = f.read_text(encoding='utf-8')
        assert 'ENGINE_KW = dict(' not in src and 'FROZEN_ENGINE = dict(' not in src, \
            f'{f.name} 仍在本地定义冻结参数 — 必须从 backtest.presets 导入'
        assert 'backtest.presets' in src or 'backtest import' in src, \
            f'{f.name} 未引用 presets'


def test_p4_public_api_from_package_root():
    from backtest import (SLTPEngine, PortfolioBacktestEngine,  # noqa: F401
                          walk_forward, check_signal_causality,
                          BREAKOUT_V20 as _v, PARAM_HASH as _h)
    eng = SLTPEngine(**BREAKOUT_V20)
    assert eng.fixed_sl == 0.03 and eng.take_profit == 0.08


def test_p5_real_param_hash_parity():
    """L2: 回测与实盘 15 字段 SHA256 签名统合 (防漂移与相互自证)。"""
    from backtest.presets import (
        EXPECTED_REAL_PARAM_HASH,
        REAL_PARAM_HASH,
        calculate_real_params_hash,
        assert_real_params_hash,
    )

    # 1. 签名完全等于预期常量
    assert REAL_PARAM_HASH == EXPECTED_REAL_PARAM_HASH
    assert REAL_PARAM_HASH == "bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85"

    # 2. 正常断言不抛异常
    assert_real_params_hash()

    # 3. 任何参数微调必须导致哈希敏感变化 (反向测试)
    mutated = calculate_real_params_hash(fixed_sl=0.031)
    assert mutated != REAL_PARAM_HASH
    assert len(mutated) == 64

    # 4. package 根导出兼容性
    from backtest import REAL_PARAM_HASH as _rph, assert_real_params_hash as _arph  # noqa: F401
    assert _rph == REAL_PARAM_HASH


