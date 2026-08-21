"""
Sector Screener — 美股板块扫描器
=================================
从 alpha_os.db 读取美股日线数据，计算各板块动量，输出板块排名。

核心逻辑:
1. 用 ETF 代理计算板块整体动量 (SMH→半导体, QQQ→科技, XLE→能源...)
2. 用板块内个股动量中位数作为板块动量的交叉验证
3. 合成排名 = ETF动量 (60%) + 个股动量中位数 (40%)
"""

import sqlite3
import pandas as pd
from typing import Dict, List, Tuple
from config import DB_PATH, SECTOR_MAP, ETF_SECTOR_MAP, SECTOR_TO_SYMBOLS, ROTATION_PARAMS


def load_daily_data(symbols: List[str], days: int = 60) -> pd.DataFrame:
    """从 alpha_os.db 加载日线数据"""
    with sqlite3.connect(DB_PATH) as conn:
        placeholders = ','.join('?' * len(symbols))
        df = pd.read_sql_query(
            f"SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_us_1d "
            f"WHERE symbol IN ({placeholders}) ORDER BY ts",
            conn,
            params=symbols
        )
    if df.empty:
        return df
    df['ts'] = pd.to_datetime(df['ts'])
    df.set_index('ts', inplace=True)
    # 取最近 N 天
    cutoff = df.index.max() - pd.Timedelta(days=days)
    return df[df.index >= cutoff]


def calc_momentum(df: pd.DataFrame, symbol: str, lookback: int = 20) -> float:
    """计算动量 (N日收益率)"""
    sym_df = df[df['symbol'] == symbol].sort_index()
    if len(sym_df) < lookback + 1:
        return float('nan')
    close_now = sym_df['close'].iloc[-1]
    close_past = sym_df['close'].iloc[-lookback - 1]
    return (close_now - close_past) / close_past


def calc_volume_avg(df: pd.DataFrame, symbol: str, lookback: int = 20) -> float:
    """计算平均成交量"""
    sym_df = df[df['symbol'] == symbol].sort_index()
    if len(sym_df) < lookback:
        return 0
    return sym_df['volume'].tail(lookback).mean()


def scan_sectors() -> pd.DataFrame:
    """扫描所有板块，返回排名"""
    params = ROTATION_PARAMS
    lookback = params['lookback_days']

    # 加载所有需要的标的
    all_symbols = list(set(list(SECTOR_MAP.keys()) + list(ETF_SECTOR_MAP.keys())))
    df = load_daily_data(all_symbols, days=lookback + 30)
    if df.empty:
        print("No data found in alpha_os.db")
        return pd.DataFrame()

    # 按板块计算
    results = []
    for sector, symbols in SECTOR_TO_SYMBOLS.items():
        # 1. ETF 动量
        etf_symbols = [s for s in symbols if s in ETF_SECTOR_MAP]
        etf_momentum = [calc_momentum(df, s, lookback) for s in etf_symbols]
        etf_momentum = [m for m in etf_momentum if m == m]  # 过滤 NaN
        etf_score = sum(etf_momentum) / len(etf_momentum) if etf_momentum else float('nan')

        # 2. 个股动量中位数
        stock_symbols = [s for s in symbols if s in SECTOR_MAP]
        stock_momentum = [calc_momentum(df, s, lookback) for s in stock_symbols]
        stock_momentum = [m for m in stock_momentum if m == m]
        stock_median = sorted(stock_momentum)[len(stock_momentum) // 2] if stock_momentum else float('nan')

        # 3. 合成得分
        scores = [s for s in [etf_score, stock_median] if s == s]
        if not scores:
            continue
        # ETF 权重 60%, 个股 40%
        if etf_score == etf_score and stock_median == stock_median:
            composite = 0.6 * etf_score + 0.4 * stock_median
        elif etf_score == etf_score:
            composite = etf_score
        else:
            composite = stock_median

        results.append({
            'sector': sector,
            'composite_score': composite,
            'etf_momentum': etf_score,
            'stock_median_momentum': stock_median,
            'n_etfs': len(etf_momentum),
            'n_stocks': len(stock_momentum),
            'symbols': ', '.join(symbols),
        })

    df_result = pd.DataFrame(results).sort_values('composite_score', ascending=False)
    return df_result.reset_index(drop=True)


def get_top_sectors(n: int = 2) -> List[Dict]:
    """获取排名前 N 的板块"""
    df = scan_sectors()
    top = df.head(n)
    print(f"\n{'='*60}")
    print(f"  Sector Rotation — Top {n} Sectors (lookback={ROTATION_PARAMS['lookback_days']}d)")
    print(f"{'='*60}")
    for _, row in top.iterrows():
        print(f"\n  [{row['sector']}]")
        print(f"    Score:      {row['composite_score']:+.2%}")
        print(f"    ETF Mom:    {row['etf_momentum']:+.2%}  ({row['n_etfs']} ETFs)")
        print(f"    Stock Med:  {row['stock_median_momentum']:+.2%}  ({row['n_stocks']} stocks)")
        print(f"    Symbols:    {row['symbols']}")
    return top.to_dict('records')


if __name__ == '__main__':
    result = get_top_sectors(ROTATION_PARAMS['top_sectors'])
    print(f"\n{'='*60}")
    print("Full ranking:")
    print(scan_sectors().to_string(index=False))
