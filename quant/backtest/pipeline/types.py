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

    def to_dict(self) -> Dict[str, Any]:
        return {
            'period_idx': self.period_idx,
            'eval_date': self.eval_date.strftime('%Y-%m-%d') if hasattr(self.eval_date, 'strftime') else str(self.eval_date),
            'gate': self.gate_decision.reason,
            'passed': self.gate_decision.passed,
            'assets': [a.symbol for a in self.selected_assets],
            'period_ret_pct': self.period_ret * 100.0,
            'cumulative_equity': self.cumulative_equity,
            'total_trades': self.total_trades,
            'trades_count': len(self.trades),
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
            'periods': [p.to_dict() for p in self.periods],
            'trades': [t.to_dict() for t in self.trades],
        }
