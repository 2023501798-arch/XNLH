"""
Universe Engine 数据模型
=========================
SymbolInfo: 标的注册信息
RollingEval: 滚动回测评估结果
AssetQualityScore: 资产质量评分 (0~100)
StateTransition: 状态转换日志
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, List


@dataclass
class SymbolInfo:
    """标的注册信息"""
    symbol: str                    # SNDKUSDT (永续合约 symbol)
    base_asset: str                # SNDK
    stock_code: str                # SNDK (去掉 USDT 后缀)
    market: str                    # 'perp'
    listing_date: Optional[str] = None
    delisting_date: Optional[str] = None
    status: str = 'TRADING'
    state: str = 'UNSEEN'
    state_since: Optional[str] = None
    step_size: float = 0.01
    min_qty: float = 0.01
    min_cost: float = 5.0
    price_precision: int = 2
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class RollingEval:
    """滚动评估结果 (单个窗口)"""
    symbol: str
    eval_date: str
    window: str                    # '30D' | '60D' | '90D'
    trades: int = 0
    pf: float = 0.0
    expectancy: float = 0.0        # 每笔交易净收益百分比
    win_rate: float = 0.0
    mdd: float = 0.0
    mae: float = 0.0               # 最大不利偏移
    mfe: float = 0.0               # 最有利偏移
    signal_count: int = 0
    decay_score: float = 0.0       # 正 = 改善, 负 = 恶化
    total_return: float = 0.0      # 窗口总收益
    sharpe: float = 0.0


@dataclass
class AssetQualityScore:
    """资产质量评分 — 每次评估的核心输出

    Score = 25%*PF + 20%*Expectancy + 20%*Stability + 15%*RecentAlpha
            + 10%*MFEMAE + 10%*Diversification

    评分范围 0~100。高分 = 资产质量好，不是"预测未来涨得多"。
    """
    symbol: str
    eval_date: str
    # 原始因子
    pf_30d: float = 0.0
    pf_60d: float = 0.0
    pf_90d: float = 0.0
    expectancy_30d: float = 0.0
    expectancy_60d: float = 0.0
    expectancy_90d: float = 0.0
    stability: float = 0.0         # 30/60/90D 一致度 (0~1)
    mae_30d: float = 0.0
    mfe_30d: float = 0.0
    decay_score: float = 0.0       # recent alpha
    correlation: float = 0.0       # 与组合的相关性
    # 归一化因子分 (0~100)
    pf_norm: float = 0.0
    expectancy_norm: float = 0.0
    stability_norm: float = 0.0
    recent_alpha_norm: float = 0.0
    mfe_mae_norm: float = 0.0
    diversification_norm: float = 0.0
    # 最终
    quality_score: float = 0.0     # 0~100
    # Quality Trend (质量变化趋势)
    quality_trend: float = 0.0      # G_t = slope(Q_{t-k:t}), 正=改善, 负=衰退
    trend_scores: str = ''         # 历史分数序列 (如 "42→47→53→61→67")
    # Lifecycle State (生命周期状态)
    # EMERGING: 中分 + 强上升 (从下往上, 开始改善)
    # RISING: 中高分 + 正趋势 (最值得关注)
    # MATURE: 高分 + 平坦 (已经很强, 进入成熟)
    # DECAYING: 高/中高分 + 负趋势 (从上往下, 正在衰退)
    # WEAK: 低分 + 负趋势 (淘汰)
    lifecycle: str = 'UNKNOWN'
    # Confidence (置信度 0~1)
    confidence: float = 1.0         # 交易数量/数据覆盖/异常交易惩罚
    confidence_reason: str = ''    # 置信度扣分原因
    # Final Score = Q * Confidence
    final_score: float = 0.0       # final_score = quality_score * confidence
    # 状态机状态
    state: str = 'UNSEEN'
    # 可解释性
    score_breakdown: str = ''      # 各因子贡献描述
    lifecycle_reason: str = ''    # 生命周期分类原因


@dataclass
class StateTransition:
    """状态转换日志"""
    symbol: str
    from_state: str
    to_state: str
    reason: str
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
