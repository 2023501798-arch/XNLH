"""
Factor Quality Check

新因子准入标准:
1. 与 Barra 风险因子低相关 (不是风险代理)
2. 与因子库已有因子低相关 (不是重复)
3. IC 显著
4. 信息比率 (ICIR) 达标
5. 年度稳定性达标

用法:
    from research.tests.factor_quality_check import FactorQualityChecker
    checker = FactorQualityChecker()
    result = checker.check(new_factor, barra_factors, library_factors, fwd_returns)
"""

import pandas as pd
import numpy as np
from scipy import stats
from typing import Dict, List, Optional
from dataclasses import dataclass


@dataclass
class QualityResult:
    """因子质量检查结果"""
    # IC
    ic: float
    ic_p: float
    icir: float

    # 相关性
    max_barra_corr: float
    max_barra_factor: str
    max_library_corr: float
    max_library_factor: str

    # 稳定性
    yearly_positive: int
    yearly_total: int
    yearly_stability: float

    # 综合
    passes: Dict[str, bool]
    all_pass: bool

    @property
    def summary(self) -> str:
        lines = [
            f'IC: {self.ic:+.4f} (p={self.ic_p:.4f})',
            f'ICIR: {self.icir:.3f}',
            f'Max Barra Corr: {self.max_barra_corr:+.3f} ({self.max_barra_factor})',
            f'Max Library Corr: {self.max_library_corr:+.3f} ({self.max_library_factor})',
            f'Yearly Stability: {self.yearly_positive}/{self.yearly_total} ({self.yearly_stability:.0%})',
        ]
        for name, passed in self.passes.items():
            s = 'PASS' if passed else 'FAIL'
            lines.append(f'{s}: {name}')
        return '\n'.join(lines)


class FactorQualityChecker:
    """因子质量检查器"""

    def __init__(
        self,
        min_ic: float = 0.03,           # 最低 IC 绝对值
        max_ic_p: float = 0.05,          # IC p-value 上限
        min_icir: float = 0.5,           # 最低 ICIR
        max_barra_corr: float = 0.3,     # 与 Barra 因子最大相关性
        max_library_corr: float = 0.5,   # 与因子库最大相关性
        min_yearly_stability: float = 0.6,  # 年度稳定性
    ):
        self.min_ic = min_ic
        self.max_ic_p = max_ic_p
        self.min_icir = min_icir
        self.max_barra_corr = max_barra_corr
        self.max_library_corr = max_library_corr
        self.min_yearly_stability = min_yearly_stability

    def check(
        self,
        new_factor: pd.Series,
        fwd_returns: pd.Series,
        barra_factors: pd.DataFrame = None,
        library_factors: pd.DataFrame = None,
        years: pd.Series = None,
    ) -> QualityResult:
        """
        检查新因子质量

        Args:
            new_factor: 新因子值
            fwd_returns: 前瞻收益
            barra_factors: Barra 风险因子 DataFrame
            library_factors: 因子库已有因子 DataFrame
            years: 年份 Series (用于年度稳定性)

        Returns:
            QualityResult
        """
        # 1. IC
        valid = pd.concat([new_factor, fwd_returns], axis=1).dropna()
        valid.columns = ['factor', 'fwd']
        if len(valid) < 50:
            return self._fail_result('Insufficient data')

        ic, ic_p = stats.spearmanr(valid['factor'], valid['fwd'])

        # 2. ICIR (简化: 前半/后半)
        half = len(valid) // 2
        ic1, _ = stats.spearmanr(valid['factor'].iloc[:half], valid['fwd'].iloc[:half])
        ic2, _ = stats.spearmanr(valid['factor'].iloc[half:], valid['fwd'].iloc[half:])
        ic_std = abs(ic1 - ic2) / 2
        icir = abs(ic) / (ic_std + 1e-10)

        # 3. Barra 相关性
        max_barra_corr = 0
        max_barra_name = 'N/A'
        if barra_factors is not None:
            for col in barra_factors.columns:
                aligned = pd.concat([new_factor, barra_factors[col]], axis=1).dropna()
                if len(aligned) < 50:
                    continue
                r, _ = stats.spearmanr(aligned.iloc[:, 0], aligned.iloc[:, 1])
                if abs(r) > abs(max_barra_corr):
                    max_barra_corr = r
                    max_barra_name = col

        # 4. 因子库相关性
        max_lib_corr = 0
        max_lib_name = 'N/A'
        if library_factors is not None:
            for col in library_factors.columns:
                aligned = pd.concat([new_factor, library_factors[col]], axis=1).dropna()
                if len(aligned) < 50:
                    continue
                r, _ = stats.spearmanr(aligned.iloc[:, 0], aligned.iloc[:, 1])
                if abs(r) > abs(max_lib_corr):
                    max_lib_corr = r
                    max_lib_name = col

        # 5. 年度稳定性
        yr_pos = 0
        yr_total = 0
        if years is not None:
            valid_yr = valid.copy()
            if isinstance(years, pd.Series):
                valid_yr['year'] = years.loc[valid.index]
            else:
                valid_yr['year'] = pd.Series(valid.index).apply(lambda x: x.year).values
            for yr in valid_yr['year'].unique():
                yr_data = valid_yr[valid_yr['year'] == yr]
                if len(yr_data) < 20:
                    continue
                yr_ic, _ = stats.spearmanr(yr_data['factor'], yr_data['fwd'])
                yr_total += 1
                if np.sign(yr_ic) == np.sign(ic):
                    yr_pos += 1
        yr_stability = yr_pos / yr_total if yr_total > 0 else 0

        # 6. 判断
        passes = {
            'IC': abs(ic) >= self.min_ic and ic_p <= self.max_ic_p,
            'ICIR': icir >= self.min_icir,
            'Barra Independence': abs(max_barra_corr) <= self.max_barra_corr,
            'Library Independence': abs(max_lib_corr) <= self.max_library_corr,
            'Yearly Stability': yr_stability >= self.min_yearly_stability,
        }

        return QualityResult(
            ic=ic, ic_p=ic_p, icir=icir,
            max_barra_corr=max_barra_corr, max_barra_factor=max_barra_name,
            max_library_corr=max_lib_corr, max_library_factor=max_lib_name,
            yearly_positive=yr_pos, yearly_total=yr_total,
            yearly_stability=yr_stability,
            passes=passes,
            all_pass=all(passes.values()),
        )

    def _fail_result(self, reason: str) -> QualityResult:
        return QualityResult(
            ic=0, ic_p=1, icir=0,
            max_barra_corr=0, max_barra_factor='N/A',
            max_library_corr=0, max_library_factor='N/A',
            yearly_positive=0, yearly_total=0, yearly_stability=0,
            passes={'data': False}, all_pass=False,
        )
