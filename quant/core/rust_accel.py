"""
XNLH Rust 算力加速桥接器 (PyO3 Native Bridge)
==============================================
提供 Python 与 Rust 超算内核 (quant-rs) 之间的高性能 C-ABI 互操作。
若环境中已编译 quant_rs 扩展模块，则自动开启 300ms 裸金属极速模式；
未编译时优雅降级，保障系统全天候运行不中断。
"""

import json
import logging
from typing import Optional, Dict, Any
import pandas as pd

logger = logging.getLogger('xnlh.rust_accel')

try:
    import quant_rs
    _HAS_RUST = True
except ImportError:
    quant_rs = None
    _HAS_RUST = False


def is_rust_available() -> bool:
    """检查 Rust 超算扩展 quant_rs 是否已加载"""
    global _HAS_RUST
    if not _HAS_RUST:
        return False
    try:
        return bool(quant_rs.is_available())
    except Exception:
        return False


def get_rust_version() -> str:
    """获取 Rust 模块编译版本"""
    if not is_rust_available():
        return "Not available (pure Python mode)"
    try:
        return str(quant_rs.version())
    except Exception:
        return "Unknown"


def run_rust_rolling_backtest(
    db_path: str,
    pools_json_path: str,
    pool_size: int = 5,
    days: int = 14,
    capital: float = 500.0,
    mode: str = "benchmark",
    daily_bucket: bool = False,
    breadth_gate: bool = False,
    fee_taker: Optional[float] = None,
    fee_maker: Optional[float] = None,
) -> Dict[str, Any]:
    """
    通过 PyO3 调用 Rust 原生多线程滚动回测引擎。
    通常在 300 毫秒内完成全历史滚动窗口计算与复利拼接。
    返回与 Python 官方 summary 格式 100% 同构的字典。
    """
    if not is_rust_available():
        raise RuntimeError("Rust 扩展模块 quant_rs 未安装或不可用，请通过 maturin develop 编译。")

    raw_json = quant_rs.run_rolling_backtest(
        db_path,
        pools_json_path,
        pool_size,
        days,
        capital,
        mode,
        daily_bucket,
        breadth_gate,
        fee_taker,
        fee_maker,
    )
    res = json.loads(raw_json)

    # 顶层指标字段对齐
    if 'n_pos_periods' in res and 'n_positive_periods' not in res:
        res['n_positive_periods'] = res['n_pos_periods']
    if 'n_neg_periods' in res and 'n_negative_periods' not in res:
        res['n_negative_periods'] = res['n_neg_periods']
    if 'symbols_used' in res and 'n_symbols_used' not in res:
        res['n_symbols_used'] = res['symbols_used']

    week_rets = [p.get('week_ret', 0.0) * 100.0 for p in res.get('periods', [])]
    res['avg_week_ret_pct'] = float(sum(week_rets) / len(week_rets)) if week_rets else 0.0
    res['best_week_pct'] = float(max(week_rets)) if week_rets else 0.0
    res['worst_week_pct'] = float(min(week_rets)) if week_rets else 0.0

    # 逐期明细与标的使用频次字段对齐 (对齐 print_report)
    norm_periods = []
    for p in res.get('periods', []):
        norm_p = dict(p)
        norm_p['period'] = p.get('period_id', 0)
        norm_p['eval_date'] = pd.to_datetime(p.get('eval_date', '2026-01-01'))
        norm_p['portfolio_equity'] = p.get('equity_end', 0.0)
        norm_p['n_assets'] = len(p.get('traded_symbols', []))
        norm_results = []
        for s in p.get('symbol_stats', []):
            norm_results.append({
                'symbol': s.get('symbol', ''),
                'stats': {'TotalRet%': s.get('total_ret_pct', 0.0)}
            })
        norm_p['results'] = norm_results
        norm_periods.append(norm_p)
    res['periods'] = norm_periods

    return res
