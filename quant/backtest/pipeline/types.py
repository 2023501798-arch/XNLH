"""
回测管道核心数据结构定义
==========================
定义回测各阶段算子交互、明细交易、分期结果及总体指标的强类型数据模型。
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd


@dataclass
class UniverseAsset:
    """选股算子输出的入选标的契约"""
    symbol: str
    weight: float = 0.2
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class GateDecision:
    """门禁算子输出的阻断或放行决策"""
    passed: bool
    reason: str  # 例如: "ACTIVE", "BREADTH_CRASH_INTERCEPTED", "NO_DATA", "PASSTHROUGH"
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class SignalEvent:
    """统一多周期策略信号契约 (支持 1s 到 1d 全周期)

    统一以 UTC 毫秒时间戳为物理时钟，解耦 bar_index 与步数依赖。
    """
    timestamp_ms: int          # UTC 毫秒时间戳 (产生信号的已确认 Bar 闭合时间)
    symbol: str                # 标的代码 (如 "BTC-USDT" 或 "BTC")
    direction: int             # 1: Long, -1: Short, 0: Close/Flat
    order_type: str = "MARKET" # "MARKET" (市价吃单) 或 "LIMIT" (限价挂单)
    limit_price: float = 0.0   # 挂单限价 (市价单填 0.0)
    size_or_weight: float = 0.2# 仓位分配 (名义金额或资金池权重 0.0~1.0)
    sl_price: Optional[float] = None # 硬止损绝对价格 (None 代表交由引擎默认 ATR 止损)
    tp_price: Optional[float] = None # 止盈绝对价格 (None 代表无硬止盈)
    max_holding_sec: int = 10800     # 绝对物理持仓超时（秒，默认 3 小时 = 10800s）
    ttl_ms: int = 0            # 挂单生存时间 TTL (毫秒，0 代表当根/即时有效)
    max_participation_rate: float = 0.05  # 单笔允许吞噬当前 Bar 成交量的上限比例 (5%)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """边界值防御性校验: 保证无效或非物理状态无法被构造，错误必须携带现场关键参数"""
        if self.direction not in (1, -1, 0):
            raise ValueError(
                f"SignalEvent direction 必须为 1 (多), -1 (空), 或 0 (平仓)，实际收到: {self.direction} (标的={self.symbol})"
            )
        if self.order_type.upper() not in ("MARKET", "LIMIT"):
            raise ValueError(
                f"SignalEvent order_type 仅支持 'MARKET' 或 'LIMIT'，实际收到: {self.order_type!r} (标的={self.symbol})"
            )
        if self.timestamp_ms <= 0:
            raise ValueError(
                f"SignalEvent timestamp_ms 必须为合法正毫秒时间戳，实际收到: {self.timestamp_ms} (标的={self.symbol})"
            )
        if self.max_holding_sec <= 0:
            raise ValueError(
                f"SignalEvent max_holding_sec 必须 > 0，实际收到: {self.max_holding_sec} (标的={self.symbol})"
            )
        if not (0.0 < self.max_participation_rate <= 1.0):
            raise ValueError(
                f"SignalEvent max_participation_rate 必须在 (0.0, 1.0] 区间，实际收到: {self.max_participation_rate} (标的={self.symbol})"
            )
        if self.order_type.upper() == "LIMIT" and self.limit_price <= 0.0:
            raise ValueError(
                f"SignalEvent 限价单必须指定正限价 limit_price > 0.0，实际收到: {self.limit_price} (标的={self.symbol})"
            )
        if self.sl_price is not None and self.sl_price <= 0.0:
            raise ValueError(
                f"SignalEvent sl_price 必须 > 0.0，实际收到: {self.sl_price} (标的={self.symbol})"
            )
        if self.tp_price is not None and self.tp_price <= 0.0:
            raise ValueError(
                f"SignalEvent tp_price 必须 > 0.0，实际收到: {self.tp_price} (标的={self.symbol})"
            )

    def to_dict(self) -> Dict[str, Any]:
        return {
            'timestamp_ms': self.timestamp_ms,
            'symbol': self.symbol,
            'direction': self.direction,
            'order_type': self.order_type,
            'limit_price': self.limit_price,
            'size_or_weight': self.size_or_weight,
            'sl_price': self.sl_price,
            'tp_price': self.tp_price,
            'max_holding_sec': self.max_holding_sec,
            'ttl_ms': self.ttl_ms,
            'max_participation_rate': self.max_participation_rate,
            'metadata': self.metadata,
        }


@dataclass
class BacktestTrade:
    """单笔成交交易明细 (与 SLTPEngine 输出对齐)"""
    symbol: str
    entry_idx: int
    exit_idx: int
    entry_time: Optional[pd.Timestamp]
    exit_time: Optional[pd.Timestamp]
    pos: int  # 1: 多, -1: 空
    entry_price: float
    exit_price: float
    exit_type: str  # 'stop_loss', 'take_profit', 'trailing_stop', 'timeout', 'signal_exit' 等
    bars_held: int
    pnl_pct: float
    capital_return: float
    mae: float = 0.0
    mfe: float = 0.0
    initial_stop: float = 0.0
    funding_paid: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            'symbol': self.symbol,
            'entry_idx': self.entry_idx,
            'exit_idx': self.exit_idx,
            'entry_time': str(self.entry_time) if self.entry_time is not None else None,
            'exit_time': str(self.exit_time) if self.exit_time is not None else None,
            'pos': self.pos,
            'entry_price': self.entry_price,
            'exit_price': self.exit_price,
            'exit_type': self.exit_type,
            'bars_held': self.bars_held,
            'pnl_pct': self.pnl_pct,
            'capital_return': self.capital_return,
            'mae': self.mae,
            'mfe': self.mfe,
            'initial_stop': self.initial_stop,
            'funding_paid': self.funding_paid,
        }


@dataclass
class PeriodResult:
    """单个轮换周期的回测结果"""
    period_idx: int
    eval_date: pd.Timestamp
    gate_decision: GateDecision
    selected_assets: List[UniverseAsset]
    period_ret: float
    cumulative_equity: float
    total_trades: int
    trades: List[BacktestTrade] = field(default_factory=list)
    gate_history: List[Dict[str, Any]] = field(default_factory=list)
    data_coverage: Dict[str, Any] = field(default_factory=dict)
    asset_pnl: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'period_idx': self.period_idx,
            'eval_date': self.eval_date.strftime('%Y-%m-%d') if hasattr(self.eval_date, 'strftime') else str(self.eval_date),
            'gate': self.gate_decision.reason,
            'passed': self.gate_decision.passed,
            'assets': [a.symbol for a in self.selected_assets],
            'asset_weights': {a.symbol: a.weight for a in self.selected_assets},
            'gate_metadata': self.gate_decision.metadata,
            'period_ret_pct': self.period_ret * 100.0,
            'cumulative_equity': self.cumulative_equity,
            'total_trades': self.total_trades,
            'trades_count': len(self.trades),
            'gate_history': self.gate_history,
            'data_coverage': self.data_coverage,
            'asset_pnl': self.asset_pnl,
        }


@dataclass
class BacktestResult:
    """回测管道产出的完整实验结果"""
    initial_capital: float
    final_equity: float
    total_ret_pct: float
    mdd_pct: float
    total_trades: int
    win_rate_pct: float
    profit_factor: float
    payoff_ratio: float
    avg_win_pct: float
    avg_loss_pct: float
    periods: List[PeriodResult]
    trades: List[BacktestTrade]
    equity_curve: pd.DataFrame  # 列: timestamp, equity, drawdown_pct
    operator_names: Dict[str, str] = field(default_factory=dict)
    config_fingerprint: str = ""
    run_config: Dict[str, Any] = field(default_factory=dict)
    data_manifest: Dict[str, Any] = field(default_factory=dict)

    def summary(self) -> str:
        lines = [
            "=" * 78,
            f"  【标准管道回测报告】 签名: {self.config_fingerprint[:16]}...",
            f"  算子组合: [U] {self.operator_names.get('universe', 'N/A')} | "
            f"[G] {self.operator_names.get('gate', 'N/A')} | "
            f"[S] {self.operator_names.get('signal', 'N/A')} | "
            f"[E] {self.operator_names.get('exit', 'N/A')}",
            "-" * 78,
            f"  初始资金:   ${self.initial_capital:.2f}",
            f"  最终资金:   ${self.final_equity:.2f} ({self.total_ret_pct:+.2f}%)",
            f"  最大回撤:   {self.mdd_pct:.2f}%",
            f"  总交易数:   {self.total_trades} 笔",
            f"  真实胜率:   {self.win_rate_pct:.1f}%",
            f"  获利因子:   {self.profit_factor:.2f}",
            f"  盈亏比:     {self.payoff_ratio:.2f}",
            f"  平均单笔赢: +{self.avg_win_pct:.2f}% | 平均单笔输: -{self.avg_loss_pct:.2f}%",
            "-" * 78,
            "  分期明细:",
        ]
        for p in self.periods:
            dt_str = p.eval_date.strftime('%Y-%m-%d') if hasattr(p.eval_date, 'strftime') else str(p.eval_date)[:10]
            lines.append(
                f"    Period {p.period_idx:2d} ({dt_str}): "
                f"收益={p.period_ret * 100:+6.2f}% | 净值=${p.cumulative_equity:6.2f} | "
                f"交易={p.total_trades}笔 | 状态={p.gate_decision.reason}"
            )
        lines.append("=" * 78)
        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'initial_capital': self.initial_capital,
            'final_equity': self.final_equity,
            'total_ret_pct': self.total_ret_pct,
            'mdd_pct': self.mdd_pct,
            'total_trades': self.total_trades,
            'win_rate_pct': self.win_rate_pct,
            'profit_factor': self.profit_factor,
            'payoff_ratio': self.payoff_ratio,
            'avg_win_pct': self.avg_win_pct,
            'avg_loss_pct': self.avg_loss_pct,
            'operator_names': self.operator_names,
            'config_fingerprint': self.config_fingerprint,
            'run_config': self.run_config,
            'data_manifest': self.data_manifest,
            'periods': [p.to_dict() for p in self.periods],
            'trades': [t.to_dict() for t in self.trades],
        }
