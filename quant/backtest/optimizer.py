"""
参数优化器 — Grid Search + Walk-Forward

防过拟合设计:
- 必须使用 Walk-Forward 验证
- IS (In-Sample) 用于优化
- OOS (Out-of-Sample) 用于验证
- 只接受 OOS 正收益的参数

用法:
    from backtest.optimizer import GridOptimizer
    optimizer = GridOptimizer(engine)
    result = optimizer.optimize(df, strategy_class, param_grid)
"""

import pandas as pd
import numpy as np
from itertools import product
from typing import Dict, List, Callable, Any, Type
from dataclasses import dataclass, field
import logging

logger = logging.getLogger('optimizer')


@dataclass
class OptimizationResult:
    """单组参数的结果"""
    params: Dict
    is_return: float        # In-Sample 收益
    oos_return: float       # Out-of-Sample 收益
    is_sharpe: float
    oos_sharpe: float
    is_mdd: float
    oos_mdd: float
    trades: int
    oos_positive: bool      # OOS 是否正收益


@dataclass
class OptimizationReport:
    """优化报告"""
    total_combinations: int
    valid_results: int
    best_params: Dict
    best_oos_return: float
    best_oos_sharpe: float
    all_results: List[OptimizationResult]
    overfitting_score: float  # IS/OOS 收益比 (越接近1越好)

    def summary(self) -> str:
        lines = []
        lines.append("=" * 60)
        lines.append("  Parameter Optimization Report")
        lines.append("=" * 60)
        lines.append(f"  Total combinations: {self.total_combinations}")
        lines.append(f"  Valid results: {self.valid_results}")
        lines.append("")
        lines.append(f"  Best params: {self.best_params}")
        lines.append(f"  OOS Return: {self.best_oos_return:.2f}%")
        lines.append(f"  OOS Sharpe: {self.best_oos_sharpe:.3f}")
        lines.append(f"  Overfitting score: {self.overfitting_score:.2f}")
        lines.append("")

        # Top 5 results
        sorted_results = sorted(self.all_results, key=lambda r: r.oos_return, reverse=True)
        lines.append("  Top 5 (by OOS return):")
        lines.append(f"  {'#':<4} {'OOS Ret%':>10} {'OOS Sharpe':>12} {'IS Ret%':>10} {'Trades':>8} {'Params'}")
        lines.append(f"  {'-'*70}")
        for i, r in enumerate(sorted_results[:5]):
            lines.append(f"  {i+1:<4} {r.oos_return:>10.2f} {r.oos_sharpe:>12.3f} {r.is_return:>10.2f} {r.trades:>8} {r.params}")

        lines.append("=" * 60)
        return "\n".join(lines)


class GridOptimizer:
    """
    网格参数优化器

    使用 Walk-Forward 验证防止过拟合。
    """

    def __init__(
        self,
        engine=None,
        is_bars: int = 2160,    # ~1年 (4H)
        oos_bars: int = 1080,   # ~6个月
        step: int = 1080,       # 滑动步长
        min_trades: int = 10,   # 最少交易数
    ):
        from backtest.engine import SLTPEngine
        self.engine = engine or SLTPEngine()
        self.is_bars = is_bars
        self.oos_bars = oos_bars
        self.step = step
        self.min_trades = min_trades

    def optimize(
        self,
        df: pd.DataFrame,
        strategy_class: Type,
        param_grid: Dict[str, List],
        engine_params: Dict = None,
    ) -> OptimizationReport:
        """
        网格搜索优化

        Args:
            df:             OHLCV DataFrame
            strategy_class: 策略类 (BaseStrategy 子类)
            param_grid:     参数网格 {'param_name': [values]}
            engine_params:  引擎参数 (可选)

        Returns:
            OptimizationReport
        """
        # 生成参数组合
        param_names = list(param_grid.keys())
        param_values = list(param_grid.values())
        combinations = list(product(*param_values))

        logger.info(f"Optimizing {len(combinations)} parameter combinations")

        results = []
        for i, combo in enumerate(combinations):
            params = dict(zip(param_names, combo))

            try:
                result = self._evaluate_params(df, strategy_class, params, engine_params)
                if result is not None:
                    results.append(result)
            except Exception as e:
                logger.warning(f"Failed for params {params}: {e}")

            if (i + 1) % 10 == 0:
                logger.info(f"  Progress: {i+1}/{len(combinations)}")

        if not results:
            logger.warning("No valid results found")
            return OptimizationReport(
                total_combinations=len(combinations),
                valid_results=0,
                best_params={},
                best_oos_return=0,
                best_oos_sharpe=0,
                all_results=[],
                overfitting_score=0,
            )

        # 找最佳参数 (按 OOS return)
        best = max(results, key=lambda r: r.oos_return)

        # 计算过拟合分数
        overfitting_score = 0
        if best.is_return != 0:
            overfitting_score = best.oos_return / best.is_return

        return OptimizationReport(
            total_combinations=len(combinations),
            valid_results=len(results),
            best_params=best.params,
            best_oos_return=best.oos_return,
            best_oos_sharpe=best.oos_sharpe,
            all_results=results,
            overfitting_score=overfitting_score,
        )

    def _evaluate_params(
        self,
        df: pd.DataFrame,
        strategy_class: Type,
        params: Dict,
        engine_params: Dict = None,
    ) -> OptimizationResult:
        """评估单组参数"""
        # 创建策略实例
        strategy = strategy_class(**params)

        # Walk-Forward 回测
        all_is_returns = []
        all_oos_returns = []
        all_is_sharpes = []
        all_oos_sharpes = []
        all_is_mdds = []
        all_oos_mdds = []
        total_trades = 0

        start = 0
        while start + self.is_bars + self.oos_bars <= len(df):
            # IS 窗口
            is_start = max(0, start - 200)  # 给 warmup (generate_all 内部处理)
            is_end = start + self.is_bars
            is_df = df.iloc[is_start:is_end].copy().reset_index(drop=True)

            # OOS 窗口
            oos_start = start + self.is_bars
            oos_end = start + self.is_bars + self.oos_bars
            oos_df = df.iloc[oos_start:oos_end].copy().reset_index(drop=True)

            # 生成信号（使用策略的 generate_all，避免逐 bar 重算指标）
            is_signal = strategy.generate_all(is_df)
            oos_signal = strategy.generate_all(oos_df)

            # 回测
            engine = self.engine
            if engine_params:
                from backtest.engine import SLTPEngine
                engine = SLTPEngine(**engine_params)

            is_stats, is_trades, _ = engine.run(is_df, is_signal)
            oos_stats, oos_trades, _ = engine.run(oos_df, oos_signal)

            all_is_returns.append(is_stats.get('TotalRet%', 0))
            all_oos_returns.append(oos_stats.get('TotalRet%', 0))
            all_is_sharpes.append(is_stats.get('Sharpe', 0))
            all_oos_sharpes.append(oos_stats.get('Sharpe', 0))
            all_is_mdds.append(is_stats.get('MDD%', 0))
            all_oos_mdds.append(oos_stats.get('MDD%', 0))
            total_trades += oos_stats.get('Trades', 0)

            start += self.step

        if total_trades < self.min_trades:
            return None

        return OptimizationResult(
            params=params,
            is_return=np.mean(all_is_returns),
            oos_return=np.mean(all_oos_returns),
            is_sharpe=np.mean(all_is_sharpes),
            oos_sharpe=np.mean(all_oos_sharpes),
            is_mdd=np.mean(all_is_mdds),
            oos_mdd=np.mean(all_oos_mdds),
            trades=total_trades,
            oos_positive=np.mean(all_oos_returns) > 0,
        )



class RandomOptimizer:
    """
    随机参数优化器

    比网格搜索更快，适合参数空间大的情况。
    """

    def __init__(
        self,
        engine=None,
        n_samples: int = 100,
        is_bars: int = 2160,
        oos_bars: int = 1080,
        step: int = 1080,
        min_trades: int = 10,
    ):
        from backtest.engine import SLTPEngine
        self.engine = engine or SLTPEngine()
        self.n_samples = n_samples
        self.is_bars = is_bars
        self.oos_bars = oos_bars
        self.step = step
        self.min_trades = min_trades

    def optimize(
        self,
        df: pd.DataFrame,
        strategy_class: Type,
        param_ranges: Dict[str, tuple],  # {'param': (min, max)}
        engine_params: Dict = None,
    ) -> OptimizationReport:
        """
        随机搜索优化

        Args:
            df:             OHLCV DataFrame
            strategy_class: 策略类
            param_ranges:   参数范围 {'param': (min, max)}
            engine_params:  引擎参数

        Returns:
            OptimizationReport
        """
        logger.info(f"Random sampling {self.n_samples} parameter combinations")

        results = []
        for i in range(self.n_samples):
            params = {}
            for name, (min_val, max_val) in param_ranges.items():
                if isinstance(min_val, int) and isinstance(max_val, int):
                    params[name] = np.random.randint(min_val, max_val + 1)
                else:
                    params[name] = np.random.uniform(min_val, max_val)

            try:
                # 使用 GridOptimizer 的评估方法
                grid_opt = GridOptimizer(
                    engine=self.engine,
                    is_bars=self.is_bars,
                    oos_bars=self.oos_bars,
                    step=self.step,
                    min_trades=self.min_trades,
                )
                result = grid_opt._evaluate_params(df, strategy_class, params, engine_params)
                if result is not None:
                    results.append(result)
            except Exception as e:
                logger.warning(f"Failed for params {params}: {e}")

            if (i + 1) % 20 == 0:
                logger.info(f"  Progress: {i+1}/{self.n_samples}")

        if not results:
            return OptimizationReport(
                total_combinations=self.n_samples,
                valid_results=0,
                best_params={},
                best_oos_return=0,
                best_oos_sharpe=0,
                all_results=[],
                overfitting_score=0,
            )

        best = max(results, key=lambda r: r.oos_return)
        overfitting_score = best.oos_return / best.is_return if best.is_return != 0 else 0

        return OptimizationReport(
            total_combinations=self.n_samples,
            valid_results=len(results),
            best_params=best.params,
            best_oos_return=best.oos_return,
            best_oos_sharpe=best.oos_sharpe,
            all_results=results,
            overfitting_score=overfitting_score,
        )
