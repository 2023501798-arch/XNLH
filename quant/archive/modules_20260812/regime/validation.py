"""
Regime Quality Validation — 市场状态质量验证

在接入策略之前，必须验证 regime 的三个性质：
1. 稳定性 (Stability) — regime 不应该频繁 flip
2. 领先性 (Leading) — regime change 应该提前于 major move
3. 边际分离 (Edge Separation) — 不同 regime 的 PnL 分布应该显著不同

用法:
    from regime.validation import RegimeValidator
    validator = RegimeValidator()
    report = validator.validate(df, regimes)
"""

import pandas as pd
import numpy as np
from dataclasses import dataclass, field
from typing import Dict, List, Optional
from scipy import stats


@dataclass
class ValidationReport:
    """验证报告"""
    # 稳定性
    avg_regime_duration: float = 0.0       # 平均 regime 持续 bars
    flip_frequency: float = 0.0            # 每 100 bars flip 次数
    stability_score: float = 0.0           # 0~1 (越高越稳定)

    # 领先性
    regime_leading_score: float = 0.0      # 0~1 (越高越领先)
    transition_matrix: Dict = field(default_factory=dict)

    # 边际分离
    return_separation: Dict = field(default_factory=dict)  # 各 regime 收益统计
    separation_p_value: float = 0.0        # ANOVA p-value (越低越显著)
    edge_score: float = 0.0                # 0~1 (越高分离越明显)

    # 综合
    overall_score: float = 0.0             # 0~1
    passed: bool = False                   # 是否通过验证

    def summary(self) -> str:
        """打印摘要"""
        lines = []
        lines.append("=" * 50)
        lines.append("  Regime Quality Validation Report")
        lines.append("=" * 50)
        lines.append("")

        lines.append("1. Stability (稳定性)")
        lines.append(f"   Avg Duration: {self.avg_regime_duration:.1f} bars")
        lines.append(f"   Flip Frequency: {self.flip_frequency:.1f} per 100 bars")
        lines.append(f"   Score: {self.stability_score:.2f}")
        lines.append("")

        lines.append("2. Leading (领先性)")
        lines.append(f"   Score: {self.regime_leading_score:.2f}")
        lines.append("")

        lines.append("3. Edge Separation (边际分离)")
        for regime, stats_dict in self.return_separation.items():
            lines.append(f"   {regime}: mean={stats_dict['mean']:.4f}, std={stats_dict['std']:.4f}, n={stats_dict['n']}")
        lines.append(f"   ANOVA p-value: {self.separation_p_value:.4f}")
        lines.append(f"   Score: {self.edge_score:.2f}")
        lines.append("")

        lines.append(f"Overall Score: {self.overall_score:.2f}")
        lines.append(f"Result: {'PASS' if self.passed else 'FAIL'}")
        lines.append("=" * 50)

        return "\n".join(lines)


class RegimeValidator:
    """
    Regime 质量验证器

    验证三个性质：
    1. 稳定性 — regime 不频繁 flip
    2. 领先性 — regime change 领先于 price move
    3. 边际分离 — 不同 regime 收益分布不同
    """

    def __init__(
        self,
        min_stability_score: float = 0.5,
        min_leading_score: float = 0.3,
        min_edge_score: float = 0.3,
        min_overall_score: float = 0.5,
    ):
        self.min_stability_score = min_stability_score
        self.min_leading_score = min_leading_score
        self.min_edge_score = min_edge_score
        self.min_overall_score = min_overall_score

    def validate(
        self,
        df: pd.DataFrame,
        regimes: pd.DataFrame,
        fwd_bars: int = 6,
    ) -> ValidationReport:
        """
        运行完整验证

        Args:
            df:       OHLCV DataFrame
            regimes:  regime DataFrame (columns: regime, strength, volatility, confidence)
            fwd_bars: 前瞻 bars 数 (用于领先性验证)

        Returns:
            ValidationReport
        """
        report = ValidationReport()

        # 1. 稳定性
        stability = self._check_stability(regimes)
        report.avg_regime_duration = stability['avg_duration']
        report.flip_frequency = stability['flip_freq']
        report.stability_score = stability['score']

        # 2. 领先性
        leading = self._check_leading(df, regimes, fwd_bars)
        report.regime_leading_score = leading['score']
        report.transition_matrix = leading['transition_matrix']

        # 3. 边际分离
        edge = self._check_edge_separation(df, regimes)
        report.return_separation = edge['return_stats']
        report.separation_p_value = edge['p_value']
        report.edge_score = edge['score']

        # 综合评分
        report.overall_score = (
            report.stability_score * 0.3 +
            report.regime_leading_score * 0.3 +
            report.edge_score * 0.4
        )
        report.passed = (
            report.stability_score >= self.min_stability_score and
            report.regime_leading_score >= self.min_leading_score and
            report.edge_score >= self.min_edge_score and
            report.overall_score >= self.min_overall_score
        )

        return report

    def _check_stability(self, regimes: pd.DataFrame) -> Dict:
        """
        检查 regime 稳定性

        稳定性 = regime 不应该频繁切换
        - 平均持续时间越长越好
        - flip 频率越低越好
        """
        regime_series = regimes['state'].values
        n = len(regime_series)

        # 计算每个 regime 的持续时间
        durations = []
        current_regime = regime_series[0]
        current_duration = 1

        for i in range(1, n):
            if regime_series[i] == current_regime:
                current_duration += 1
            else:
                durations.append(current_duration)
                current_regime = regime_series[i]
                current_duration = 1
        durations.append(current_duration)

        avg_duration = np.mean(durations) if durations else 0
        flip_count = len(durations) - 1
        flip_freq = flip_count / n * 100 if n > 0 else 0

        # 评分: 平均持续 10 bars 以上得满分, 2 bars 以下得 0 分
        score = min(max((avg_duration - 2) / 8, 0), 1)

        return {
            'avg_duration': avg_duration,
            'flip_freq': flip_freq,
            'score': score,
        }

    def _check_leading(
        self,
        df: pd.DataFrame,
        regimes: pd.DataFrame,
        fwd_bars: int,
    ) -> Dict:
        """
        检查 regime 领先性

        领先性 = regime change 是否提前于 major price move
        方法: 计算 regime 转换后的前瞻收益分布
        """
        close = df['close'].values
        regime_vals = regimes['state'].values
        n = len(regime_vals)

        # 计算前瞻收益
        fwd_returns = np.full(n, np.nan)
        for i in range(n - fwd_bars):
            fwd_returns[i] = (close[i + fwd_bars] / close[i] - 1)

        # 计算 regime 转换矩阵
        transitions = {}
        for i in range(1, n):
            prev_r = regime_vals[i - 1]
            curr_r = regime_vals[i]
            key = (prev_r, curr_r)
            if key not in transitions:
                transitions[key] = []
            if not np.isnan(fwd_returns[i]):
                transitions[key].append(fwd_returns[i])

        # 计算转换后的平均收益
        transition_matrix = {}
        for (prev, curr), returns in transitions.items():
            if len(returns) >= 5:
                transition_matrix[f"{prev}->{curr}"] = {
                    'mean_return': np.mean(returns),
                    'std_return': np.std(returns),
                    'count': len(returns),
                }

        # 领先性评分: 趋势转换后的收益是否显著
        trend_transitions = []
        for key, stats_dict in transition_matrix.items():
            if 'trend' in key and 'trend' in key.split('->')[1]:
                # trend -> trend 转换
                if abs(stats_dict['mean_return']) > 0.005:  # 0.5% 以上
                    trend_transitions.append(abs(stats_dict['mean_return']))

        score = np.mean(trend_transitions) / 0.02 if trend_transitions else 0
        score = min(max(score, 0), 1)

        return {
            'score': score,
            'transition_matrix': transition_matrix,
        }

    def _check_edge_separation(
        self,
        df: pd.DataFrame,
        regimes: pd.DataFrame,
    ) -> Dict:
        """
        检查边际分离

        边际分离 = 不同 regime 的收益分布是否显著不同
        方法: ANOVA 检验
        """
        close = df['close'].values
        regime_vals = regimes['state'].values
        n = len(regime_vals)

        # 计算 bar-to-bar 收益
        returns = np.diff(close) / close[:-1]
        regime_vals = regime_vals[1:]  # 对齐

        # 按 regime 分组
        regime_returns = {}
        for i in range(len(returns)):
            r = regime_vals[i]
            if r not in regime_returns:
                regime_returns[r] = []
            if not np.isnan(returns[i]):
                regime_returns[r].append(returns[i])

        # 统计
        return_stats = {}
        for r, rets in regime_returns.items():
            if len(rets) >= 10:
                return_stats[r] = {
                    'mean': np.mean(rets),
                    'std': np.std(rets),
                    'n': len(rets),
                    'sharpe': np.mean(rets) / np.std(rets) * np.sqrt(2190) if np.std(rets) > 0 else 0,
                }

        # ANOVA 检验
        groups = [rets for rets in regime_returns.values() if len(rets) >= 10]
        if len(groups) >= 2:
            f_stat, p_value = stats.f_oneway(*groups)
        else:
            p_value = 1.0

        # 评分: p-value 越小越好
        score = max(0, 1 - p_value * 10)  # p < 0.1 得分 > 0
        score = min(score, 1)

        return {
            'return_stats': return_stats,
            'p_value': p_value,
            'score': score,
        }


def run_validation(
    df: pd.DataFrame,
    detector=None,
    fwd_bars: int = 6,
) -> ValidationReport:
    """
    运行 regime 验证 (便捷函数)

    Args:
        df:        OHLCV DataFrame
        detector:  RegimeDetector 实例 (可选)
        fwd_bars:  前瞻 bars 数

    Returns:
        ValidationReport
    """
    from .market_regime import RegimeDetector, detect_regime_series

    if detector is None:
        detector = RegimeDetector()

    regimes = detect_regime_series(df, detector)
    validator = RegimeValidator()
    return validator.validate(df, regimes, fwd_bars)
