"""
回测管道基类抽象与上下文环境
==============================
定义四阶段标准可插拔算子 (Universe -> Gate -> Signal -> Exit) 的抽象契约。
"""
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Tuple, Any
import sqlite3
import pandas as pd
import numpy as np

from quant.backtest.pipeline.types import (
    UniverseAsset,
    GateDecision,
    BacktestTrade,
)


import os
from quant.config.paths import get_db_path, PROJECT_ROOT, QUANT_DIR


def resolve_valid_db_path(db_name: str, given_path: Optional[str] = None) -> str:
    """解析有效数据库路径 (>1KB)，消除 pytest 临时目录隔离或空桩文件影响"""
    if given_path and os.path.exists(given_path):
        try:
            if os.path.getsize(given_path) > 1024:
                return given_path
        except OSError:
            pass

    try:
        p_cfg = get_db_path(db_name)
        if os.path.exists(p_cfg) and os.path.getsize(p_cfg) > 1024:
            return p_cfg
    except Exception:
        pass

    p_root = os.path.join(str(PROJECT_ROOT), 'data', db_name)
    if os.path.exists(p_root) and os.path.getsize(p_root) > 1024:
        return p_root

    p_quant = os.path.join(str(QUANT_DIR), 'data', db_name)
    if os.path.exists(p_quant) and os.path.getsize(p_quant) > 1024:
        return p_quant

    return get_db_path(db_name)


class BacktestContext:
    """回测全局上下文环境与统一数据缓存

    负责集中式管理行情缓存、评估指标数据及数据库连接，避免算子重复访问 SQLite。
    """

    def __init__(
        self,
        db_path_ohlcv: Optional[str] = None,
        db_path_alpha: Optional[str] = None,
        db_path_universe: Optional[str] = None,
    ):
        self.db_path_ohlcv = resolve_valid_db_path('hyperliquid_1h.db', db_path_ohlcv)
        self.db_path_alpha = resolve_valid_db_path('alpha_os.db', db_path_alpha)
        self.db_path_universe = db_path_universe
        self.ohlcv_cache: Dict[str, pd.DataFrame] = {}
        self.eval_df: Optional[pd.DataFrame] = None
        self.breadth_cycles: Optional[List[dict]] = None
        self.extra: Dict[str, Any] = {}

    def get_ohlcv(self, symbol: str) -> pd.DataFrame:
        """从内存缓存或数据库加载标的 1H K 线"""
        if symbol in self.ohlcv_cache:
            return self.ohlcv_cache[symbol]

        # 尝试通过标准化解析加载
        from quant.hl.symbols import get_symbol_resolver
        resolver = get_symbol_resolver()
        hl_sym = resolver.from_hl_symbol(symbol.replace('USDT', '').strip().upper())

        conn = sqlite3.connect(self.db_path_ohlcv)
        try:
            df = pd.read_sql(
                "SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol=? ORDER BY ts",
                conn,
                params=(hl_sym,),
            )
            if df.empty and hl_sym != symbol:
                df = pd.read_sql(
                    "SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol=? ORDER BY ts",
                    conn,
                    params=(symbol.replace('USDT', ''),),
                )
        finally:
            conn.close()

        if df.empty:
            return pd.DataFrame()

        # 毫秒时间戳与数值转换
        df['ts'] = pd.to_datetime(df['ts'], utc=True).values.astype('int64') // 10**6
        for col in ['open', 'high', 'low', 'close', 'volume']:
            df[col] = pd.to_numeric(df[col], errors='coerce')

        self.ohlcv_cache[symbol] = df
        return df


class BaseUniverseOperator(ABC):
    """【阶段一】选池算子基类: 决定每个评估期进入交易池的标的及名义权重"""

    @property
    @abstractmethod
    def name(self) -> str:
        """算子唯一标识名称"""
        pass

    @abstractmethod
    def select(
        self,
        eval_date: pd.Timestamp,
        context: BacktestContext,
        pool_size: int = 5,
    ) -> List[UniverseAsset]:
        """无前视选股: 仅允许使用截至 eval_date 之前的公开数据"""
        pass


class BaseGateOperator(ABC):
    """【阶段二】环境门禁算子基类: 决定当前市场环境是否允许建仓或强制空仓拦截"""

    @property
    @abstractmethod
    def name(self) -> str:
        """算子唯一标识名称"""
        pass

    @abstractmethod
    def evaluate(
        self,
        eval_date: pd.Timestamp,
        universe: List[UniverseAsset],
        context: BacktestContext,
    ) -> GateDecision:
        """对当前市场环境进行评估并做出放行/拦截决策"""
        pass


class BaseSignalOperator(ABC):
    """【阶段三】开仓信号算子基类: 基于标的 K 线历史时序计算买卖触发与结构性保护价"""

    @property
    @abstractmethod
    def name(self) -> str:
        """算子唯一标识名称"""
        pass

    @abstractmethod
    def generate(
        self,
        symbol: str,
        ohlcv_window: pd.DataFrame,
        context: BacktestContext,
    ) -> Optional[pd.DataFrame]:
        """输出包含 signal 与 sl_price 的标准时序 DataFrame"""
        pass


class BaseExitOperator(ABC):
    """【阶段四】出场管理算子基类: 模拟盘中止损、保本、移动止盈与超时撮合"""

    @property
    @abstractmethod
    def name(self) -> str:
        """算子唯一标识名称"""
        pass

    @abstractmethod
    def simulate(
        self,
        df_window: pd.DataFrame,
        signal_series: pd.Series,
        sl_prices: Optional[pd.Series] = None,
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]], pd.Series]:
        """运行单标的出场撮合，返回 (stats, trades, equity_curve)"""
        pass
