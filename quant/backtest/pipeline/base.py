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
    SignalEvent,
)
from quant.backtest.adapter.duckdb_catalog import DuckDBCatalog


import os
from quant.config.paths import get_db_path, PROJECT_ROOT, QUANT_DIR


def resolve_valid_db_path(
    db_name: str,
    given_path: Optional[str] = None,
    data_dir: Optional[str] = None,
    required: bool = True,
) -> Optional[str]:
    """解析数据库路径。

    优先级规则（严格分层，禁止静默跨目录换源）：
      1. 显式文件优先：given_path 显式提供时，必须存在，缺失时抛 FileNotFoundError；
      2. 显式数据目录：若显式提供了 data_dir 参数，
         必须且仅在指定目录下查找，缺失时明确抛 FileNotFoundError，严禁跨目录回退到项目根或 quant/data；
      3. 未配置显式目录时自动发现：保持向后兼容的自动发现逻辑 (XNLH_DATA_DIR -> get_db_path -> PROJECT_ROOT/data -> QUANT_DIR/data)。
    """
    # 1. 显式文件优先
    if given_path is not None:
        path = os.path.abspath(os.fspath(given_path))
        if not os.path.isfile(path):
            raise FileNotFoundError(f"显式回测数据源不存在: {db_name}={path}")
        return path

    # 若 db_name 自身即为物理存在的显式文件路径
    if os.path.dirname(db_name) and os.path.isfile(db_name):
        return os.path.abspath(os.fspath(db_name))

    # 2. 显式指定目录：data_dir > XNLH_DATA_DIR (前两种指定目录缺所需库时不得跨目录取旧库)
    specified_dir = None
    if data_dir is not None:
        specified_dir = os.path.abspath(os.fspath(data_dir))
    elif os.environ.get('XNLH_DATA_DIR'):
        specified_dir = os.path.abspath(os.fspath(os.environ['XNLH_DATA_DIR']))

    if specified_dir is not None:
        target = os.path.join(specified_dir, db_name)
        if os.path.isfile(target):
            return target
        if required:
            raise FileNotFoundError(f"指定数据目录缺少所需数据库: {db_name}={target}")
        return None

    # 3. 均未配置时自动发现 (保持原有兼容行为)
    try:
        p_cfg = get_db_path(db_name)
        if os.path.isfile(p_cfg) and os.path.getsize(p_cfg) > 1024:
            return p_cfg
    except Exception:
        pass

    p_root = os.path.join(str(PROJECT_ROOT), 'data', db_name)
    if os.path.isfile(p_root) and os.path.getsize(p_root) > 1024:
        return p_root

    p_quant = os.path.join(str(QUANT_DIR), 'data', db_name)
    if os.path.isfile(p_quant) and os.path.getsize(p_quant) > 1024:
        return p_quant

    if required:
        fallback = get_db_path(db_name)
        if os.path.isfile(fallback):
            return fallback
        raise FileNotFoundError(f"未配置数据目录且自动发现未找到数据库: {db_name}")
    return None


class BacktestContext:
    """回测全局上下文环境与统一数据缓存

    负责集中式管理行情缓存、评估指标数据及数据库连接。
    数据源解析优先级：
      1. 显式文件 (db_path_ohlcv / db_path_alpha / db_path_universe) > 显式数据目录 (data_dir / XNLH_DATA_DIR) > 自动发现；
      2. 显式目录缺库时直接抛出 FileNotFoundError，严禁跨目录静默读取旧库；
      3. 默认 Parquet 与 SQLite 跟随同一数据目录 (data_dir/parquet/ohlcv)；
      4. 显式 SQLite 且未注入 catalog 时，严禁默认 Parquet 覆盖显式 SQLite；显式注入 catalog 仍然生效。
    """

    def __init__(
        self,
        db_path_ohlcv: Optional[str] = None,
        db_path_alpha: Optional[str] = None,
        db_path_universe: Optional[str] = None,
        catalog: Optional[DuckDBCatalog] = None,
        data_dir: Optional[str] = None,
    ):
        # 指定数据目录优先级：入参 data_dir > 环境变量 XNLH_DATA_DIR
        if data_dir is not None:
            self.data_dir = os.path.abspath(os.fspath(data_dir))
        elif os.environ.get('XNLH_DATA_DIR'):
            self.data_dir = os.path.abspath(os.fspath(os.environ['XNLH_DATA_DIR']))
        else:
            self.data_dir = None

        ohlcv_required = True if (db_path_ohlcv is not None or (self.data_dir is not None and catalog is None) or catalog is None) else False
        self.db_path_ohlcv = resolve_valid_db_path('hyperliquid_1h.db', db_path_ohlcv, data_dir=self.data_dir, required=ohlcv_required)

        # alpha_os.db：显式文件覆盖 > 指定目录 (self.data_dir/alpha_os.db) > 自动发现
        if db_path_alpha is not None:
            self.db_path_alpha = resolve_valid_db_path('alpha_os.db', db_path_alpha, data_dir=self.data_dir, required=True)
        elif self.data_dir is not None:
            # 严格锚定指定目录，绝不跨目录回退外部库；若消费时不存在则在消费处报错
            self.db_path_alpha = os.path.join(self.data_dir, 'alpha_os.db')
        else:
            self.db_path_alpha = resolve_valid_db_path('alpha_os.db', required=False)

        # universe.db：显式文件覆盖 > 指定目录 (self.data_dir/universe.db) > 自动发现
        if db_path_universe is not None:
            self.db_path_universe = resolve_valid_db_path('universe.db', db_path_universe, data_dir=self.data_dir, required=True)
        elif self.data_dir is not None:
            # 严格锚定指定目录，绝不跨目录回退外部 _DB_PATH；若消费时不存在则在消费处报错
            self.db_path_universe = os.path.join(self.data_dir, 'universe.db')
        else:
            from quant.universe.config import _DB_PATH
            self.db_path_universe = _DB_PATH

        # 默认 Parquet 与 SQLite 跟随同一数据目录:
        # 1. 显式 catalog: 优先由调用方决定，不擅自覆盖
        # 2. 显式 SQLite (db_path_ohlcv 显式提供) 且未注入 catalog:
        #    保留现有保护，禁止默认目录中的 Parquet 偷换显式 SQLite
        # 3. 未显式提供 SQLite:
        #    默认 catalog 采用所选数据目录中的 parquet/ohlcv
        if catalog is not None:
            self.catalog = catalog
        elif db_path_ohlcv is None:
            parquet_dir = (
                os.path.join(self.data_dir, "parquet", "ohlcv")
                if self.data_dir
                else None
            )
            self.catalog = DuckDBCatalog(base_dir=parquet_dir)
        else:
            self.catalog = None

        self.ohlcv_cache: Dict[str, pd.DataFrame] = {}
        self.eval_df: Optional[pd.DataFrame] = None
        self.breadth_cycles: Optional[List[dict]] = None
        self.extra: Dict[str, Any] = {}

    def get_ohlcv(self, symbol: str, freq: str = "1h") -> pd.DataFrame:
        """从内存缓存、DuckDB Parquet 列存或 SQLite 数据库加载标的 K 线"""
        cache_key = f"{symbol}_{freq}"
        if cache_key in self.ohlcv_cache:
            return self.ohlcv_cache[cache_key]
        if symbol in self.ohlcv_cache and freq == "1h":
            return self.ohlcv_cache[symbol]

        # 1. 优先尝试从 DuckDB/Parquet 列存极速加载
        if self.catalog and self.catalog.has_parquet(symbol, freq=freq):
            df = self.catalog.query_ohlcv(symbol, freq=freq)
            if not df.empty:
                self.extra.setdefault('ohlcv_sources', {})[cache_key] = self.catalog.get_parquet_path(symbol, freq)
                self.ohlcv_cache[cache_key] = df
                if freq == "1h":
                    self.ohlcv_cache[symbol] = df
                return df

        # 2. 降级回退至 SQLite 读取 (采用只读 URI 模式，避免写锁干扰)
        from quant.hl.symbols import get_symbol_resolver
        resolver = get_symbol_resolver()
        hl_sym = resolver.from_hl_symbol(symbol.replace('USDT', '').strip().upper())

        table_name = f"ohlcv_{freq.lower()}"
        conn = sqlite3.connect(f"file:{self.db_path_ohlcv}?mode=ro", uri=True)
        try:
            df = pd.read_sql(
                f"SELECT ts, open, high, low, close, volume FROM {table_name} WHERE symbol=? ORDER BY ts",
                conn,
                params=(hl_sym,),
            )
            if df.empty and hl_sym != symbol:
                df = pd.read_sql(
                    f"SELECT ts, open, high, low, close, volume FROM {table_name} WHERE symbol=? ORDER BY ts",
                    conn,
                    params=(symbol.replace('USDT', ''),),
                )
        except Exception as exc:
            raise ValueError(f"回测行情读取失败: source={self.db_path_ohlcv}, symbol={symbol}, table={table_name}: {exc}") from exc
        finally:
            conn.close()

        if df.empty:
            return pd.DataFrame()

        # 毫秒时间戳与数值转换
        ts = df['ts']
        unit = 'ms' if pd.api.types.is_numeric_dtype(ts) else None
        df['ts'] = pd.to_datetime(ts, unit=unit, utc=True).astype('int64') // 10**6
        for col in ['open', 'high', 'low', 'close', 'volume']:
            df[col] = pd.to_numeric(df[col], errors='coerce').astype('float64')

        self.ohlcv_cache[cache_key] = df
        self.extra.setdefault('ohlcv_sources', {})[cache_key] = self.db_path_ohlcv
        if freq == "1h":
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
