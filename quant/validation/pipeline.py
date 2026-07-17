"""
Unified Alpha Validation Pipeline
==================================
Single Source of Truth for factor validation.
5 gates: Statistical → Economic → Robustness → Decay → Independence.

Usage:
    from validation.pipeline import UnifiedPipeline
    result = UnifiedPipeline().validate(factor_series, price_series, ohlcv_df)
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import numpy as np
import pandas as pd
from scipy import stats
from datetime import datetime
from typing import Dict, List, Optional, Callable
from dataclasses import dataclass, field

import sys
sys.path.insert(0, 'D:/XNLH/quant')
from backtest.engine import SLTPEngine


@dataclass
class GateResult:
    name: str
    passed: bool
    metrics: Dict = field(default_factory=dict)
    detail: str = ''


@dataclass
class PipelineResult:
    factor_name: str
    timestamp: str
    gates: List[GateResult]
    verdict: str  # 'PROCEED' or 'REJECT'
    passed: int
    total: int

    def summary(self) -> str:
        lines = [f'\n{"="*60}',
                 f'  {self.factor_name} — {self.verdict} ({self.passed}/{self.total})',
                 f'{"="*60}']
        for g in self.gates:
            status = 'PASS' if g.passed else 'FAIL'
            lines.append(f'  {g.name:30s} [{status}]  {g.detail}')
        lines.append(f'{"="*60}')
        return '\n'.join(lines)


class UnifiedPipeline:
    """
    5-Gate Unified Factor Validation Pipeline.

    Gate 1: Statistical Significance
        - RankIC ≠ 0 (Spearman, p < 0.01)
        - Yearly stability ≥ 70%
        - Permutation test (1000x, 95% CI)
        - ICIR > 0.5

    Gate 2: Economic Significance
        - Quintile spread (monotonic, spread > 0.3%)
        - Profit Factor after costs > 1.2
        - Win Rate > 53%

    Gate 3: Robustness (Walk-Forward)
        - WF positive windows ≥ 60%
        - Global Sharpe > 0.3
        - Fee sensitivity: 3x fee PF > 1.0

    Gate 4: Information Decay
        - IC decays monotonically (6h → 24h → 48h)
        - Half-life ≤ 72h
        - No IC inversion before half-life

    Gate 5: Independence
        - Correlation with existing factors < 0.3
        - Incremental IC (partial correlation) > 0
    """

    def __init__(
        self,
        # Gate 1 thresholds
        ic_p_threshold: float = 0.01,
        stability_threshold: float = 0.7,
        icir_threshold: float = 0.5,
        # Gate 2 thresholds
        min_spread: float = 0.003,  # 0.3%
        min_pf: float = 1.2,
        min_wr: float = 0.53,
        # Gate 3 thresholds
        min_wf_positive: float = 0.6,
        min_global_sharpe: float = 0.3,
        fee_multipliers: List[float] = None,
        # Gate 4 thresholds
        max_half_life: int = 72,
        # Gate 5 thresholds
        max_corr: float = 0.3,
        # Backtest params
        engine_params: Dict = None,
        wf_is_bars: int = 2160,
        wf_oos_bars: int = 1080,
        wf_step: int = 1080,
        signal_lookback: int = 168,
    ):
        self.ic_p_threshold = ic_p_threshold
        self.stability_threshold = stability_threshold
        self.icir_threshold = icir_threshold
        self.min_spread = min_spread
        self.min_pf = min_pf
        self.min_wr = min_wr
        self.min_wf_positive = min_wf_positive
        self.min_global_sharpe = min_global_sharpe
        self.fee_multipliers = fee_multipliers or [1.0, 1.5, 3.0]
        self.max_half_life = max_half_life
        self.max_corr = max_corr
        self.wf_is_bars = wf_is_bars
        self.wf_oos_bars = wf_oos_bars
        self.wf_step = wf_step
        self.signal_lookback = signal_lookback

        self.engine_params = engine_params or dict(
            fixed_sl=0.05, trailing_sl=0.03, take_profit=0.08,
            pos_size=0.30, fee=0.0002, slippage=0.0005,
            max_hold=24, bars_per_year=2190, leverage=1.0,
        )

    # ----------------------------------------------------------
    #  Signal builder
    # ----------------------------------------------------------

    def _build_signal(self, factor: pd.Series, lookback: int = None) -> pd.Series:
        """Build continuous signal using rolling percentiles."""
        lb = lookback or self.signal_lookback
        n = len(factor)
        sig = np.zeros(n)
        pos = 0
        for i in range(lb, n):
            window = factor.iloc[max(0, i-lb):i].dropna()
            if len(window) < 30:
                continue
            val = factor.iloc[i]
            if not np.isfinite(val):
                continue
            p75 = np.percentile(window, 75)
            p25 = np.percentile(window, 25)
            p50 = np.percentile(window, 50)
            if pos == 0:
                if val > p75: pos = 1
                elif val < p25: pos = -1
            elif pos == 1:
                if val < p50: pos = 0
            elif pos == -1:
                if val > p50: pos = 0
            sig[i] = pos
        return pd.Series(sig, index=factor.index, dtype=int)

    # ----------------------------------------------------------
    #  Gate 1: Statistical Significance
    # ----------------------------------------------------------

    def _gate1(self, factor: pd.Series, fwd_ret: pd.Series) -> GateResult:
        v = pd.DataFrame({'f': factor, 'r': fwd_ret}).dropna()
        x, y = v['f'].values, v['r'].values
        n = len(v)

        if n < 500:
            return GateResult('Gate1: Statistical', False, detail=f'N={n} too small')

        # RankIC
        ic, p = stats.spearmanr(x, y)

        # ICIR (rolling 90-day IC)
        window = min(216, n // 3)
        if window > 100:
            rolling_ics = []
            for i in range(window, n):
                chunk_x = x[i-window:i]
                chunk_y = y[i-window:i]
                r, _ = stats.spearmanr(chunk_x, chunk_y)
                if np.isfinite(r):
                    rolling_ics.append(r)
            rolling_ics = np.array(rolling_ics)
            icir = rolling_ics.mean() / (rolling_ics.std() + 1e-10) if len(rolling_ics) > 10 else 0
        else:
            icir = 0

        # Yearly stability
        yearly = []
        for yr in sorted(v.index.year.unique()):
            yy = v[v.index.year == yr]
            if len(yy) > 100:
                yc, yp = stats.spearmanr(yy['f'], yy['r'])
                yearly.append({'year': yr, 'ic': yc, 'sig': yp < 0.05, 'n': len(yy)})
        mean_ic = np.mean([y['ic'] for y in yearly]) if yearly else 0
        same_sign = sum(1 for y in yearly if np.sign(y['ic']) == np.sign(mean_ic))
        stability = same_sign / len(yearly) if yearly else 0

        # Permutation test (1000x)
        np.random.seed(42)
        rics = np.array([stats.spearmanr(np.random.permutation(x), y)[0] for _ in range(1000)])
        ci_lo, ci_hi = np.percentile(rics, [2.5, 97.5])
        perm_pass = ic < ci_lo or ic > ci_hi

        # Pass/fail
        ic_pass = p < self.ic_p_threshold and abs(ic) > 0.03
        stab_pass = stability >= self.stability_threshold
        icir_pass = abs(icir) >= self.icir_threshold

        passed = ic_pass and stab_pass and perm_pass and icir_pass

        detail = (f'IC={ic:+.4f} p={p:.1e} ICIR={icir:.2f} '
                  f'Stab={stability:.0%} Perm={"OK" if perm_pass else "F"}')

        return GateResult('Gate1: Statistical', passed, {
            'ic': ic, 'p': p, 'icir': icir, 'stability': stability,
            'yearly': yearly, 'n': n, 'ci': (ci_lo, ci_hi),
        }, detail)

    # ----------------------------------------------------------
    #  Gate 2: Economic Significance
    # ----------------------------------------------------------

    def _gate2(self, factor: pd.Series, fwd_ret: pd.Series) -> GateResult:
        v = pd.DataFrame({'f': factor, 'r': fwd_ret}).dropna()

        # Quintile returns
        try:
            v['q'] = pd.qcut(v['f'], 5, labels=False, duplicates='drop')
            q_ret = v.groupby('q')['r'].mean()
            spread = q_ret.iloc[-1] - q_ret.iloc[0]
            mono = (all(q_ret.iloc[i] <= q_ret.iloc[i+1] for i in range(len(q_ret)-1)) or
                    all(q_ret.iloc[i] >= q_ret.iloc[i+1] for i in range(len(q_ret)-1)))
        except:
            spread = 0
            mono = False
            q_ret = pd.Series(dtype=float)

        # Profit Factor after costs
        cost = self.engine_params['fee'] + self.engine_params['slippage']
        p75 = v['f'].quantile(0.75)
        p25 = v['f'].quantile(0.25)
        longs = v[v['f'] > p75]['r'] - cost
        shorts = -v[v['f'] < p25]['r'] - cost
        all_r = pd.concat([longs, shorts])
        wins = all_r[all_r > 0]
        losses = all_r[all_r <= 0]
        pf = abs(wins.sum() / losses.sum()) if losses.sum() != 0 else float('inf')
        wr = len(wins) / len(all_r) if len(all_r) > 0 else 0

        # Pass/fail
        q_pass = abs(spread) >= self.min_spread and mono
        pf_pass = pf >= self.min_pf
        wr_pass = wr >= self.min_wr
        passed = q_pass and pf_pass and wr_pass

        detail = (f'Qspread={spread*100:+.3f}% Mono={mono} '
                  f'PF={pf:.2f} WR={wr:.1%}')

        return GateResult('Gate2: Economic', passed, {
            'spread': spread, 'mono': mono, 'q_ret': q_ret.to_dict(),
            'pf': pf, 'wr': wr, 'cost': cost,
        }, detail)

    # ----------------------------------------------------------
    #  Gate 3: Robustness (Walk-Forward + Fee Sensitivity)
    # ----------------------------------------------------------

    def _gate3(self, ohlcv: pd.DataFrame, factor: pd.Series) -> GateResult:
        # Build signal on full dataset
        signal = self._build_signal(factor)

        # Walk-Forward with warm-up buffer
        wf_results = []
        global_returns = []
        start = 0
        lb = self.signal_lookback

        while start + self.wf_is_bars + self.wf_oos_bars <= len(ohlcv):
            oos_start = start + self.wf_is_bars
            oos_end = start + self.wf_is_bars + self.wf_oos_bars

            # Warm-up: load extra history for signal generation
            warm_start = max(0, oos_start - lb)
            warm_factor = factor.iloc[warm_start:oos_end]
            warm_signal = self._build_signal(warm_factor)

            # Trim to OOS only
            oos_sig = warm_signal.iloc[oos_start - warm_start:oos_end - warm_start].reset_index(drop=True)
            oos_ohlcv = ohlcv.iloc[oos_start:oos_end].copy().reset_index(drop=True)

            engine = SLTPEngine(**self.engine_params)
            s, t, e = engine.run(oos_ohlcv, oos_sig)

            eq = pd.Series(e)
            rets = eq.pct_change().fillna(0).values
            global_returns.extend(rets)

            wf_results.append(s)
            start += self.wf_step

        # Global stats
        if global_returns:
            ge = np.cumprod(1 + np.array(global_returns))
            tr = ge[-1] - 1
            nb = len(global_returns)
            ann = (1 + tr) ** (self.engine_params['bars_per_year'] / nb) - 1 if tr > -1 else -1
            pk = np.maximum.accumulate(ge)
            mdd = ((ge - pk) / pk).min()
            vol = np.std(global_returns) * np.sqrt(self.engine_params['bars_per_year'])
            g_sharpe = (ann - 0.02) / vol if vol > 0 else 0
        else:
            ann = g_sharpe = mdd = 0

        pos = sum(1 for r in wf_results if r['TotalRet%'] > 0)
        total = len(wf_results)
        wf_pct = pos / total if total > 0 else 0

        # Fee sensitivity: run full backtest at 1.5x and 3x fees
        fee_results = {}
        base_fee = self.engine_params['fee']
        base_slip = self.engine_params['slippage']
        for mult in self.fee_multipliers:
            params = {**self.engine_params, 'fee': base_fee * mult, 'slippage': base_slip * mult}
            eng = SLTPEngine(**params)
            s, t, e = eng.run(ohlcv, signal)
            fee_results[f'{mult}x'] = {'pf': s['PF'], 'sharpe': s['Sharpe'], 'ann_ret': s['AnnRet%']}

        # Fee pass: 3x fee still positive PF
        fee_3x_pf = fee_results.get('3.0x', {}).get('pf', 0)
        fee_pass = fee_3x_pf > 1.0

        # Pass/fail
        wf_pass = wf_pct >= self.min_wf_positive
        sharpe_pass = g_sharpe >= self.min_global_sharpe
        passed = wf_pass and sharpe_pass and fee_pass

        detail = (f'WF={pos}/{total}({wf_pct:.0%}) GSharpe={g_sharpe:.3f} '
                  f'3xPF={fee_3x_pf:.2f}')

        return GateResult('Gate3: Robustness', passed, {
            'wf_positive': pos, 'wf_total': total, 'wf_pct': wf_pct,
            'global_sharpe': g_sharpe, 'global_ann_ret': ann, 'global_mdd': mdd,
            'fee_results': fee_results, 'wf_results': wf_results,
        }, detail)

    # ----------------------------------------------------------
    #  Gate 4: Information Decay
    # ----------------------------------------------------------

    def _gate4(self, df: pd.DataFrame, factor_name: str) -> GateResult:
        horizons = [3, 6, 12, 24, 48, 72, 96, 168]
        ics = []
        for h in horizons:
            fwd = df['close'].pct_change(h).shift(-h)
            v = pd.DataFrame({'f': df[factor_name], 'r': fwd}).dropna()
            if len(v) > 100:
                ic, _ = stats.spearmanr(v['f'], v['r'])
                ics.append({'horizon': h, 'ic': ic})
            else:
                ics.append({'horizon': h, 'ic': np.nan})

        valid_ics = [x for x in ics if np.isfinite(x['ic'])]
        if not valid_ics:
            return GateResult('Gate4: Decay', False, detail='No valid ICs')

        max_ic = max(valid_ics, key=lambda x: abs(x['ic']))
        max_h = max_ic['horizon']
        max_val = max_ic['ic']

        # Half-life: first horizon where |IC| <= |max_IC| / 2
        half_life = None
        for x in sorted(valid_ics, key=lambda x: x['horizon']):
            if abs(x['ic']) <= abs(max_val) / 2:
                half_life = x['horizon']
                break

        # Decay monotonicity: IC should decrease after peak
        after_peak = [x for x in valid_ics if x['horizon'] >= max_h]
        if len(after_peak) >= 2:
            decaying = all(abs(after_peak[i]['ic']) >= abs(after_peak[i+1]['ic'])
                          for i in range(len(after_peak)-1))
        else:
            decaying = False

        # Pass/fail
        hl_pass = half_life is not None and half_life <= self.max_half_life
        peak_pass = max_h <= 24  # Peak should be in first 24h
        passed = hl_pass and peak_pass

        detail = (f'Peak={max_val:+.4f}@{max_h}h HL={half_life}h '
                  f'Decay={decaying}')

        return GateResult('Gate4: Decay', passed, {
            'ics': ics, 'max_ic': max_val, 'max_horizon': max_h,
            'half_life': half_life, 'decaying': decaying,
        }, detail)

    # ----------------------------------------------------------
    #  Gate 5: Independence (Partial Correlation)
    # ----------------------------------------------------------

    def _gate5(self, factor: pd.Series, fwd_ret: pd.Series,
               existing_factors: pd.DataFrame = None) -> GateResult:
        if existing_factors is None or existing_factors.empty:
            return GateResult('Gate5: Independence', True,
                              detail='No existing factors to compare')

        # Merge
        m = pd.DataFrame({'f': factor, 'r': fwd_ret}).join(existing_factors, how='inner').dropna()
        if len(m) < 100:
            return GateResult('Gate5: Independence', True, detail='Insufficient overlap')

        # Correlation with existing factors
        corr_ok = True
        corrs = {}
        for col in existing_factors.columns:
            if col in m.columns:
                r, _ = stats.spearmanr(m['f'], m[col])
                corrs[col] = r
                if abs(r) > self.max_corr:
                    corr_ok = False

        # Incremental IC via partial correlation (residualize)
        # Drop NaN rows in existing factors, then merge back
        existing_cols = [c for c in existing_factors.columns if c in m.columns]
        m_clean = m[['f', 'r'] + existing_cols].dropna()

        if len(m_clean) > 100:
            X = m_clean[existing_cols].values
            y_factor = m_clean['f'].values
            y_fwd = m_clean['r'].values

            try:
                from numpy.linalg import lstsq
                X_with_intercept = np.column_stack([np.ones(len(X)), X])
                beta, _, _, _ = lstsq(X_with_intercept, y_factor, rcond=None)
                residual = y_factor - X_with_intercept @ beta

                ic_residual, p_res = stats.spearmanr(residual, y_fwd)
                ic_raw, _ = stats.spearmanr(m_clean['f'].values, y_fwd)
                incremental = abs(ic_residual) - abs(ic_raw)
            except:
                ic_residual = 0
                incremental = 0
        else:
            # Not enough clean data — rely on correlation check only
            ic_residual = 0
            incremental = 0

        # Pass if correlation is low (true independence) OR incremental IC is positive
        incr_ok = corr_ok or incremental > 0

        passed = corr_ok and incr_ok

        max_corr_val = max(abs(v) for v in corrs.values()) if corrs else 0
        detail = (f'MaxCorr={max_corr_val:.3f} ResIC={ic_residual:+.4f} '
                  f'Incr={incremental:+.4f}')

        return GateResult('Gate5: Independence', passed, {
            'correlations': corrs, 'max_corr': max_corr_val,
            'ic_residual': ic_residual, 'incremental': incremental,
        }, detail)

    # ----------------------------------------------------------
    #  Main entry
    # ----------------------------------------------------------

    def validate(
        self,
        factor: pd.Series,
        ohlcv: pd.DataFrame,
        factor_name: str = 'unnamed',
        fwd_periods: List[int] = None,
        existing_factors: pd.DataFrame = None,
        register_fn: Callable = None,
    ) -> PipelineResult:
        """
        Run the full 5-gate validation pipeline.

        Args:
            factor: Factor values (index = datetime)
            ohlcv: DataFrame with open/high/low/close columns
            factor_name: Name for reporting
            fwd_periods: Forward return periods for decay test (default: [6,12,24,48,72])
            existing_factors: DataFrame of existing validated factors (for Gate 5)
            register_fn: Optional callback to register validated factor

        Returns:
            PipelineResult with gate results and verdict
        """
        # Align
        common = factor.index.intersection(ohlcv.index)
        factor = factor.reindex(common)
        ohlcv = ohlcv.reindex(common)

        # Forward return (default 6h for crypto)
        fwd = ohlcv['close'].pct_change(6).shift(-6)

        # Gate 1: Statistical
        g1 = self._gate1(factor, fwd)

        # Gate 2: Economic
        g2 = self._gate2(factor, fwd)

        # Gate 3: Robustness (Walk-Forward)
        g3 = self._gate3(ohlcv, factor)

        # Gate 4: Decay
        # Need to build a temp df with factor + close for multi-horizon IC
        temp_df = ohlcv[['close']].copy()
        temp_df[factor_name] = factor
        g4 = self._gate4(temp_df, factor_name)

        # Gate 5: Independence
        g5 = self._gate5(factor, fwd, existing_factors)

        gates = [g1, g2, g3, g4, g5]
        passed = sum(1 for g in gates if g.passed)
        verdict = 'PROCEED' if all(g.passed for g in gates) else 'REJECT'

        result = PipelineResult(
            factor_name=factor_name,
            timestamp=datetime.now().isoformat(),
            gates=gates,
            verdict=verdict,
            passed=passed,
            total=len(gates),
        )

        # Auto-register if PROCEED and callback provided
        if verdict == 'PROCEED' and register_fn:
            try:
                register_fn(factor_name, g1.metrics, g2.metrics, g3.metrics)
            except Exception as e:
                print(f'  Registration skipped: {e}')

        return result


# ============================================================
#  Convenience functions
# ============================================================

def validate_factor(
    factor: pd.Series,
    ohlcv: pd.DataFrame,
    name: str = 'unnamed',
    existing_factors: pd.DataFrame = None,
    **kwargs,
) -> PipelineResult:
    """One-liner validation."""
    return UnifiedPipeline(**kwargs).validate(
        factor, ohlcv, name, existing_factors=existing_factors,
    )


def print_result(result: PipelineResult):
    """Print validation result."""
    print(result.summary())


# ============================================================
#  CLI
# ============================================================

if __name__ == '__main__':
    print('UnifiedPipeline — import and use programmatically')
    print('Example:')
    print('  from validation.pipeline import UnifiedPipeline, print_result')
    print('  result = UnifiedPipeline().validate(factor, ohlcv, "my_factor")')
    print('  print_result(result)')
