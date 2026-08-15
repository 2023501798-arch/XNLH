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
from pathlib import Path as _Path
sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # B8-2: 相对路径推导，不再硬编码盘符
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
        # Backtest params — 与 strategy_config.py v1.1 物理同源 (v1.2 方法论修正)
        engine_params: Dict = None,
        wf_is_bars: int = 960,      # B5-1: 960根6H = 240天 ≈ 8个月 IS
        wf_oos_bars: int = 480,     # B5-1: 480根6H = 120天 ≈ 4个月 OOS
        wf_step: int = 480,         # 滑动步长 = OOS窗口
        wf_min_windows: int = 3,    # B5-1: 窗口数不足时判定"无法验证"而非降级放行
        min_oos_trades: int = 100,  # B3-4: OOS 总交易数硬门槛
        signal_lookback: int = 24,  # 与 signal_builder.py 一致
        signal_threshold: int = 20, # 80/20 分位，与实盘一致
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
        self.wf_min_windows = wf_min_windows
        self.min_oos_trades = min_oos_trades
        self.signal_lookback = signal_lookback
        self.signal_threshold = signal_threshold

        # 引擎参数 v1.2: 与实盘订单类型/时长/资金费物理对齐 (B0-1/B0-2/B0-3/B4-1)
        self.engine_params = engine_params or dict(
            fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
            pos_size=0.33,
            fee_taker=0.0005,   # 实盘开仓/SL/超时/信号出场均为市价 taker
            fee_maker=0.0002,   # 实盘 TP 为交易所 LIMIT reduceOnly maker
            slippage=0.0005,
            stop_slippage_mult=3.0,      # 止损腿劣价放大
            funding_rate_per_8h=0.0001,  # 保守资金费假设 (后续接入真实历史数据)
            max_hold_hours=24, bar_hours=6,  # B0-1: 与实盘 max_hold_hours=24 一致 (4根6H bar)
            bars_per_year=1460, leverage=1.0,
        )

        # B3-1: WF 参数寻优网格 (IS 段内搜索, OOS 段应用)
        self.wf_param_grid = {
            'threshold_pct': [15, 20, 25],
            'lookback': [16, 24, 32],
            'max_hold_hours': [12, 24, 48],
            'trailing_sl': [0.03, 0.04, 0.05],
        }

    # ----------------------------------------------------------
    #  Signal builder
    # ----------------------------------------------------------

    def _build_signal(self, factor: pd.Series, lookback: int = None,
                        threshold_pct: int = None) -> pd.Series:
        """Build pulse signal — 与 signal_builder.build_signal 物理同源。

        信号逻辑:
          - chg >= (100-threshold) 分位 → 1 (LONG)
          - chg <= threshold 分位 → -1 (SHORT)
          - 其他 → 0 (FLAT)
          - 退化检测: ph==pl 时强制 FLAT

        B1-1: 分位窗口包含当前 bar (与实盘 rolling(lookback).quantile 语义一致，
        旧版排除当前 bar，导致回测/实盘信号分叉)。
        """
        lb = lookback or self.signal_lookback
        thr = threshold_pct if threshold_pct is not None else self.signal_threshold
        n = len(factor)
        sig = np.zeros(n)
        vals = factor.values
        for i in range(lb - 1, n):
            window = vals[max(0, i - lb + 1):i + 1]  # 包含当前 bar
            window = window[np.isfinite(window)]
            if len(window) < 10:
                continue
            val = vals[i]
            ph = np.percentile(window, 100 - thr)
            pl = np.percentile(window, thr)
            # 退化检测: 分位数无区分度时 FLAT
            if ph == pl:
                continue
            if val >= ph:
                sig[i] = 1
            elif val <= pl:
                sig[i] = -1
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

        # Profit Factor after costs — 使用与实盘一致的 80/20 分位
        # v1.2: 成本按双边 taker 保守计 (信号层无法区分出场类型)
        cost = 2 * self.engine_params.get('fee_taker', self.engine_params.get('fee', 0.0005))
        p80 = v['f'].quantile(0.80)
        p20 = v['f'].quantile(0.20)
        longs = v[v['f'] >= p80]['r'] - cost
        shorts = -v[v['f'] <= p20]['r'] - cost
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

    def _grid_search_is(self, factor_is: pd.Series, ohlcv_is: pd.DataFrame) -> tuple:
        """B3-1: 在 IS 段内网格寻优，返回 (best_params, best_stats)。

        目标函数: PF (要求至少 10 笔交易，否则视为无效)。
        """
        import itertools
        g = self.wf_param_grid
        keys = ['threshold_pct', 'lookback', 'max_hold_hours', 'trailing_sl']
        best_pf, best_params, best_stats = -1.0, None, None
        for combo in itertools.product(g['threshold_pct'], g['lookback'],
                                       g['max_hold_hours'], g['trailing_sl']):
            thr, lb, mh, trail = combo
            sig = self._build_signal(factor_is, lookback=lb, threshold_pct=thr)
            params = {**self.engine_params,
                      'max_hold_hours': mh, 'trailing_sl': trail,
                      'bar_hours': self.engine_params.get('bar_hours', 6)}
            eng = SLTPEngine(**params)
            s, t, _ = eng.run(ohlcv_is, sig)
            if s['Trades'] < 10:
                continue
            if s['PF'] > best_pf:
                best_pf = s['PF']
                best_params = dict(zip(keys, combo))
                best_stats = s
        if best_params is None:
            # 网格内无有效组合 → 回退默认参数
            best_params = {'threshold_pct': self.signal_threshold,
                           'lookback': self.signal_lookback,
                           'max_hold_hours': self.engine_params.get('max_hold_hours', 24),
                           'trailing_sl': self.engine_params.get('trailing_sl', 0.04)}
        return best_params, best_stats

    def _gate3(self, ohlcv: pd.DataFrame, factor: pd.Series) -> GateResult:
        """Gate 3: Robustness — B3-1 真 Walk-Forward Optimization + 费用敏感性。

        v1.2: IS 段内网格寻优 → 最优参数应用于 OOS (旧版 IS 段仅作 warmup，
        对参数过拟合毫无检验力)。新增 IS→OOS Sharpe 衰减追踪与最小交易数硬门槛。
        """
        wf_results = []
        global_returns = []
        decay_ratios = []
        param_history = []
        start = 0

        while start + self.wf_is_bars + self.wf_oos_bars <= len(ohlcv):
            is_start = start
            oos_start = start + self.wf_is_bars
            oos_end = start + self.wf_is_bars + self.wf_oos_bars

            # ── IS 段网格寻优 ──
            factor_is = factor.iloc[is_start:oos_start]
            ohlcv_is = ohlcv.iloc[is_start:oos_start].copy().reset_index(drop=True)
            best_params, is_stats = self._grid_search_is(factor_is, ohlcv_is)

            # ── OOS 段应用 IS 最优参数 (带 warmup) ──
            lb = best_params['lookback']
            warm_start = max(0, oos_start - lb)
            warm_factor = factor.iloc[warm_start:oos_end]
            warm_signal = self._build_signal(warm_factor, lookback=lb,
                                             threshold_pct=best_params['threshold_pct'])
            oos_sig = warm_signal.iloc[oos_start - warm_start:oos_end - warm_start].reset_index(drop=True)
            oos_ohlcv = ohlcv.iloc[oos_start:oos_end].copy().reset_index(drop=True)

            oos_engine_params = {**self.engine_params,
                                 'max_hold_hours': best_params['max_hold_hours'],
                                 'trailing_sl': best_params['trailing_sl']}
            engine = SLTPEngine(**oos_engine_params)
            s, t, e = engine.run(oos_ohlcv, oos_sig)

            eq = pd.Series(e)
            rets = eq.pct_change().fillna(0).values
            global_returns.extend(rets)

            # IS→OOS 衰减追踪
            if is_stats and is_stats.get('Sharpe', 0) > 0.5:
                decay_ratios.append(s['Sharpe'] / is_stats['Sharpe'])
            param_history.append(best_params)
            s['is_sharpe'] = is_stats['Sharpe'] if is_stats else None
            s['best_params'] = best_params
            wf_results.append(s)
            start += self.wf_step

        total_windows = len(wf_results)
        # B5-1: 窗口数不足 → 判定"无法验证"而非降级放行
        if total_windows < self.wf_min_windows:
            return GateResult('Gate3: Robustness', False, {
                'wf_total': total_windows},
                detail=f'数据仅够 {total_windows} 个 WF 窗口 (<{self.wf_min_windows})，无法验证')

        total_oos_trades = sum(r['Trades'] for r in wf_results)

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
        wf_pct = pos / total_windows
        avg_decay = float(np.mean(decay_ratios)) if decay_ratios else None

        # Fee sensitivity: run full backtest at 1.5x and 3x fees (分腿同步放大)
        signal_full = self._build_signal(factor)
        fee_results = {}
        base_taker = self.engine_params.get('fee_taker', 0.0005)
        base_maker = self.engine_params.get('fee_maker', 0.0002)
        for mult in self.fee_multipliers:
            params = {**self.engine_params,
                      'fee_taker': base_taker * mult, 'fee_maker': base_maker * mult}
            eng = SLTPEngine(**params)
            s, t, e = eng.run(ohlcv, signal_full)
            fee_results[f'{mult}x'] = {'pf': s['PF'], 'sharpe': s['Sharpe'], 'ann_ret': s['AnnRet%']}

        # Fee pass: 3x fee still positive PF
        fee_3x_pf = fee_results.get('3.0x', {}).get('pf', 0)
        fee_pass = fee_3x_pf > 1.0

        # Pass/fail — B3-4: OOS 交易数硬门槛
        trades_pass = total_oos_trades >= self.min_oos_trades
        wf_pass = wf_pct >= self.min_wf_positive
        sharpe_pass = g_sharpe >= self.min_global_sharpe
        passed = wf_pass and sharpe_pass and fee_pass and trades_pass

        detail = (f'WF={pos}/{total_windows}({wf_pct:.0%}) GSharpe={g_sharpe:.3f} '
                  f'3xPF={fee_3x_pf:.2f} OOS交易={total_oos_trades} '
                  f'Decay={avg_decay:.2f}' if avg_decay is not None else
                  f'WF={pos}/{total_windows}({wf_pct:.0%}) GSharpe={g_sharpe:.3f} '
                  f'3xPF={fee_3x_pf:.2f} OOS交易={total_oos_trades}')

        return GateResult('Gate3: Robustness', passed, {
            'wf_positive': pos, 'wf_total': total_windows, 'wf_pct': wf_pct,
            'global_sharpe': g_sharpe, 'global_ann_ret': ann, 'global_mdd': mdd,
            'total_oos_trades': total_oos_trades, 'avg_is_oos_decay': avg_decay,
            'param_history': param_history,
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
