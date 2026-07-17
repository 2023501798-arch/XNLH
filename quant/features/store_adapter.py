"""
Feature Store Adapter
=====================
连接旧 features/store.py 和新 features/feature_registry.py。

旧代码负责计算（59个特征）。
新代码负责注册和管理。

用法:
    from features.store_adapter import register_store_features

    reg = FeatureRegistry()
    register_store_features(reg)

    # 然后通过统一 API 计算
    df = load_data(...)
    values = reg.compute_feature('ret_6h', df)
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import pandas as pd
from typing import Type
from features.feature_registry import Feature, FeatureRegistry


# ============================================================
#  旧特征的元数据映射
# ============================================================

FEATURE_METADATA = {
    # 收益率
    'ret_3h': {'category': 'momentum', 'prediction_horizon': '3h', 'execution_horizon': '3h-12h', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'momentum'},
    'ret_6h': {'category': 'momentum', 'prediction_horizon': '4h', 'execution_horizon': '4h-24h', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'momentum'},
    'ret_12h': {'category': 'momentum', 'prediction_horizon': '12h', 'execution_horizon': '12h-48h', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'momentum'},
    'ret_24h': {'category': 'momentum', 'prediction_horizon': '24h', 'execution_horizon': '24h-96h', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'momentum'},
    'ret_48h': {'category': 'momentum', 'prediction_horizon': '48h', 'execution_horizon': '48h+', 'cost_level': 'low', 'regime': 'trend', 'correlation_cluster': 'momentum'},
    # 波动率
    'volatility_3h': {'category': 'volatility', 'prediction_horizon': '3h-12h', 'execution_horizon': '3h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volatility'},
    'volatility_6h': {'category': 'volatility', 'prediction_horizon': '6h-24h', 'execution_horizon': '6h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volatility'},
    'volatility_12h': {'category': 'volatility', 'prediction_horizon': '12h-48h', 'execution_horizon': '12h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volatility'},
    'volatility_24h': {'category': 'volatility', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volatility'},
    'volatility_48h': {'category': 'volatility', 'prediction_horizon': '48h+', 'execution_horizon': '48h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volatility'},
    # 回撤
    'dd_6h': {'category': 'drawdown', 'prediction_horizon': '6h-24h', 'execution_horizon': '6h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'drawdown'},
    'dd_12h': {'category': 'drawdown', 'prediction_horizon': '12h-48h', 'execution_horizon': '12h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'drawdown'},
    'dd_24h': {'category': 'drawdown', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'drawdown'},
    'dd_48h': {'category': 'drawdown', 'prediction_horizon': '48h+', 'execution_horizon': '48h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'drawdown'},
    # 收益
    'gain_6h': {'category': 'momentum', 'prediction_horizon': '6h-24h', 'execution_horizon': '6h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'momentum'},
    'gain_12h': {'category': 'momentum', 'prediction_horizon': '12h-48h', 'execution_horizon': '12h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'momentum'},
    'gain_24h': {'category': 'momentum', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'momentum'},
    'gain_48h': {'category': 'momentum', 'prediction_horizon': '48h+', 'execution_horizon': '48h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'momentum'},
    # 阳线
    'green_3h': {'category': 'pattern', 'prediction_horizon': '3h-12h', 'execution_horizon': '3h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'pattern'},
    'green_6h': {'category': 'pattern', 'prediction_horizon': '6h-24h', 'execution_horizon': '6h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'pattern'},
    'green_12h': {'category': 'pattern', 'prediction_horizon': '12h-48h', 'execution_horizon': '12h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'pattern'},
    'green_24h': {'category': 'pattern', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'pattern'},
    'green_48h': {'category': 'pattern', 'prediction_horizon': '48h+', 'execution_horizon': '48h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'pattern'},
    # K线形态
    'gap': {'category': 'pattern', 'prediction_horizon': '4h-24h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'pattern'},
    'body_ratio': {'category': 'pattern', 'prediction_horizon': '4h-24h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'pattern'},
    'body_dir': {'category': 'pattern', 'prediction_horizon': '4h', 'execution_horizon': '4h', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'pattern'},
    'upper_wick': {'category': 'pattern', 'prediction_horizon': '4h-24h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'pattern'},
    'lower_wick': {'category': 'pattern', 'prediction_horizon': '4h-24h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'pattern'},
    # 区间位置
    'range_pos_20': {'category': 'range', 'prediction_horizon': '4h-24h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'range'},
    'range_pos_50': {'category': 'range', 'prediction_horizon': '4h-48h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'range'},
    # EMA 偏离
    'ema_10_dist': {'category': 'trend', 'prediction_horizon': '4h-24h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'trend', 'correlation_cluster': 'trend'},
    'ema_20_dist': {'category': 'trend', 'prediction_horizon': '4h-48h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'trend', 'correlation_cluster': 'trend'},
    'ema_50_dist': {'category': 'trend', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'trend', 'correlation_cluster': 'trend'},
    'ema_10_20': {'category': 'trend', 'prediction_horizon': '4h-24h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'trend', 'correlation_cluster': 'trend'},
    'ema_20_50': {'category': 'trend', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'trend', 'correlation_cluster': 'trend'},
    'ema_10_50': {'category': 'trend', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'trend', 'correlation_cluster': 'trend'},
    'ema20_slope': {'category': 'trend', 'prediction_horizon': '4h-24h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'trend', 'correlation_cluster': 'trend'},
    'ema50_slope': {'category': 'trend', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'trend', 'correlation_cluster': 'trend'},
    # RSI
    'rsi': {'category': 'momentum', 'prediction_horizon': '4h-12h', 'execution_horizon': '4h-12h', 'cost_level': 'low', 'regime': 'chop', 'correlation_cluster': 'momentum'},
    # 连续
    'streak': {'category': 'pattern', 'prediction_horizon': '4h-24h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'pattern'},
    # 动量比
    'mom_3_12': {'category': 'momentum', 'prediction_horizon': '12h-48h', 'execution_horizon': '12h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'momentum'},
    'mom_6_24': {'category': 'momentum', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'momentum'},
    'mom_12_48': {'category': 'momentum', 'prediction_horizon': '48h+', 'execution_horizon': '48h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'momentum'},
    # 成交量比
    'vol_ratio_3h': {'category': 'volume', 'prediction_horizon': '3h-12h', 'execution_horizon': '3h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volume'},
    'vol_ratio_6h': {'category': 'volume', 'prediction_horizon': '6h-24h', 'execution_horizon': '6h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volume'},
    'vol_ratio_12h': {'category': 'volume', 'prediction_horizon': '12h-48h', 'execution_horizon': '12h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volume'},
    'vol_ratio_24h': {'category': 'volume', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volume'},
    'vol_ratio_48h': {'category': 'volume', 'prediction_horizon': '48h+', 'execution_horizon': '48h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volume'},
    # 成交量变化
    'vol_z': {'category': 'volume', 'prediction_horizon': '4h-24h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volume'},
    'vol_change': {'category': 'volume', 'prediction_horizon': '4h-24h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volume'},
    'vol_accel': {'category': 'volume', 'prediction_horizon': '4h-24h', 'execution_horizon': '4h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volume'},
    'vol_trend': {'category': 'volume', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volume'},
    # 区间比
    'range_ratio_3h': {'category': 'volatility', 'prediction_horizon': '3h-12h', 'execution_horizon': '3h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volatility'},
    'range_ratio_6h': {'category': 'volatility', 'prediction_horizon': '6h-24h', 'execution_horizon': '6h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volatility'},
    'range_ratio_12h': {'category': 'volatility', 'prediction_horizon': '12h-48h', 'execution_horizon': '12h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volatility'},
    'range_ratio_24h': {'category': 'volatility', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'volatility'},
    # 趋势/波动状态
    'trend_bull': {'category': 'regime', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'trend', 'correlation_cluster': 'regime'},
    'trend_bear': {'category': 'regime', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'trend', 'correlation_cluster': 'regime'},
    'vol_regime': {'category': 'regime', 'prediction_horizon': '24h-96h', 'execution_horizon': '24h+', 'cost_level': 'low', 'regime': 'any', 'correlation_cluster': 'regime'},
}


# ============================================================
#  Adapter: 旧特征 → 新 Registry
# ============================================================

def make_feature_class(name: str, meta: dict) -> Type[Feature]:
    """动态创建 Feature 子类。"""
    feature_name = name  # 闭包捕获

    class DynamicFeature(Feature):
        def compute(self, df):
            from features.store import compute_features
            features_df = compute_features(df)
            if feature_name in features_df.columns:
                return features_df[feature_name]
            return pd.Series(0, index=df.index)

    DynamicFeature.name = name
    DynamicFeature.description = f"From features/store.py: {name}"
    DynamicFeature.category = meta.get('category', 'unknown')
    DynamicFeature.data_type = 'ohlcv'
    DynamicFeature.version = '1.0'
    DynamicFeature.prediction_horizon = meta.get('prediction_horizon', '')
    DynamicFeature.execution_horizon = meta.get('execution_horizon', '')
    DynamicFeature.cost_level = meta.get('cost_level', '')
    DynamicFeature.regime = meta.get('regime', '')
    DynamicFeature.correlation_cluster = meta.get('correlation_cluster', '')
    DynamicFeature.liquidity_req = 'high'
    DynamicFeature.data_source = 'ohlcv'
    DynamicFeature.__name__ = f"Feature_{name}"

    return DynamicFeature


def register_store_features(reg: FeatureRegistry):
    """将旧 Feature Store 的 59 个特征注册到新 Registry。"""
    count = 0
    for name in FEATURE_METADATA:
        meta = FEATURE_METADATA[name]
        cls = make_feature_class(name, meta)
        reg.register(cls)
        count += 1
    print(f"Registered {count} features from store.py")
    return count


def list_store_features():
    """列出旧 Feature Store 的所有特征及其元数据。"""
    print(f"{'Name':<20} {'Category':<12} {'Pred':<10} {'Exec':<10} {'Cluster':<12}")
    print("-" * 70)
    for name, meta in FEATURE_METADATA.items():
        print(f"{name:<20} {meta['category']:<12} {meta['prediction_horizon']:<10} {meta['execution_horizon']:<10} {meta['correlation_cluster']:<12}")


def main():
    """CLI: python -m features.store_adapter list|register"""
    import sys

    if len(sys.argv) < 2 or sys.argv[1] == "list":
        list_store_features()
    elif sys.argv[1] == "register":
        reg = FeatureRegistry()
        register_store_features(reg)
    else:
        print("Usage: python -m features.store_adapter list|register")


if __name__ == "__main__":
    main()
