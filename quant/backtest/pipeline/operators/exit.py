"""
出场管理阶段算子集合 (Exit Operators)
=====================================
提供生产同源的 Plan C (1.5% BE + 1.5% Trailing) 状态机及通用 SL/TP 状态机包装。
支持 Python 纯逻辑与 Rust (quant_rs) 高性能编译撮合双后端。
"""
import copy
import json
import logging
from typing import Dict, List, Optional, Tuple, Any
import numpy as np
import pandas as pd

from quant.backtest.pipeline.base import BaseExitOperator
from quant.backtest.engine import SLTPEngine
from quant.backtest.presets import BREAKOUT_V20

logger = logging.getLogger(__name__)

try:
    import quant_rs
    HAS_QUANT_RS = hasattr(quant_rs, "run_sltp_simulation")
    HAS_DUAL_RES = hasattr(quant_rs, "run_dual_resolution_simulation_py")
except ImportError:
    HAS_QUANT_RS = False
    HAS_DUAL_RES = False


def _simulate_rust_or_python(
    params: Dict[str, Any],
    df_window: pd.DataFrame,
    signal_series: pd.Series,
    sl_prices: Optional[pd.Series],
    backend: str = "python",
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], pd.Series]:
    """根据 backend 参数调度 Rust 极速编译内核或 Python 纯解释内核"""
    if backend.lower() == "rust" and HAS_QUANT_RS:
        stats, trades, equity = _simulate_rust(params, df_window, signal_series, sl_prices)
        stats['Backend'] = 'rust'
        return stats, trades, equity
    if backend.lower() == "rust" and not HAS_QUANT_RS:
        logger.warning("quant_rs 未安装或缺少 run_sltp_simulation，自动降级为 Python SLTPEngine 后端")
    stats, trades, equity = _simulate_python(params, df_window, signal_series, sl_prices)
    stats['Backend'] = 'python'
    return stats, trades, equity


def _simulate_python(
    params: Dict[str, Any],
    df_window: pd.DataFrame,
    signal_series: pd.Series,
    sl_prices: Optional[pd.Series],
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], pd.Series]:
    """Python 官方 SLTPEngine 回测执行路径"""
    engine = SLTPEngine(**params)
    stats, trades, equity = engine.run(
        df=df_window,
        signal=signal_series,
        sl_prices=sl_prices,
        entry_allowed=df_window.get('entry_allowed'),
    )
    for trade in trades:
        trade['entry_time'] = pd.to_datetime(df_window.index[int(trade['entry_idx'])], utc=True)
        trade['exit_time'] = pd.to_datetime(df_window.index[int(trade['exit_idx'])], utc=True)
    return stats, trades, equity


def _simulate_rust(
    params: Dict[str, Any],
    df_window: pd.DataFrame,
    signal_series: pd.Series,
    sl_prices: Optional[pd.Series],
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], pd.Series]:
    """Rust quant_rs.run_sltp_simulation 极速编译撮合执行路径"""
    if 'entry_allowed' in df_window and not getattr(quant_rs, 'supports_entry_permissions', lambda: False)():
        raise RuntimeError('Rust 扩展不支持期内开仓门禁，请重新编译 quant_rs')
    n = len(df_window)
    if n < 2:
        empty_stats = {'TotalRet%': 0.0, 'Trades': 0}
        return empty_stats, [], pd.Series(1.0, index=df_window.index)

    # 获取标的代码供错误上下文使用
    sym = 'UNKNOWN'
    if 'symbol' in df_window.columns:
        s_val = df_window['symbol'].iloc[0]
        if pd.notna(s_val):
            sym = str(s_val)

    req_cols = ['open', 'high', 'low', 'close']
    missing_cols = [c for c in req_cols if c not in df_window.columns]
    if missing_cols:
        raise ValueError(f"df_window 缺少必要行情列: {missing_cols} (标的={sym})")

    if df_window[req_cols].isna().any().any():
        nan_cols = [c for c in req_cols if df_window[c].isna().any()]
        raise ValueError(f"df_window 包含 NaN 脏值: {nan_cols} (标的={sym}, 行数={n})")

    opens = df_window['open'].astype(float).tolist()
    highs = df_window['high'].astype(float).tolist()
    lows = df_window['low'].astype(float).tolist()
    closes = df_window['close'].astype(float).tolist()
    volumes = df_window['volume'].astype(float).tolist() if 'volume' in df_window.columns else None

    # 时间戳提取并转为毫秒整数 (兼容 DatetimeIndex 与 ts 列)
    if isinstance(df_window.index, pd.DatetimeIndex):
        ts_ms = (df_window.index.astype('int64') // 10**6).tolist()
    elif 'ts' in df_window.columns:
        ts_col = df_window['ts']
        if pd.api.types.is_datetime64_any_dtype(ts_col):
            ts_ms = (ts_col.astype('int64') // 10**6).tolist()
        elif isinstance(ts_col.iloc[0], (int, float, np.integer, np.floating)) and ts_col.iloc[0] > 1e11:
            ts_ms = ts_col.astype(int).tolist()
        else:
            ts_ms = (pd.to_datetime(ts_col, utc=True).astype('int64') // 10**6).tolist()
    else:
        ts_ms = (pd.to_datetime(df_window.index, utc=True).astype('int64') // 10**6).tolist()

    signals = signal_series.reindex(df_window.index).fillna(0).astype(int).tolist()
    sl_list = sl_prices.reindex(df_window.index).fillna(0.0).astype(float).tolist() if sl_prices is not None else None

    config_json = json.dumps(params)
    permissions = {'entry_allowed': df_window['entry_allowed'].astype(bool).tolist()} if 'entry_allowed' in df_window else {}
    raw_res = quant_rs.run_sltp_simulation(
        opens=opens,
        highs=highs,
        lows=lows,
        closes=closes,
        timestamps_ms=ts_ms,
        signals=signals,
        volumes=volumes,
        sl_prices=sl_list,
        config_json=config_json,
        symbol=sym,
        **permissions,
    )
    res = json.loads(raw_res)
    stats = res.get('stats', {})
    trades = res.get('trades', [])
    eq_curve = res.get('equity_curve', [1.0] * n)
    eq_series = pd.Series(eq_curve, index=df_window.index)
    return stats, trades, eq_series


class PlanCExitOperator(BaseExitOperator):
    """【生产同源】Plan C 三段式保本与移动止损出场状态机

    机制:
      - 启动门槛: 最高浮盈 >= 1.5% 启动保本锁 (be_threshold=0.015, be_buffer=0.002)
      - 移动止损: trailing_sl = 1.5%
      - 动态硬止损: 结构极值止损 (兜底 3%)
      - 保险止盈: take_profit = 8%
      - 超时离场: 3 根 1H K 线 (3 小时)
      - 分腿真实费率: Taker 0.000086, Maker 0.000029, 滑点 0.0002, 止损劣价 3x 放大
    """

    def __init__(
        self,
        be_threshold: float = 0.015,
        be_buffer: float = 0.002,
        trailing_sl: float = 0.015,
        take_profit: float = 0.08,
        fee_taker: float = 0.000086,
        fee_maker: float = 0.000029,
        slippage: float = 0.0002,
        stop_slippage_mult: float = 3.0,
        max_hold: int = 3,
        backend: str = "python",
    ):
        self.params: Dict[str, Any] = copy.deepcopy(BREAKOUT_V20)
        self.params.update({
            'be_threshold': be_threshold,
            'be_buffer': be_buffer,
            'trailing_sl': trailing_sl,
            'take_profit': take_profit,
            'fee_taker': fee_taker,
            'fee_maker': fee_maker,
            'slippage': slippage,
            'stop_slippage_mult': stop_slippage_mult,
            'max_hold': max_hold,
        })
        self._be_th = be_threshold
        self._ts = trailing_sl
        self.backend = backend.lower()

    @property
    def name(self) -> str:
        b = f",backend={self.backend}" if self.backend != "python" else ""
        return f"PlanCExit(BE={self._be_th*100:.1f}%,TS={self._ts*100:.1f}%{b})"

    def simulate(
        self,
        df_window: pd.DataFrame,
        signal_series: pd.Series,
        sl_prices: Optional[pd.Series] = None,
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]], pd.Series]:
        result = _simulate_rust_or_python(
            params=self.params,
            df_window=df_window,
            signal_series=signal_series,
            sl_prices=sl_prices,
            backend=self.backend,
        )
        self.last_backend = result[0]['Backend']
        return result


class GenericSLTPExitOperator(BaseExitOperator):
    """通用 SLTPEngine 参数化出场算子"""

    def __init__(self, backend: str = "python", **engine_kwargs):
        self.params: Dict[str, Any] = {**BREAKOUT_V20, **engine_kwargs}
        self.backend = backend.lower()

    @property
    def name(self) -> str:
        sl = self.params.get('fixed_sl', 0.03)
        tp = self.params.get('take_profit', 0.08)
        b = f",backend={self.backend}" if self.backend != "python" else ""
        return f"GenericSLTP(SL={sl*100:.1f}%,TP={tp*100:.1f}%{b})"

    def simulate(
        self,
        df_window: pd.DataFrame,
        signal_series: pd.Series,
        sl_prices: Optional[pd.Series] = None,
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]], pd.Series]:
        result = _simulate_rust_or_python(
            params=self.params,
            df_window=df_window,
            signal_series=signal_series,
            sl_prices=sl_prices,
            backend=self.backend,
        )
        self.last_backend = result[0]['Backend']
        return result


def simulate_dual_resolution_rust(
    coarse_signals: List[Dict[str, Any]],
    df_fine: pd.DataFrame,
    engine_config: Optional[Dict[str, Any]] = None,
    guards_config: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], pd.Series]:
    """
    Rust 双分辨率与微观物理防线推演执行函数
    
    参数:
      coarse_signals: 粗粒度信号列表 (每项含 symbol, timestamp_ms, direction, ref_price 等)
      df_fine: 高频细粒度行情 DataFrame (含 open, high, low, close, volume 及 DatetimeIndex/ts)
      engine_config: EngineConfig 字典 (止损、移动止损、保本等)
      guards_config: MicrostructureGuardConfig 字典 (延迟、容量策略、跳空惩罚等)
    """
    if not HAS_DUAL_RES:
        raise RuntimeError("quant_rs 未安装或缺少 run_dual_resolution_simulation_py 导出")

    n = len(df_fine)
    if n < 1:
        return {'TotalRet%': 0.0, 'Trades': 0}, [], pd.Series(1.0, index=df_fine.index)

    sym = 'UNKNOWN'
    if 'symbol' in df_fine.columns and pd.notna(df_fine['symbol'].iloc[0]):
        sym = str(df_fine['symbol'].iloc[0])

    req_cols = ['open', 'high', 'low', 'close']
    missing_cols = [c for c in req_cols if c not in df_fine.columns]
    if missing_cols:
        raise ValueError(f"df_fine 缺少必要行情列: {missing_cols} (标的={sym})")

    if df_fine[req_cols].isna().any().any():
        nan_cols = [c for c in req_cols if df_fine[c].isna().any()]
        raise ValueError(f"df_fine 包含 NaN 脏值: {nan_cols} (标的={sym}, 行数={n})")

    opens = df_fine['open'].astype(float).tolist()
    highs = df_fine['high'].astype(float).tolist()
    lows = df_fine['low'].astype(float).tolist()
    closes = df_fine['close'].astype(float).tolist()
    volumes = df_fine['volume'].astype(float).tolist() if 'volume' in df_fine.columns else [0.0] * n

    if isinstance(df_fine.index, pd.DatetimeIndex):
        ts_ms = (df_fine.index.astype('int64') // 10**6).tolist()
    elif len(df_fine.index) > 0 and isinstance(df_fine.index[0], (int, np.integer)) and df_fine.index[0] > 1e11:
        ts_ms = df_fine.index.astype(int).tolist()
    elif 'ts' in df_fine.columns:
        ts_col = df_fine['ts']
        if pd.api.types.is_datetime64_any_dtype(ts_col):
            ts_ms = (ts_col.astype('int64') // 10**6).tolist()
        elif isinstance(ts_col.iloc[0], (int, float, np.integer, np.floating)) and ts_col.iloc[0] > 1e11:
            ts_ms = ts_col.astype(int).tolist()
        else:
            ts_ms = (pd.to_datetime(ts_col, utc=True).astype('int64') // 10**6).tolist()
    else:
        raise ValueError(f"df_fine 缺失时间索引或 ts 列 (标的={sym})")

    sig_json = json.dumps(coarse_signals)
    if 'entry_allowed' in df_fine and not getattr(quant_rs, 'supports_entry_permissions', lambda: False)():
        raise RuntimeError('Rust 扩展不支持期内开仓门禁，请重新编译 quant_rs')
    cfg_json = json.dumps(engine_config) if engine_config else None
    guards_json = json.dumps(guards_config) if guards_config else None

    permissions = {'entry_allowed': df_fine['entry_allowed'].astype(bool).tolist()} if 'entry_allowed' in df_fine else {}
    raw_json = quant_rs.run_dual_resolution_simulation_py(
        signals_json=sig_json,
        fine_opens=opens,
        fine_highs=highs,
        fine_lows=lows,
        fine_closes=closes,
        fine_volumes=volumes,
        fine_timestamps_ms=ts_ms,
        config_json=cfg_json,
        guards_json=guards_json,
        **permissions,
    )

    parsed = json.loads(raw_json)
    stats = parsed.get("stats", {})
    trades = parsed.get("trades", [])
    equity_list = parsed.get("equity_curve", [])

    if len(equity_list) == len(df_fine.index):
        equity_series = pd.Series(equity_list, index=df_fine.index)
    else:
        equity_series = pd.Series(equity_list)

    return stats, trades, equity_series


class DualResolutionExitOperator(BaseExitOperator):
    """
    高频微观物理防线与双分辨率推演算子 (Milestone M4)
    ================================================
    1. 接收粗粒度信号流；
    2. 使用高精细粒度行情追踪逐分钟 High/Low；
    3. 支持盘口容量上限拦截与物理执行延迟注入。
    """

    def __init__(
        self,
        execution_lag_ms: int = 0,
        max_participation_rate: float = 0.05,
        capacity_policy: str = "unlimited",
        gap_slippage_multiplier: float = 3.0,
        backend: str = "rust",
        **engine_kwargs,
    ):
        # 解析容量策略 (字符串或自定义字典)
        if isinstance(capacity_policy, dict):
            cap_policy_cfg = capacity_policy
        else:
            pol_str = str(capacity_policy).strip().lower()
            if pol_str == "reject":
                cap_policy_cfg = "Reject"
            elif pol_str.startswith("impact"):
                cap_policy_cfg = {"ImpactPenalty": {"penalty_rate": 0.001}}
            else:
                cap_policy_cfg = "Unlimited"

        self.engine_params = {**BREAKOUT_V20, **engine_kwargs}
        self.guards_config = {
            "execution_lag_ms": max(0, int(execution_lag_ms)),
            "max_participation_rate": float(max_participation_rate) if max_participation_rate > 0 else 0.05,
            "capacity_policy": cap_policy_cfg,
            "gap_slippage_multiplier": float(gap_slippage_multiplier) if gap_slippage_multiplier >= 1.0 else 3.0,
        }
        self.backend = backend.lower()

    @property
    def name(self) -> str:
        lag = self.guards_config["execution_lag_ms"]
        cap = self.guards_config["max_participation_rate"]
        return f"DualResExit(lag={lag}ms,cap={cap*100:.0f}%,backend={self.backend})"

    def simulate(
        self,
        df_window: pd.DataFrame,
        signal_series: pd.Series,
        sl_prices: Optional[pd.Series] = None,
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]], pd.Series]:
        if df_window is None or df_window.empty:
            return {'TotalRet%': 0.0, 'Trades': 0}, [], pd.Series(dtype=float)

        # 兼容传统单级别与双分辨率调用
        if self.backend == "rust" and HAS_DUAL_RES:
            signals_list = []
            sym = df_window['symbol'].iloc[0] if 'symbol' in df_window.columns and not df_window['symbol'].empty else "UNKNOWN"
            # 行情索引是开盘时刻；完整 OHLC 信号在一个 bar 之后才可见。
            interval_ms = int(float(self.engine_params.get('bar_hours', 1.0)) * 3600 * 1000)
            if interval_ms <= 0:
                raise ValueError('DualResolutionExitOperator bar_hours 必须为正')
            for idx, sig_val in signal_series.reindex(df_window.index).fillna(0).items():
                if sig_val not in (-1, 0, 1):
                    raise ValueError(f'双分辨率信号方向非法: symbol={sym}, timestamp={idx}, signal={sig_val}')
                if sig_val in (1, -1, 0):
                    row = df_window.loc[idx]
                    ts = idx
                    if isinstance(ts, pd.Timestamp):
                        ts_ms = int(ts.timestamp() * 1000)
                    elif 'ts' in row:
                        ts_ms = int(pd.to_datetime(row['ts'], utc=True).timestamp() * 1000)
                    elif isinstance(idx, (int, np.integer)) and idx > 1e11:
                        ts_ms = int(idx)
                    else:
                        continue

                    if ts_ms <= 0:
                        continue

                    sl_val = sl_prices.loc[idx] if sl_prices is not None and idx in sl_prices.index else None
                    if sl_val is not None and (pd.isna(sl_val) or sl_val <= 0):
                        sl_val = None

                    close_px = float(row["close"])
                    if not np.isfinite(close_px) or close_px <= 0.0:
                        continue

                    signals_list.append({
                        "symbol": str(sym),
                        "timestamp_ms": ts_ms + interval_ms,
                        "direction": int(sig_val),
                        "ref_price": close_px,
                        "sl_price": float(sl_val) if sl_val is not None else None,
                        "tp_price": None,
                        "max_holding_sec": int(self.engine_params.get("max_hold", 3) * interval_ms / 1000),
                        "order_qty": 100.0,
                    })

            result = simulate_dual_resolution_rust(
                coarse_signals=signals_list,
                df_fine=df_window,
                engine_config=self.engine_params,
                guards_config=self.guards_config,
            )
            self.last_backend = 'rust'
            return result

        raise RuntimeError(f'双分辨率撮合需要 Rust 双分辨率后端: requested={self.backend}, available={HAS_DUAL_RES}')

