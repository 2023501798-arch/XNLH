"""
Event Bootstrap Validator

适用于事件驱动 Alpha (BTC Crash, FOMC, ETF 等)。
不适合连续信号 (ret_6h, RSI) — 那些用 Walk-Forward。

方法:
1. Event Bootstrap: 从所有事件中重采样 N 次
2. Leave-One-Event-Out: 每次去掉一个事件
3. Event Density: 事件数 vs OOS 方差

用法:
    from validators.event.event_bootstrap import EventBootstrapValidator
    v = EventBootstrapValidator()
    report = v.validate(events_returns)
"""

import numpy as np
from scipy import stats
from typing import Dict, List, Tuple
from dataclasses import dataclass


@dataclass
class EventBootstrapReport:
    """Event Bootstrap 验证报告"""
    # 基本统计
    n_events: int
    mean_return: float
    win_rate: float

    # Bootstrap
    bootstrap_mean: float
    bootstrap_std: float
    bootstrap_ci_low: float
    bootstrap_ci_high: float
    bootstrap_p: float  # mean > 0 的概率

    # Leave-One-Event-Out
    loo_mean: float
    loo_std: float
    loo_positive_pct: float  # LOO 结果 > 0 的比例

    # Event Density
    min_events_for_stability: int  # 方差降到可接受水平所需事件数

    @property
    def all_pass(self) -> bool:
        return (
            self.bootstrap_ci_low > 0 and
            self.bootstrap_p > 0.95 and
            self.loo_positive_pct > 0.6
        )

    @property
    def confidence_level(self) -> str:
        passes = sum([
            self.bootstrap_ci_low > 0,
            self.bootstrap_p > 0.95,
            self.loo_positive_pct > 0.6,
            self.win_rate > 0.52,
        ])
        if passes >= 4:
            return 'HIGH'
        elif passes >= 2:
            return 'MEDIUM'
        return 'LOW'


class EventBootstrapValidator:
    """Event Bootstrap 验证器"""

    def __init__(self, n_bootstrap: int = 10000, seed: int = 42):
        self.n_bootstrap = n_bootstrap
        self.seed = seed

    def validate(self, event_returns: np.ndarray) -> EventBootstrapReport:
        """
        验证事件驱动 Alpha

        Args:
            event_returns: 每个事件的收益 (%) 数组

        Returns:
            EventBootstrapReport
        """
        n = len(event_returns)
        mean_ret = event_returns.mean()
        win_rate = (event_returns > 0).mean()

        # 1. Bootstrap
        np.random.seed(self.seed)
        boot_means = []
        for _ in range(self.n_bootstrap):
            sample = np.random.choice(event_returns, size=n, replace=True)
            boot_means.append(sample.mean())
        boot_means = np.array(boot_means)

        boot_mean = boot_means.mean()
        boot_std = boot_means.std()
        ci_low = np.percentile(boot_means, 2.5)
        ci_high = np.percentile(boot_means, 97.5)
        boot_p = (boot_means > 0).mean()

        # 2. Leave-One-Event-Out
        loo_means = []
        for i in range(n):
            loo_sample = np.delete(event_returns, i)
            loo_means.append(loo_sample.mean())
        loo_means = np.array(loo_means)

        loo_mean = loo_means.mean()
        loo_std = loo_means.std()
        loo_positive = (loo_means > 0).mean()

        # 3. Event Density (多少事件才够稳定)
        min_events = self._find_min_events(event_returns)

        return EventBootstrapReport(
            n_events=n,
            mean_return=mean_ret,
            win_rate=win_rate,
            bootstrap_mean=boot_mean,
            bootstrap_std=boot_std,
            bootstrap_ci_low=ci_low,
            bootstrap_ci_high=ci_high,
            bootstrap_p=boot_p,
            loo_mean=loo_mean,
            loo_std=loo_std,
            loo_positive_pct=loo_positive,
            min_events_for_stability=min_events,
        )

    def _find_min_events(self, event_returns: np.ndarray) -> int:
        """找到方差降到可接受水平所需的最小事件数"""
        np.random.seed(self.seed)
        for n in [5, 10, 15, 20, 25, 30, 40, 50]:
            vars = []
            for _ in range(1000):
                sample = np.random.choice(event_returns, size=n, replace=True)
                vars.append(np.array(sample).mean())
            std = np.array(vars).std()
            if std < 1.0:  # 方差阈值: std < 1%
                return n
        return 50

    def format_report(self, report: EventBootstrapReport, name: str = 'Event Alpha') -> str:
        """格式化报告"""
        lines = [
            '=' * 60,
            f'  Event Bootstrap Validation: {name}',
            '=' * 60,
            '',
            f'  Events: {report.n_events}',
            f'  Mean Return: {report.mean_return:+.3f}%',
            f'  Win Rate: {report.win_rate:.1%}',
            '',
            '  Bootstrap (10000 resamples):',
            f'    Mean: {report.bootstrap_mean:+.3f}%',
            f'    Std: {report.bootstrap_std:.3f}%',
            f'    95% CI: [{report.bootstrap_ci_low:+.3f}%, {report.bootstrap_ci_high:+.3f}%]',
            f'    P(mean > 0): {report.bootstrap_p:.1%} {"✅" if report.bootstrap_p > 0.95 else "❌"}',
            '',
            '  Leave-One-Event-Out:',
            f'    Mean: {report.loo_mean:+.3f}%',
            f'    Std: {report.loo_std:.3f}%',
            f'    Positive: {report.loo_positive_pct:.1%} {"✅" if report.loo_positive_pct > 0.6 else "❌"}',
            '',
            f'  Min Events for Stability: {report.min_events_for_stability}',
            '',
            f'  Confidence: {report.confidence_level}',
            f'  All Pass: {"YES ✅" if report.all_pass else "NO ❌"}',
            '=' * 60,
        ]
        return '\n'.join(lines)
