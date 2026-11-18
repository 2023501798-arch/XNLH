"""
选股阶段算子集合 (Universe Operators)
=====================================
提供生产同源的 Momentum V2 选池、随机选股对照组、固定标的池及 ATR 波动率选池。
"""
import os
import random
from typing import List, Optional
import pandas as pd

from quant.backtest.pipeline.base import BaseUniverseOperator, BacktestContext
from quant.backtest.pipeline.types import UniverseAsset
import quant.universe.rolling_backtest as rb


class MomentumV2UniverseOperator(BaseUniverseOperator):
    """【生产同源】三层架构动量选池算子 (AssetScore v2)

    逻辑:
      1. LongTerm Strength 全历史主排序;
      2. Recent Health 淘汰坏资产;
      3. ATR 链式同档重排;
      严格排他无前视: 仅使用 eval_date 之前的历史评估数据。
    """

    def __init__(self, min_evals: int = 2):
        self.min_evals = min_evals

    @property
    def name(self) -> str:
        return f"MomentumV2(min_evals={self.min_evals})"

    def select(
        self,
        eval_date: pd.Timestamp,
        context: BacktestContext,
        pool_size: int = 5,
    ) -> List[UniverseAsset]:
        # 校验 alpha_os.db 存在性：实际消费 alpha 的入口必须在消费前明确报告缺失，禁止回退全局或历史库
        alpha_db = context.db_path_alpha
        if not alpha_db or not os.path.isfile(alpha_db):
            target = alpha_db or (os.path.join(context.data_dir, 'alpha_os.db') if context.data_dir else 'alpha_os.db')
            raise FileNotFoundError(f"MomentumV2 选池所需 alpha 数据库不存在: {target}")

        # 上下文单例缓存 eval_df
        if context.eval_df is None:
            if not context.db_path_universe or not os.path.isfile(context.db_path_universe):
                target_u = context.db_path_universe or (os.path.join(context.data_dir, 'universe.db') if context.data_dir else 'universe.db')
                raise FileNotFoundError(f"MomentumV2 选池所需 universe 数据库不存在: {target_u}")
            context.eval_df = rb.load_eval_data(context.db_path_universe)

        pool = rb.select_pool_v2(
            eval_date=eval_date,
            eval_df=context.eval_df,
            pool_size=pool_size,
            min_evals=self.min_evals,
            db_path=context.db_path_universe,
            db_path_alpha=context.db_path_alpha,
        )

        assets: List[UniverseAsset] = []
        weight = 1.0 / float(len(pool)) if pool else 0.0
        for item in pool:
            assets.append(UniverseAsset(
                symbol=item['symbol'],
                weight=weight,
                metadata={
                    'n_evals': item.get('n_evals', 0),
                    'n_positive': item.get('n_positive', 0),
                    'avg_exp': item.get('avg_exp', 0.0),
                    'momentum_score': item.get('momentum_score', 0.0),
                    'lifecycle': item.get('lifecycle', 'V2'),
                    'atr_percentile': item.get('atr_percentile', 50.0),
                }
            ))
        return assets


class RandomUniverseOperator(BaseUniverseOperator):
    """【科学对照组】随机等权选池算子

    从全市场可用标的池中伪随机抽取 N 个标的，用于蒙特卡洛/对照检验动量因子是否具有统计显著性。
    """

    def __init__(self, seed: int = 42):
        self.seed = seed

    @property
    def name(self) -> str:
        return f"RandomUniverse(seed={self.seed})"

    def select(
        self,
        eval_date: pd.Timestamp,
        context: BacktestContext,
        pool_size: int = 5,
    ) -> List[UniverseAsset]:
        if context.eval_df is None:
            context.eval_df = rb.load_eval_data(context.db_path_universe)

        history = context.eval_df[context.eval_df['eval_date'] < eval_date]
        all_syms = sorted(history['symbol'].unique())
        if len(all_syms) < pool_size:
            chosen = all_syms
        else:
            # 确定性伪随机采样
            # 同一日期的选择不依赖此前跑过多少次实验。
            chosen = random.Random(f"{self.seed}:{pd.Timestamp(eval_date).isoformat()}").sample(all_syms, pool_size)

        weight = 1.0 / float(len(chosen)) if chosen else 0.0
        return [
            UniverseAsset(symbol=sym, weight=weight, metadata={'selection': 'random'})
            for sym in chosen
        ]


class StaticUniverseOperator(BaseUniverseOperator):
    """【基线固定组】静态标的池算子

    无论轮换周期如何推进，恒定交易指定的白名单标的列表。
    """

    def __init__(self, symbols: List[str]):
        if not symbols:
            raise ValueError("StaticUniverseOperator 要求 symbols 列表非空")
        self.symbols = symbols

    @property
    def name(self) -> str:
        sym_str = ",".join(self.symbols[:3]) + (f"...({len(self.symbols)})" if len(self.symbols) > 3 else "")
        return f"StaticUniverse({sym_str})"

    def select(
        self,
        eval_date: pd.Timestamp,
        context: BacktestContext,
        pool_size: int = 5,
    ) -> List[UniverseAsset]:
        chosen = self.symbols[:pool_size]
        weight = 1.0 / float(len(chosen))
        return [
            UniverseAsset(symbol=sym, weight=weight, metadata={'selection': 'static'})
            for sym in chosen
        ]


class AtrUniverseOperator(BaseUniverseOperator):
    """【波动率对照组】纯 ATR 波动率排序选池算子"""

    @property
    def name(self) -> str:
        return "AtrUniverse"

    def select(
        self,
        eval_date: pd.Timestamp,
        context: BacktestContext,
        pool_size: int = 5,
    ) -> List[UniverseAsset]:
        pool = rb.select_pool_atr(eval_date=eval_date, pool_size=pool_size,
                                  db_path=context.db_path_universe)
        weight = 1.0 / float(len(pool)) if pool else 0.0
        return [
            UniverseAsset(
                symbol=item['symbol'],
                weight=weight,
                metadata={'atr_pct': item.get('atr_pct', 0.0)}
            )
            for item in pool
        ]
