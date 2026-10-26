"""
Rust PyO3 算力加速模块: 广度门禁回测拦截验证
============================================
验证开启 breadth_gate=True 时的行为断言：阻止新开仓、交易样本减少、拦截期收益归零。
"""

import os
import pytest
from pathlib import Path
from quant.core.rust_accel import (
    is_rust_available,
    run_rust_rolling_backtest,
)


def _real_alpha_db():
    """真实 alpha_os.db 路径 —— 刻意不读 XNLH_DATA_DIR: conftest 会将其指向
    临时隔离目录 (防测试写副作用), 而本测试需要真实历史数据。
    若配置了 XNLH_SHM_DATA_DIR 内存镜像，优先使用内存镜像以避免磁盘 I/O 争用。
    按仓库布局探测 (根 data/ 优先), 0 字节桩库不视为有效; 全无返回 None。"""
    shm_dir = os.environ.get('XNLH_SHM_DATA_DIR')
    if shm_dir:
        p = Path(shm_dir) / 'alpha_os.db'
        try:
            if p.exists() and p.stat().st_size > 1024:
                return p
        except OSError:
            pass
    root = Path(__file__).resolve().parents[2]
    for p in (root / 'data' / 'alpha_os.db', root / 'quant' / 'data' / 'alpha_os.db'):
        if p.exists() and p.stat().st_size > 1024:
            return p
    return None


def test_rust_rolling_backtest_breadth_gate():
    """门禁阻止新开仓，记录决策原因；收益高低不属于门禁行为契约。"""
    if not is_rust_available():
        pytest.skip("quant_rs 模块不可用")

    _db = _real_alpha_db()
    db_path = str(_db) if _db else None
    pools_path = str(Path(__file__).resolve().parents[1] / 'data' / 'universe_rolling_v2.json')

    if db_path is None or not os.path.exists(pools_path):
        pytest.skip("数据文件不存在 (alpha_os.db 或池子快照)")

    common = dict(db_path=db_path, pools_json_path=pools_path, pool_size=5,
                  days=14, capital=500.0, mode="benchmark")
    no_gate = run_rust_rolling_backtest(breadth_gate=False, **common)
    gated = run_rust_rolling_backtest(breadth_gate=True, **common)

    # 1. 门禁开 → 拦截部分交易 (样本严格减少)
    assert gated["total_trades"] < no_gate["total_trades"], '门禁应拦截部分交易'

    # 2. 行为断言: 逐期核对 — 被门禁拦截的周期 (如急坠周或预热不足周) 交易数严格为 0
    gated_periods = {p['eval_date'].strftime('%Y-%m-%d'): p for p in gated['periods']}
    no_gate_periods = {p['eval_date'].strftime('%Y-%m-%d'): p for p in no_gate['periods']}

    intercepted_count = 0
    for dt_str, gp in gated_periods.items():
        np = no_gate_periods.get(dt_str)
        if np is not None and np['n_assets'] > 0:
            if gp['n_assets'] == 0:
                intercepted_count += 1
                assert gp['week_ret'] == 0.0, f"{dt_str} 拦截期收益应为 0"

    assert intercepted_count >= 1, '门禁应至少在某期生效拦截'

    for period in gated['periods']:
        decision = period['gate_decision']
        if not decision['passed']:
            assert decision['reason'] in ('BREADTH_CRASH_INTERCEPTED', 'GATE_NO_DATA')
            assert period['total_trades'] == 0
            assert period['week_ret'] == 0
