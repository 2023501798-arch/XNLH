"""
数理统计验证模块

为因子验证提供概率论和数理统计工具:
1. 条件概率 P(涨|触发)
2. 贝叶斯后验
3. 似然比检验
4. Bootstrap 置信区间
5. Wilcoxon 非参数检验
6. Mann-Whitney U 检验
7. 效应量 Cohen's d
8. 统计功效分析

用法:
    from research.tests.stat_validation import StatValidation
    sv = StatValidation()
    report = sv.full_report(returns_cond, returns_all)
"""

import numpy as np
import pandas as pd
from scipy import stats
from typing import Dict, Optional
from dataclasses import dataclass


@dataclass
class StatReport:
    """统计验证报告"""
    # 条件概率
    p_up_cond: float        # P(涨|触发)
    p_up_base: float        # P(涨) 基准率
    ci_low: float           # 95% CI 下界
    ci_high: float          # 95% CI 上界

    # 贝叶斯
    bayesian_posterior: float
    bayesian_ci_low: float
    bayesian_ci_high: float

    # 假设检验
    lr_stat: float          # 似然比统计量
    lr_p: float             # 似然比 p 值
    wilcoxon_p: float       # Wilcoxon p 值
    mannwhitney_p: float    # Mann-Whitney p 值

    # 效应量
    cohens_d: float
    effect_size: str        # 'negligible' / 'small' / 'medium' / 'large'

    # 期望收益
    e_return: float
    e_win: float
    e_loss: float
    win_loss_ratio: float

    # 蒙特卡洛
    mc_p_value: float       # 条件 > 随机的概率

    # 功效
    power_n_needed: int     # 达到 80% 功效所需样本
    actual_n: int

    @property
    def all_pass(self) -> bool:
        """是否全部通过"""
        return (
            self.ci_low > 0 and
            self.lr_p < 0.05 and
            self.wilcoxon_p < 0.05 and
            self.mannwhitney_p < 0.05 and
            self.e_return > 0
        )

    @property
    def confidence_level(self) -> str:
        """信心等级"""
        passes = sum([
            self.ci_low > 0,
            self.lr_p < 0.05,
            self.wilcoxon_p < 0.05,
            self.mannwhitney_p < 0.05,
            self.mc_p_value > 0.95,
        ])
        if passes >= 5:
            return 'HIGH'
        elif passes >= 3:
            return 'MEDIUM'
        else:
            return 'LOW'


class StatValidation:
    """数理统计验证器"""

    def __init__(self, cost_pct: float = 0.14, n_bootstrap: int = 10000):
        self.cost_pct = cost_pct
        self.n_bootstrap = n_bootstrap

    def full_report(
        self,
        returns_cond: np.ndarray,
        returns_all: np.ndarray,
        alpha: float = 0.05,
    ) -> StatReport:
        """
        完整统计验证报告

        Args:
            returns_cond: 条件触发后的收益 (%), 已扣成本
            returns_all: 所有时间段的收益 (%), 用于基准率
            alpha: 显著性水平

        Returns:
            StatReport
        """
        # 条件概率
        p_up_cond = (returns_cond > 0).mean()
        p_up_base = (returns_all > 0).mean()
        n = len(returns_cond)

        # 二项分布置信区间
        se = np.sqrt(p_up_cond * (1 - p_up_cond) / n)
        ci_low = p_up_cond - 1.96 * se
        ci_high = p_up_cond + 1.96 * se

        # 贝叶斯后验 (Beta-Binomial)
        alpha_post = 1 + (returns_cond > 0).sum()
        beta_post = 1 + (returns_cond <= 0).sum()
        bayesian_post = alpha_post / (alpha_post + beta_post)
        bayesian_ci_low = stats.beta.ppf(0.025, alpha_post, beta_post)
        bayesian_ci_high = stats.beta.ppf(0.975, alpha_post, beta_post)

        # 似然比检验
        k = (returns_cond > 0).sum()
        ll_h0 = k * np.log(0.5) + (n - k) * np.log(0.5)
        p_mle = k / n
        ll_h1 = k * np.log(p_mle + 1e-10) + (n - k) * np.log(1 - p_mle + 1e-10)
        lr_stat = 2 * (ll_h1 - ll_h0)
        lr_p = 1 - stats.chi2.cdf(lr_stat, df=1)

        # Wilcoxon 符号秩检验
        try:
            _, wilcoxon_p = stats.wilcoxon(returns_cond, alternative='greater')
        except ValueError:
            wilcoxon_p = 1.0

        # Mann-Whitney U 检验
        try:
            _, mannwhitney_p = stats.mannwhitneyu(
                returns_cond, returns_all, alternative='greater'
            )
        except ValueError:
            mannwhitney_p = 1.0

        # 效应量 Cohen's d
        pooled_std = np.sqrt((returns_cond.std()**2 + returns_all.std()**2) / 2)
        cohens_d = (returns_cond.mean() - returns_all.mean()) / (pooled_std + 1e-10)
        if abs(cohens_d) < 0.2:
            effect_size = 'negligible'
        elif abs(cohens_d) < 0.5:
            effect_size = 'small'
        elif abs(cohens_d) < 0.8:
            effect_size = 'medium'
        else:
            effect_size = 'large'

        # 期望收益
        wins = returns_cond[returns_cond > 0]
        losses = returns_cond[returns_cond <= 0]
        e_return = returns_cond.mean()
        e_win = wins.mean() if len(wins) > 0 else 0
        e_loss = losses.mean() if len(losses) > 0 else 0
        wl_ratio = abs(e_win / e_loss) if e_loss != 0 else float('inf')

        # 蒙特卡洛
        mc_p = self._monte_carlo(returns_cond, returns_all)

        # 统计功效
        power_n = self._power_analysis(p_up_cond, p_up_base, alpha)

        return StatReport(
            p_up_cond=p_up_cond,
            p_up_base=p_up_base,
            ci_low=ci_low,
            ci_high=ci_high,
            bayesian_posterior=bayesian_post,
            bayesian_ci_low=bayesian_ci_low,
            bayesian_ci_high=bayesian_ci_high,
            lr_stat=lr_stat,
            lr_p=lr_p,
            wilcoxon_p=wilcoxon_p,
            mannwhitney_p=mannwhitney_p,
            cohens_d=cohens_d,
            effect_size=effect_size,
            e_return=e_return,
            e_win=e_win,
            e_loss=e_loss,
            win_loss_ratio=wl_ratio,
            mc_p_value=mc_p,
            power_n_needed=power_n,
            actual_n=n,
        )

    def _monte_carlo(self, returns_cond, returns_all) -> float:
        """蒙特卡洛模拟: 条件交易 > 随机交易的概率"""
        np.random.seed(42)
        n = len(returns_cond)
        random_means = []
        for _ in range(self.n_bootstrap):
            idx = np.random.choice(len(returns_all), size=n, replace=True)
            random_means.append(returns_all[idx].mean())
        random_means = np.array(random_means)
        return (returns_cond.mean() > random_means).mean()

    def _power_analysis(self, p1, p0, alpha) -> int:
        """计算达到 80% 功效所需样本量"""
        if p1 <= p0:
            return float('inf')
        z_alpha = stats.norm.ppf(1 - alpha)
        z_beta = stats.norm.ppf(0.8)
        n = (z_alpha * np.sqrt(p0 * (1 - p0)) + z_beta * np.sqrt(p1 * (1 - p1)))**2 / (p1 - p0)**2
        return int(np.ceil(n))

    def conditional_ic_test(
        self,
        feature: pd.Series,
        forward_returns: pd.Series,
        trigger_mask: pd.Series,
        min_samples: int = 30,
    ) -> Dict:
        """
        条件 IC 测试 (用于 Event/Conditional Alpha)

        只在触发条件下计算 IC, 而非全样本。

        Args:
            feature: 特征序列
            forward_returns: 前瞻收益序列
            trigger_mask: 触发条件 (bool Series)
            min_samples: 最小样本量

        Returns:
            dict: ic, p_value, n, event_positive_rate
        """
        # 只取触发后的样本
        triggered_feature = feature[trigger_mask]
        triggered_fwd = forward_returns[trigger_mask]

        valid = pd.concat([triggered_feature, triggered_fwd], axis=1).dropna()
        if len(valid) < min_samples:
            return None

        x, y = valid.iloc[:, 0], valid.iloc[:, 1]
        if x.std() < 1e-10:
            return None

        ic, p_value = stats.spearmanr(x, y)
        event_positive_rate = (y > 0).mean()

        return {
            'ic': round(ic, 4),
            'p_value': round(p_value, 6),
            'n': len(valid),
            'event_positive_rate': round(event_positive_rate, 4),
        }

    def event_stability_test(
        self,
        event_returns: np.ndarray,
        years: np.ndarray,
        min_years: int = 3,
    ) -> Dict:
        """
        事件稳定性测试 (年度正收益率)

        Args:
            event_returns: 事件收益数组 (%)
            years: 对应年份数组
            min_years: 最少年数

        Returns:
            dict: positive_years, total_years, stability, yearly_data
        """
        yearly_data = {}
        for year in np.unique(years):
            mask = years == year
            rets = event_returns[mask]
            if len(rets) < 3:
                continue
            yearly_data[int(year)] = {
                'mean': rets.mean(),
                'wr': (rets > 0).mean(),
                'n': len(rets),
            }

        if len(yearly_data) < min_years:
            return None

        positive_years = sum(1 for d in yearly_data.values() if d['mean'] > 0)
        total_years = len(yearly_data)

        return {
            'positive_years': positive_years,
            'total_years': total_years,
            'stability': positive_years / total_years,
            'yearly_data': yearly_data,
        }

    def format_report(self, report: StatReport, name: str = 'Factor') -> str:
        """格式化报告"""
        lines = [
            '=' * 60,
            f'  数理统计验证: {name}',
            '=' * 60,
            '',
            '  1. 条件概率',
            f'     P(涨|触发) = {report.p_up_cond:.1%}  (基准: {report.p_up_base:.1%})',
            f'     95% CI: [{report.ci_low:.1%}, {report.ci_high:.1%}]',
            f'     CI > 50%: {"YES ✅" if report.ci_low > 0.5 else "NO ❌"}',
            '',
            '  2. 贝叶斯后验',
            f'     P(涨|触发) = {report.bayesian_posterior:.1%}',
            f'     95% CI: [{report.bayesian_ci_low:.1%}, {report.bayesian_ci_high:.1%}]',
            '',
            '  3. 假设检验',
            f'     似然比:    LR={report.lr_stat:.2f}, p={report.lr_p:.4f} {"✅" if report.lr_p < 0.05 else "❌"}',
            f'     Wilcoxon:  p={report.wilcoxon_p:.4f} {"✅" if report.wilcoxon_p < 0.05 else "❌"}',
            f'     Mann-U:    p={report.mannwhitney_p:.4f} {"✅" if report.mannwhitney_p < 0.05 else "❌"}',
            '',
            '  4. 效应量',
            f'     Cohen\'s d = {report.cohens_d:+.3f} ({report.effect_size})',
            '',
            '  5. 期望收益',
            f'     E[收益] = {report.e_return:+.3f}%',
            f'     E[赢] = {report.e_win:+.3f}%,  E[输] = {report.e_loss:+.3f}%',
            f'     盈亏比 = {report.win_loss_ratio:.2f}x',
            '',
            '  6. 蒙特卡洛',
            f'     条件 > 随机 概率: {report.mc_p_value:.1%}',
            '',
            '  7. 统计功效',
            f'     所需样本: {report.power_n_needed} (现有: {report.actual_n})',
            f'     功效充足: {"YES ✅" if report.actual_n >= report.power_n_needed else "NO ❌"}',
            '',
            f'  综合评估: {report.confidence_level}',
            f'  全部通过: {"YES ✅" if report.all_pass else "NO ❌"}',
            '=' * 60,
        ]
        return '\n'.join(lines)
