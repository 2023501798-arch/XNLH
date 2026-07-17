"""
Feature Registry — 特征注册表
================================
每个特征有唯一 ID、元信息、IC 历史。
特征通过统一 API 注册和计算。

用法:
    from features.feature_registry import FeatureRegistry, Feature

    reg = FeatureRegistry()

    # 注册特征
    class MyFeature(Feature):
        name = "my_feature"
        description = "My custom feature"
        category = "momentum"
        data_type = "ohlcv"

        def compute(self, df):
            return df['close'].pct_change(6)

    reg.register(MyFeature)

    # 列出
    reg.list()

    # 计算
    df = load_data(...)
    values = MyFeature().compute(df)
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import hashlib
import numpy as np
import pandas as pd
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Optional, List, Dict, Any, Type


DB_PATH = Path("D:/XNLH/data/feature_registry.db")


class Feature(ABC):
    """特征基类。所有特征必须继承此类。"""

    name: str = ""
    description: str = ""
    category: str = "unknown"  # momentum / volatility / microstructure / sentiment / flow / trend
    data_type: str = "ohlcv"   # ohlcv / orderbook / any
    version: str = "1.0"

    # 元数据（可选，子类可覆盖）
    prediction_horizon: str = ""    # 预测周期，如 "4h", "15m-1h"
    execution_horizon: str = ""     # 执行周期，如 "4h-24h"
    cost_level: str = ""            # 成本等级：low / medium / high
    regime: str = ""                # 适用市场状态：trend / chop / any
    correlation_cluster: str = ""   # 相关性聚类：momentum / volatility / mean_reversion
    liquidity_req: str = ""         # 流动性需求：high / medium / low
    data_source: str = ""           # 数据来源：ohlcv / orderbook / funding / macro

    @abstractmethod
    def compute(self, df: pd.DataFrame) -> pd.Series:
        """计算特征值。

        Args:
            df: DataFrame，包含 OHLCV 或 orderbook 数据

        Returns:
            pd.Series，特征值
        """
        ...

    def metadata(self) -> Dict[str, Any]:
        """返回特征元信息。"""
        return {
            'name': self.name,
            'description': self.description,
            'category': self.category,
            'data_type': self.data_type,
            'version': self.version,
            'prediction_horizon': self.prediction_horizon,
            'execution_horizon': self.execution_horizon,
            'cost_level': self.cost_level,
            'regime': self.regime,
            'correlation_cluster': self.correlation_cluster,
            'liquidity_req': self.liquidity_req,
            'data_source': self.data_source,
        }


# ============================================================
#  内置特征
# ============================================================

class Ret6h(Feature):
    name = "ret_6h"
    description = "6小时收益率"
    category = "momentum"
    data_type = "ohlcv"
    prediction_horizon = "4h"
    execution_horizon = "4h-24h"
    cost_level = "low"
    regime = "any"
    correlation_cluster = "momentum"
    liquidity_req = "high"
    data_source = "ohlcv"

    def compute(self, df):
        close = df['close'] if 'close' in df.columns else df['last_price']
        return close.pct_change(6)


class Ret24h(Feature):
    name = "ret_24h"
    description = "24小时收益率"
    category = "momentum"
    data_type = "ohlcv"
    prediction_horizon = "24h"
    execution_horizon = "24h-96h"
    cost_level = "low"
    regime = "any"
    correlation_cluster = "momentum"
    liquidity_req = "high"
    data_source = "ohlcv"

    def compute(self, df):
        close = df['close'] if 'close' in df.columns else df['last_price']
        return close.pct_change(24)


class Ret96h(Feature):
    name = "ret_96h"
    description = "96小时收益率"
    category = "momentum"
    data_type = "ohlcv"
    prediction_horizon = "96h"
    execution_horizon = "96h+"
    cost_level = "low"
    regime = "trend"
    correlation_cluster = "momentum"
    liquidity_req = "high"
    data_source = "ohlcv"

    def compute(self, df):
        close = df['close'] if 'close' in df.columns else df['last_price']
        return close.pct_change(96)


class Volatility24h(Feature):
    name = "volatility_24h"
    description = "24小时波动率"
    category = "volatility"
    data_type = "ohlcv"
    prediction_horizon = "24h-96h"
    execution_horizon = "24h+"
    cost_level = "low"
    regime = "any"
    correlation_cluster = "volatility"
    liquidity_req = "high"
    data_source = "ohlcv"

    def compute(self, df):
        close = df['close'] if 'close' in df.columns else df['last_price']
        return close.pct_change().rolling(24).std()


class MACross(Feature):
    name = "ma_cross"
    description = "MA20/MA100 偏离度"
    category = "trend"
    data_type = "ohlcv"
    prediction_horizon = "48h-96h"
    execution_horizon = "48h+"
    cost_level = "low"
    regime = "trend"
    correlation_cluster = "trend"
    liquidity_req = "high"
    data_source = "ohlcv"

    def compute(self, df):
        close = df['close'] if 'close' in df.columns else df['last_price']
        ma20 = close.rolling(20).mean()
        ma100 = close.rolling(100).mean()
        return (ma20 - ma100) / close


class RSI14(Feature):
    name = "rsi_14"
    description = "RSI 14"
    category = "momentum"
    data_type = "ohlcv"
    prediction_horizon = "4h"
    execution_horizon = "4h-12h"
    cost_level = "low"
    regime = "chop"
    correlation_cluster = "momentum"
    liquidity_req = "high"
    data_source = "ohlcv"

    def compute(self, df):
        close = df['close'] if 'close' in df.columns else df['last_price']
        delta = close.diff()
        gain = delta.where(delta > 0, 0).rolling(14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
        rs = gain / (loss + 1e-10)
        return 100 - (100 / (1 + rs))


class ATRPct(Feature):
    name = "atr_pct"
    description = "ATR 百分比"
    category = "volatility"
    data_type = "ohlcv"
    prediction_horizon = "24h-96h"
    execution_horizon = "24h+"
    cost_level = "low"
    regime = "any"
    correlation_cluster = "volatility"
    liquidity_req = "high"
    data_source = "ohlcv"

    def compute(self, df):
        high = df['high']
        low = df['low']
        close = df['close'] if 'close' in df.columns else df['last_price']
        tr = pd.concat([
            high - low,
            (high - close.shift(1)).abs(),
            (low - close.shift(1)).abs(),
        ], axis=1).max(axis=1)
        atr = tr.rolling(14).mean()
        return atr / close


class Imbalance(Feature):
    name = "imbalance"
    description = "盘口 imbalance"
    category = "microstructure"
    data_type = "orderbook"
    prediction_horizon = "10s-5m"
    execution_horizon = "10s-5m"
    cost_level = "high"
    regime = "any"
    correlation_cluster = "microstructure"
    liquidity_req = "very_high"
    data_source = "orderbook"

    def compute(self, df):
        return df['imbalance'] if 'imbalance' in df.columns else pd.Series(0, index=df.index)


class SpreadFactor(Feature):
    name = "spread"
    description = "盘口 spread 百分比"
    category = "microstructure"
    data_type = "orderbook"
    prediction_horizon = "10s-1m"
    execution_horizon = "10s-1m"
    cost_level = "very_high"
    regime = "any"
    correlation_cluster = "microstructure"
    liquidity_req = "very_high"
    data_source = "orderbook"

    def compute(self, df):
        if 'ask' in df.columns and 'bid' in df.columns:
            return (df['ask'] - df['bid']) / df['last_price']
        return pd.Series(0, index=df.index)


class DepthRatio(Feature):
    name = "depth_ratio"
    description = "盘口深度比"
    category = "microstructure"
    data_type = "orderbook"
    prediction_horizon = "10s-5m"
    execution_horizon = "10s-5m"
    cost_level = "high"
    regime = "any"
    correlation_cluster = "microstructure"
    liquidity_req = "very_high"
    data_source = "orderbook"

    def compute(self, df):
        if 'bid_wall_20' in df.columns and 'ask_wall_20' in df.columns:
            return (df['bid_wall_20'] - df['ask_wall_20']) / (df['bid_wall_20'] + df['ask_wall_20'] + 1e-10)
        return pd.Series(0, index=df.index)


# 内置特征列表
BUILTIN_FEATURES = [
    Ret6h, Ret24h, Ret96h,
    Volatility24h, MACross, RSI14, ATRPct,
    Imbalance, SpreadFactor, DepthRatio,
]


# ============================================================
#  Feature Registry
# ============================================================

class FeatureRegistry:
    """特征注册表。"""

    def __init__(self, db_path: str = None):
        self.db_path = db_path or str(DB_PATH)
        self._init_db()
        self._features: Dict[str, Type[Feature]] = {}

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS features (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT,
                category TEXT,
                data_type TEXT,
                version TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                ic REAL,
                best_horizon INTEGER,
                best_ic REAL,
                decay_half_life INTEGER,
                prediction_horizon TEXT,
                execution_horizon TEXT,
                cost_level TEXT,
                regime TEXT,
                correlation_cluster TEXT,
                liquidity_req TEXT,
                data_source TEXT,
                status TEXT DEFAULT 'active',
                compute_hash TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS feature_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                feature_id TEXT NOT NULL,
                experiment_id TEXT,
                ic REAL,
                p_value REAL,
                best_horizon INTEGER,
                best_ic REAL,
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()
        conn.close()

    def register(self, feature_class: Type[Feature]) -> str:
        """注册一个特征类。"""
        name = feature_class.name
        if not name:
            raise ValueError("Feature must have a name")

        feature_id = name.lower().replace(' ', '_').replace('-', '_')
        now = datetime.now().isoformat()

        # 计算 compute 函数 hash
        import inspect
        source = inspect.getsource(feature_class.compute)
        compute_hash = hashlib.sha256(source.encode()).hexdigest()[:16]

        conn = sqlite3.connect(self.db_path)
        existing = conn.execute("SELECT id FROM features WHERE id = ?", (feature_id,)).fetchone()

        # 获取元数据
        meta = feature_class().metadata() if hasattr(feature_class, 'metadata') else {}

        if existing:
            # 更新
            conn.execute("""
                UPDATE features SET
                description=?, category=?, data_type=?, version=?,
                updated_at=?, compute_hash=?,
                prediction_horizon=?, execution_horizon=?, cost_level=?,
                regime=?, correlation_cluster=?, liquidity_req=?, data_source=?
                WHERE id=?
            """, (feature_class.description, feature_class.category,
                  feature_class.data_type, feature_class.version,
                  now, compute_hash,
                  meta.get('prediction_horizon', ''), meta.get('execution_horizon', ''),
                  meta.get('cost_level', ''), meta.get('regime', ''),
                  meta.get('correlation_cluster', ''), meta.get('liquidity_req', ''),
                  meta.get('data_source', ''), feature_id))
        else:
            # 新增
            conn.execute("""
                INSERT INTO features
                (id, name, description, category, data_type, version,
                 created_at, updated_at, compute_hash,
                 prediction_horizon, execution_horizon, cost_level,
                 regime, correlation_cluster, liquidity_req, data_source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (feature_id, name, feature_class.description,
                  feature_class.category, feature_class.data_type,
                  feature_class.version, now, now, compute_hash,
                  meta.get('prediction_horizon', ''), meta.get('execution_horizon', ''),
                  meta.get('cost_level', ''), meta.get('regime', ''),
                  meta.get('correlation_cluster', ''), meta.get('liquidity_req', ''),
                  meta.get('data_source', '')))

        conn.commit()
        conn.close()

        self._features[feature_id] = feature_class
        return feature_id

    def register_builtin(self):
        """注册所有内置特征。"""
        for cls in BUILTIN_FEATURES:
            self.register(cls)
        print(f"Registered {len(BUILTIN_FEATURES)} builtin features")

    def get(self, feature_id: str) -> Optional[Type[Feature]]:
        """获取特征类。"""
        if feature_id in self._features:
            return self._features[feature_id]
        # 尝试从内置特征中查找
        for cls in BUILTIN_FEATURES:
            if cls.name == feature_id:
                self._features[feature_id] = cls
                return cls
        return None

    def list_all(self) -> List[Dict]:
        """列出所有特征。"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM features ORDER BY category, name").fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def record_metrics(self, feature_id: str, ic: float, p_value: float,
                       best_horizon: int, best_ic: float, experiment_id: str = ""):
        """记录特征指标。"""
        now = datetime.now().isoformat()
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            INSERT INTO feature_metrics
            (feature_id, experiment_id, ic, p_value, best_horizon, best_ic, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (feature_id, experiment_id, ic, p_value, best_horizon, best_ic, now))

        # 更新 feature 表
        conn.execute("""
            UPDATE features SET ic=?, best_horizon=?, best_ic=?, updated_at=?
            WHERE id=?
        """, (ic, best_horizon, best_ic, now, feature_id))

        conn.commit()
        conn.close()

    def compute_feature(self, feature_id: str, df: pd.DataFrame) -> Optional[pd.Series]:
        """计算特征值。"""
        cls = self.get(feature_id)
        if cls is None:
            print(f"Feature not found: {feature_id}")
            return None
        return cls().compute(df)

    def compute_all(self, df: pd.DataFrame, data_type: str = None) -> pd.DataFrame:
        """计算所有注册特征。

        Args:
            df: 数据
            data_type: 只计算指定类型的特征（ohlcv / orderbook）

        Returns:
            DataFrame，每列一个特征
        """
        features = self.list_all()
        result = pd.DataFrame(index=df.index)

        for f in features:
            if data_type and f['data_type'] != data_type and f['data_type'] != 'any':
                continue
            cls = self.get(f['id'])
            if cls:
                try:
                    values = cls().compute(df)
                    result[f['id']] = values
                except Exception as e:
                    print(f"Error computing {f['id']}: {e}")

        return result


def main():
    """CLI: python -m features.feature_registry list|register"""
    import sys

    reg = FeatureRegistry()

    if len(sys.argv) < 2 or sys.argv[1] == "list":
        reg.register_builtin()
        features = reg.list_all()
        if not features:
            print("No features registered.")
            return
        print(f"{'ID':<20} {'Cat':<12} {'Pred':<10} {'Exec':<10} {'Cost':<8} {'Regime':<8} {'IC':>8} {'BestH':>6}")
        print("-" * 85)
        for f in features:
            ic = f"{f['ic']:.4f}" if f['ic'] else "-"
            bh = f"{f['best_horizon']}h" if f['best_horizon'] else "-"
            pred = f.get('prediction_horizon', '') or '-'
            exec_h = f.get('execution_horizon', '') or '-'
            cost = f.get('cost_level', '') or '-'
            regime = f.get('regime', '') or '-'
            print(f"{f['id']:<20} {f['category']:<12} {pred:<10} {exec_h:<10} {cost:<8} {regime:<8} {ic:>8} {bh:>6}")

    elif sys.argv[1] == "register":
        reg.register_builtin()
        print("Done")

    else:
        print(f"Usage: python -m features.feature_registry list|register")


if __name__ == "__main__":
    main()
