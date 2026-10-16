"""
XNLH Rust 算力加速桥接器 (PyO3 Native Bridge)
==============================================
提供 Python 与 Rust 超算内核 (quant-rs) 之间的高性能 C-ABI 互操作。
原生入口要求已编译 quant_rs；不可用时明确报错，由调用方选择其他后端。
"""

import json
import logging
import os
from typing import Optional, Dict, Any
import pandas as pd
from quant.backtest.pipeline.provenance import fingerprint, input_manifest, verify_input_manifest, code_manifest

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


def load_runtime_breadth_windows(db_path: str, eval_dates: Optional[Any] = None):
    """Build gates from the same current dataset and algorithm as Python.

    End dates are inclusive in Rust; Python's resume date is exclusive.
    Missing coverage is an error, not an empty list of historical gates.
    当传入 eval_dates 时，逐决策时刻只使用截至该决策时刻已收盘的数据进行判定，
    彻底消除从全历史未来序列追判过去的因果倒置 (Lookahead Bias)。
    """
    from quant.scripts.check_breadth import load_breadth, scan_cycles, state_asof

    if eval_dates is not None:
        from quant.backtest.pipeline.base import BacktestContext
        from quant.backtest.pipeline.operators.gate import BreadthGateOperator
        from quant.backtest.pipeline.types import UniverseAsset
        context = BacktestContext(db_path_alpha=db_path)
        gate = BreadthGateOperator(db_path)
        windows = []
        for ed in eval_dates:
            ed_dt = pd.to_datetime(ed, utc=True)
            ed_str = ed_dt.strftime('%Y-%m-%d')
            decision = gate.evaluate(ed_dt, [UniverseAsset('__gate__')], context)
            if not decision.passed:
                windows.append({'start': ed_str, 'end': ed_str,
                                'trigger': decision.metadata.get('trigger_date', f'{decision.reason}_{ed_str}')})
        return windows

    breadth, reference, _, _ = load_breadth(db_path)
    if breadth.empty:
        raise ValueError('Insufficient breadth coverage; refusing an unguarded Rust backtest')
    windows = []
    for cycle in scan_cycles(breadth, reference):
        resume = cycle.get('resume')
        windows.append({
            'start': cycle['trigger'].strftime('%Y-%m-%d'),
            'end': (resume - pd.Timedelta(days=1)).strftime('%Y-%m-%d') if resume is not None else None,
            'trigger': cycle['trigger'].strftime('%Y-%m-%d'),
        })
    return windows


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
    import math
    if not isinstance(pool_size, int) or pool_size <= 0 or not isinstance(days, int) or days <= 0:
        raise ValueError('pool_size / days 必须为正整数')
    if not math.isfinite(capital) or capital <= 0 or mode not in ('benchmark', 'portfolio'):
        raise ValueError('capital 必须为有限正数；mode 必须为 benchmark / portfolio')
    if any(value is not None and (not math.isfinite(value) or value < 0) for value in (fee_taker, fee_maker)):
        raise ValueError('fee_taker / fee_maker 必须为有限非负数')

    # Explicit pools must be valid even when breadth is disabled.
    if not pools_json_path or not os.path.isfile(pools_json_path):
        raise ValueError(f"Pool file '{pools_json_path}' does not exist")
    inputs = input_manifest({'pools': pools_json_path})
    try:
        with open(pools_json_path, encoding='utf-8') as stream:
            pools_map = json.load(stream)
    except (OSError, ValueError) as exc:
        raise ValueError(f"Failed to read/parse pool file '{pools_json_path}': {exc}") from exc
    if not isinstance(pools_map, dict) or not pools_map:
        raise ValueError(f"Pool file '{pools_json_path}' must contain a non-empty mapping of evaluation dates")
    for date, assets in pools_map.items():
        try:
            parsed = pd.to_datetime(date, format='%Y-%m-%d', utc=True)
        except (ValueError, TypeError) as exc:
            raise ValueError(f'Invalid pool date: {date}') from exc
        if parsed.strftime('%Y-%m-%d') != date or not isinstance(assets, list):
            raise ValueError(f'Invalid pool entry: date={date}, assets={assets}')
        symbols = [asset.get('symbol') if isinstance(asset, dict) else asset for asset in assets]
        if any(not isinstance(symbol, str) or not symbol.strip() for symbol in symbols) or len(set(symbols)) != len(symbols):
            raise ValueError(f'Invalid/duplicate pool symbols: date={date}, assets={assets}')
    paths = {'ohlcv': db_path, 'pools': pools_json_path}
    inputs.update(input_manifest({'ohlcv': db_path}))
    if not inputs['ohlcv'].get('sha256'):
        raise FileNotFoundError(f'显式回测数据源不存在: {db_path}')
    kwargs = {}
    gate_decisions = {}
    if breadth_gate:
        if not getattr(quant_rs, 'supports_runtime_breadth', lambda: False)():
            raise RuntimeError('Rust extension uses obsolete static gates; rebuild quant_rs before enabling breadth_gate')
        from quant.backtest.pipeline.base import BacktestContext
        from quant.backtest.pipeline.operators.gate import BreadthGateOperator
        from quant.backtest.pipeline.types import UniverseAsset
        # gate 上下文显式绑定调用方 db_path 作为行情与 alpha 角色，避免误查外部环境/目录中的 hyperliquid_1h.db
        gate_context = BacktestContext(db_path_ohlcv=db_path, db_path_alpha=db_path)
        gate = BreadthGateOperator(db_path)
        windows = []
        last_kept = None
        for date in sorted(pools_map):
            when = pd.to_datetime(date, utc=True)
            if last_kept is not None and (when - last_kept).days < days:
                continue
            last_kept = when
            if not pools_map[date]:
                continue
            decision = gate.evaluate(when, [UniverseAsset('__gate__')], gate_context)
            gate_decisions[date] = {'passed': decision.passed, 'reason': decision.reason, 'metadata': decision.metadata}
            if not decision.passed:
                windows.append({'start': date, 'end': date, 'trigger': decision.metadata.get('trigger_date', decision.reason)})
        kwargs['breadth_windows_json'] = json.dumps(windows, allow_nan=False, default=str)
    raw_json = quant_rs.run_rolling_backtest(
        db_path, pools_json_path, pool_size, days, capital, mode,
        daily_bucket, breadth_gate, fee_taker, fee_maker, **kwargs,
    )
    res = json.loads(raw_json)
    verify_input_manifest(paths, inputs)
    res['run_config'] = {'version': 'backtest-causal-v1', 'backend': 'rust', 'mode': mode,
                         'pool_size': pool_size, 'forward_days': days, 'initial_capital': capital,
                         'daily_bucket': daily_bucket, 'breadth_gate': breadth_gate,
                         'fee_taker': .0005 if fee_taker is None else fee_taker,
                         'fee_maker': .0002 if fee_maker is None else fee_maker,
                         'gate_schedule': 'rotation-start', 'gate_source_policy': 'historical-bars-universe',
                         'aggregation': 'fixed-capital-sleeves' if mode == 'benchmark' else 'shared-margin'}
    res['config_fingerprint'] = fingerprint(res['run_config'])
    res['data_manifest'] = {'sources': inputs, 'code': code_manifest(),
                            'pool_policy': 'caller-supplied; point-in-time selection must be verified by caller'}
    res['data_manifest']['fingerprint'] = fingerprint(res['data_manifest'])
    res['breadth_source'] = 'runtime_db' if breadth_gate else 'disabled'
    res['pool_source'] = str(pools_json_path)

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
        norm_p['eval_date'] = pd.to_datetime(p['eval_date'], utc=True)
        norm_p['gate_decision'] = gate_decisions.get(norm_p['eval_date'].strftime('%Y-%m-%d'),
                                                     {'passed': True, 'reason': 'PASSTHROUGH', 'metadata': {}})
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
