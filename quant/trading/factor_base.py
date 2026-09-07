"""
量化策略因子基类与注册表 (Pluggable Alpha Factor Contract & Registry)
===================================================================
彻底解耦交易引擎与策略阿尔法，使得量化策略换代、新因子开发与灰度替换
仅需编写一个独立因子类，装上即可生效，拔下即可下线。
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List
import pandas as pd
from trading.models import AlphaSignal


class BaseFactor(ABC):
    """
    量化策略阿尔法因子抽象基类
    任何新因子仅需实现本接口，无需触碰交易所、订单状态机或数据库底层。
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """因子全局唯一英文标识符，如 'dual_mode_1h'"""
        pass

    @property
    def min_history_bars(self) -> int:
        """因子计算所需的最小历史 1H Bar 数量，默认 72 根"""
        return 72

    @abstractmethod
    def compute_signal(
        self,
        symbol: str,
        ohlcv_df: pd.DataFrame,
        params: Optional[Dict[str, Any]] = None,
    ) -> Optional[AlphaSignal]:
        """
        核心阿尔法信号计算函数 (纯函数/纯计算, 无网络与写库 I/O)
        :param symbol: 标的代码 (如 'BTC', 'NVDA', 'SAMSUNG')
        :param ohlcv_df: 包含 [ts, symbol, open, high, low, close] 的 DataFrame
        :param params: 策略超参数重载字典
        :return: 标准 AlphaSignal (包含 direction, score, confidence, sl_price 等) 或 None
        """
        pass

    def compute_signals_df(
        self,
        symbol: str,
        ohlcv_df: pd.DataFrame,
        params: Optional[Dict[str, Any]] = None,
    ) -> Optional[pd.DataFrame]:
        """
        批量计算全历史或回测窗口的信号 DataFrame，包含 ['ts', 'signal', 'sl_price']。
        子类若有向量化/批量回测实现可重写本方法以加速回测。
        """
        return None


class FactorRegistry:
    """因子全局注册表 (单例容器)"""

    _registry: Dict[str, BaseFactor] = {}

    @classmethod
    def register(cls, factor_or_cls: Any) -> Any:
        """
        注册一个因子实例，或直接作为类装饰器使用。
        用法 1 (实例): FactorRegistry.register(MyFactor())
        用法 2 (类装饰器):
            @FactorRegistry.register
            class MyFactor(BaseFactor):
                ...
        """
        if isinstance(factor_or_cls, type) and issubclass(factor_or_cls, BaseFactor):
            instance = factor_or_cls()
            cls._registry[instance.name] = instance
            return factor_or_cls
        elif isinstance(factor_or_cls, BaseFactor):
            cls._registry[factor_or_cls.name] = factor_or_cls
            return factor_or_cls
        else:
            raise TypeError(f"Cannot register {factor_or_cls}: must be BaseFactor subclass or instance")

    @classmethod
    def get(cls, name: str) -> Optional[BaseFactor]:
        """获取指定名称的因子实例"""
        return cls._registry.get(name)

    @classmethod
    def list_factors(cls) -> List[str]:
        """列出所有已注册的因子名称"""
        return list(cls._registry.keys())

    @classmethod
    def clear(cls) -> None:
        """清空注册表 (主要用于单测隔离)"""
        cls._registry.clear()
