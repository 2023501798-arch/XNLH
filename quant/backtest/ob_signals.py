"""
Orderbook Signal Factory
========================
标准化盘口信号生成器。每种信号策略注册为一个函数，
接收单币种 DataFrame，返回 signals Series（1=进场, 0=无信号）。

用法:
    from ob_signals import SignalFactory

    # 获取信号
    factory = SignalFactory()
    signals = factory.get("imb_short")(df_coin, threshold=0.5)

    # 列出所有可用信号
    factory.list()

    # 组合信号（AND逻辑）
    signals = factory.combine(["imb_short", "spread_wide"], df_coin)

    # 直接用于回测
    from ob_engine import OBEngine
    engine = OBEngine()
    trades, eq = engine.run(df_coin, signals)

添加新信号:
    1. 写一个函数 def my_signal(df, **params) -> pd.Series
    2. @SignalFactory.register("my_signal") 装饰
    3. 完成，自动可被 factory.get() 和 combine() 使用
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from typing import Callable, Dict, List, Optional

DB_PATH = 'D:/XNLH/data/orderbook.db'  # 本地路径

# ============================================================
#  Signal Registry
# ============================================================

_REGISTRY: Dict[str, Callable] = {}


def register(name: str):
    """装饰器：注册信号函数到全局 registry。"""
    def decorator(fn):
        _REGISTRY[name] = fn
        fn.signal_name = name
        return fn
    return decorator


class SignalFactory:
    """信号工厂，统一接口获取、组合信号。"""

    def get(self, name: str) -> Callable:
        if name not in _REGISTRY:
            raise ValueError(f"Unknown signal: {name}. Available: {list(_REGISTRY.keys())}")
        return _REGISTRY[name]

    def list(self) -> List[str]:
        return sorted(_REGISTRY.keys())

    def combine(self, names: List[str], df: pd.DataFrame,
                logic: str = 'and', **params) -> pd.Series:
        """组合多个信号。

        logic='and': 所有信号同时触发才进场
        logic='or':  任一信号触发即进场
        """
        sigs = [self.get(n)(df, **params) for n in names]
        combined = sigs[0].copy()
        for s in sigs[1:]:
            if logic == 'and':
                combined = combined & s
            else:
                combined = combined | s
        return combined.astype(int)

    def describe(self, name: str) -> str:
        fn = _REGISTRY.get(name)
        if fn and fn.__doc__:
            return fn.__doc__.strip().split('\n')[0]
        return '(no description)'


# ============================================================
#  Data Loader (公用)
# ============================================================

def load_orderbook(symbols: Optional[List[str]] = None,
                   start: Optional[str] = None,
                   end: Optional[str] = None) -> pd.DataFrame:
    """从 orderbook.db 加载盘口数据。

    Args:
        symbols: 币种列表，如 ['SNDK', 'MU']。None=全部
        start: 起始时间 ISO 格式
        end: 结束时间 ISO 格式

    Returns:
        DataFrame with columns: timestamp, symbol, last_price, bid, ask,
        spread, imbalance, bid_wall_20, ask_wall_20, ...
    """
    conn = sqlite3.connect(DB_PATH)

    where = []
    params = []

    if symbols:
        syms = [f'{c}/USDT:USDT' if '/' not in c else c for c in symbols]
        placeholders = ','.join(['?'] * len(syms))
        where.append(f'symbol IN ({placeholders})')
        params.extend(syms)

    if start:
        where.append('timestamp >= ?')
        params.append(start)
    if end:
        where.append('timestamp <= ?')
        params.append(end)

    where_clause = f'WHERE {" AND ".join(where)}' if where else ''

    df = pd.read_sql(f'''
        SELECT timestamp, symbol, last_price, bid, ask, spread,
               imbalance, bid_wall_20, ask_wall_20
        FROM snapshots
        {where_clause}
        ORDER BY symbol, timestamp
    ''', conn, params=params)
    conn.close()

    df['timestamp'] = pd.to_datetime(df['timestamp'], format='mixed')
    return df


def split_by_symbol(df: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    """按币种拆分，返回 {symbol: DataFrame}。"""
    return {sym: g.sort_values('timestamp').reset_index(drop=True)
            for sym, g in df.groupby('symbol')}


# ============================================================
#  信号定义区 — 所有信号在这里注册
# ============================================================

@register("imb_short")
def signal_imbalance_short(df: pd.DataFrame, threshold: float = 0.5, **_) -> pd.Series:
    """SHORT 信号：imbalance > 阈值（买盘远大于卖盘 → 预期反转下跌）。

    冻结参数: threshold=0.5
    适用标的: 小盘山寨币（SNDK/MU/SKHYNIX等），BTC/ETH不适用
    """
    return (df['imbalance'] > threshold).astype(int)


@register("imb_long")
def signal_imbalance_long(df: pd.DataFrame, threshold: float = -0.5, **_) -> pd.Series:
    """LONG 信号：imbalance < 阈值（卖盘远大于买盘 → 预期反转上涨）。

    研究中，尚未验证。
    """
    return (df['imbalance'] < threshold).astype(int)


@register("spread_wide")
def signal_spread_wide(df: pd.DataFrame, quantile: float = 0.8, **_) -> pd.Series:
    """信号：spread 处于高位（流动性差 → 波动可能放大）。

    通常与其他信号组合使用，不单独开仓。
    """
    threshold = df['spread'].quantile(quantile)
    return (df['spread'] > threshold).astype(int)


@register("spread_narrow")
def signal_spread_narrow(df: pd.DataFrame, quantile: float = 0.2, **_) -> pd.Series:
    """信号：spread 处于低位（流动性好 → 执行成本低）。

    用作过滤器：spread 太大时不开仓。
    """
    threshold = df['spread'].quantile(quantile)
    return (df['spread'] <= threshold).astype(int)


@register("imb_extreme")
def signal_imbalance_extreme(df: pd.DataFrame, high: float = 0.7, low: float = -0.7, **_) -> pd.Series:
    """极端 imbalance 信号：>high 或 <low。

    用于测试极端阈值是否比标准阈值更优。
    """
    return ((df['imbalance'] > high) | (df['imbalance'] < low)).astype(int)


@register("wall_dominance")
def signal_wall_dominance(df: pd.DataFrame, ratio: float = 2.0, direction: str = 'short', **_) -> pd.Series:
    """信号：一侧挂单墙是另一侧的 N 倍。

    direction='short': ask_wall > bid_wall * ratio（卖压大 → SHORT）
    direction='long':  bid_wall > ask_wall * ratio（买压大 → LONG）
    """
    if direction == 'short':
        return (df['ask_wall_20'] > df['bid_wall_20'] * ratio).astype(int)
    else:
        return (df['bid_wall_20'] > df['ask_wall_20'] * ratio).astype(int)


@register("imb_short_filtered")
def signal_imbalance_short_filtered(df: pd.DataFrame, threshold: float = 0.5,
                                     max_spread_quantile: float = 0.9, **_) -> pd.Series:
    """SHORT 信号 + spread 过滤：imbalance > 阈值 且 spread 不极端。

    过滤掉流动性极差的时刻，减少滑点损失。
    """
    imb_sig = df['imbalance'] > threshold
    spread_ok = df['spread'] < df['spread'].quantile(max_spread_quantile)
    return (imb_sig & spread_ok).astype(int)


@register("ask_pressure")
def signal_ask_pressure(df: pd.DataFrame, threshold: float = 0.3, **_) -> pd.Series:
    """动量做空：卖压大 → 价格继续下跌。

    imbalance < -threshold 表示卖盘远大于买盘，短期动量向下。
    与 imb_short（均值回归）相反，这是动量信号。
    """
    return (df['imbalance'] < -threshold).astype(int)


@register("ask_pressure_filtered")
def signal_ask_pressure_filtered(df: pd.DataFrame, threshold: float = 0.3,
                                  max_spread_quantile: float = 0.9, **_) -> pd.Series:
    """动量做空 + spread 过滤：卖压大 且 流动性不极端。
    """
    sig = df['imbalance'] < -threshold
    spread_ok = df['spread'] < df['spread'].quantile(max_spread_quantile)
    return (sig & spread_ok).astype(int)


@register("ask_pressure_regime")
def signal_ask_pressure_regime(df: pd.DataFrame, threshold: float = 0.3,
                               trend_window: int = 450, vol_window: int = 450,
                               trend_thresh: float = 0.003, vol_mult: float = 2.0,
                               **_) -> pd.Series:
    """动量做空 + Regime 过滤：排除 uptrend 和高波动。

    15min 价格涨 > 0.3% → uptrend → 不做空
    15min 波动率 > 2x 中位数 → 高波动 → 不做空
    """
    sig = df['imbalance'] < -threshold

    # 15min trend: current price vs 15min ago
    price_15m_ago = df['last_price'].shift(trend_window)
    ret_15m = (df['last_price'] - price_15m_ago) / price_15m_ago
    not_uptrend = ret_15m <= trend_thresh

    # 15min volatility: high-low range
    high_15m = df['last_price'].rolling(vol_window, min_periods=50).max()
    low_15m = df['last_price'].rolling(vol_window, min_periods=50).min()
    range_15m = (high_15m - low_15m) / df['last_price']
    vol_median = range_15m.median()
    not_high_vol = range_15m <= vol_median * vol_mult

    return (sig & not_uptrend & not_high_vol).astype(int)


@register("ask_pressure_vol_only")
def signal_ask_pressure_vol_only(df: pd.DataFrame, threshold: float = 0.3,
                                  vol_window: int = 450, vol_mult: float = 2.0,
                                  **_) -> pd.Series:
    """动量做空 + 仅Vol过滤：只排除高波动，不过滤趋势。

    15min 波动率 > 2x 中位数 → 高波动 → 不做空
    Uptrend 也做空（因为 uptrend+normal vol 仍然盈利）。
    """
    sig = df['imbalance'] < -threshold

    high_15m = df['last_price'].rolling(vol_window, min_periods=50).max()
    low_15m = df['last_price'].rolling(vol_window, min_periods=50).min()
    range_15m = (high_15m - low_15m) / df['last_price']
    vol_median = range_15m.median()
    not_high_vol = range_15m <= vol_median * vol_mult

    return (sig & not_high_vol).astype(int)


@register("wall_short")
def signal_wall_short(df: pd.DataFrame, ratio: float = 1.5, **_) -> pd.Series:
    """卖墙压制做空：ask 挂单墙 > bid 挂单墙 * ratio。

    盘口卖方挂单远大于买方，表示上方抛压沉重。
    """
    return (df['ask_wall_20'] > df['bid_wall_20'] * ratio).astype(int)


@register("wall_short_filtered")
def signal_wall_short_filtered(df: pd.DataFrame, ratio: float = 1.5,
                                max_spread_quantile: float = 0.9, **_) -> pd.Series:
    """卖墙压制做空 + spread 过滤。
    """
    sig = df['ask_wall_20'] > df['bid_wall_20'] * ratio
    spread_ok = df['spread'] < df['spread'].quantile(max_spread_quantile)
    return (sig & spread_ok).astype(int)


@register("bid_drain")
def signal_bid_drain(df: pd.DataFrame, ratio: float = 0.5, **_) -> pd.Series:
    """买盘撤退：bid_wall < ask_wall * ratio。

    买方挂单急剧减少，下方支撑薄弱，容易下跌。
    与 wall_short 类似但方向相反：bid_drain 关注买盘消失，wall_short 关注卖墙出现。
    """
    return (df['bid_wall_20'] < df['ask_wall_20'] * ratio).astype(int)


@register("combo_mom_short")
def signal_combo_mom_short(df: pd.DataFrame, imb_thresh: float = 0.3,
                            wall_ratio: float = 1.2, **_) -> pd.Series:
    """组合动量做空：卖压 + 卖墙同时出现。

    两个条件同时满足才触发，减少假信号。
    """
    imb = df['imbalance'] < -imb_thresh
    wall = df['ask_wall_20'] > df['bid_wall_20'] * wall_ratio
    return (imb & wall).astype(int)


# ============================================================
#  CLI：列出信号 / 查看信号
# ============================================================

if __name__ == '__main__':
    factory = SignalFactory()
    print('\n  Available OB Signals:')
    print(f'  {"-"*50}')
    for name in factory.list():
        desc = factory.describe(name)
        print(f'  {name:<25} {desc}')
    print(f'\n  Total: {len(factory.list())} signals')
