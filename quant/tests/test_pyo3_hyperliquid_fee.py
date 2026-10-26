"""
Rust PyO3 算力加速模块: Hyperliquid 低费率参数不变量验证
======================================================
验证同一策略下 HL 低费率净值严格高于币安档费率。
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


def test_rust_rolling_backtest_hyperliquid_fee():
    """T-33: 费率参数不变量 — 同一策略下 HL 低费率净值应严格高于币安档费率
    (0.0086% 金丝雀实测档 vs 0.05% 币安档; 黄金值已废除)"""
    if not is_rust_available():
        pytest.skip("quant_rs 模块不可用")

    _db = _real_alpha_db()
    db_path = str(_db) if _db else None
    pools_path = str(Path(__file__).resolve().parents[1] / 'data' / 'universe_rolling_v2.json')

    if db_path is None or not os.path.exists(pools_path):
        pytest.skip("数据文件不存在 (alpha_os.db 或池子快照)")

    common = dict(db_path=db_path, pools_json_path=pools_path, pool_size=5,
                  days=14, capital=500.0, mode="benchmark", breadth_gate=True)
    hl_fee = run_rust_rolling_backtest(fee_taker=0.000086, fee_maker=0.000029, **common)
    binance_fee = run_rust_rolling_backtest(fee_taker=0.0005, fee_maker=0.0002, **common)

    assert hl_fee["final_equity"] > binance_fee["final_equity"], \
        (f"低费率净值必须更高: hl={hl_fee['final_equity']:.2f} "
         f"vs binance={binance_fee['final_equity']:.2f}")
    assert hl_fee["total_trades"] == binance_fee["total_trades"], '费率不应改变交易决策序列'
