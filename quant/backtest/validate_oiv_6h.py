"""
验证 oiv_chg_6h 因子是否通过 5-gate 测试
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np

sys.path.insert(0, 'D:/XNLH/quant')
from validation.pipeline import UnifiedPipeline, print_result


DB_OI = 'D:/XNLH/data/alpha_os.db'
DB_PRICE = 'D:/XNLH/data/clean_data.db'


def load_factor_and_price(symbol):
    """加载因子和价格数据。"""
    # OI数据
    conn_oi = sqlite3.connect(DB_OI)
    oi = pd.read_sql(
        'SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts',
        conn_oi, params=(symbol,)
    )
    conn_oi.close()
    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts')

    # 价格数据
    conn_price = sqlite3.connect(DB_PRICE)
    price = pd.read_sql(
        f'SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol="{symbol}-BINANCE" ORDER BY ts',
        conn_price
    )
    conn_price.close()
    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts')

    # 合并
    merged = oi.join(price, how='inner').dropna()

    # 聚合为6H
    merged_6h = merged.resample('6h').agg({
        'oi_value': 'last',
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
    }).dropna()

    # 计算因子
    factor = merged_6h['oi_value'].pct_change(1).dropna()
    ohlcv = merged_6h[['open', 'high', 'low', 'close']]

    return factor, ohlcv


def main():
    print('\n' + '='*70)
    print('  oiv_chg_6h 因子验证 (5-Gate Pipeline)')
    print('='*70)

    for symbol in ['BTC', 'HYPE', 'ZEC']:
        print(f'\n--- {symbol} ---')
        factor, ohlcv = load_factor_and_price(symbol)

        # 只用最近2年数据
        factor = factor['2024-01-01':]
        ohlcv = ohlcv['2024-01-01':]

        print(f'  因子: {len(factor)} bars')
        print(f'  价格: {len(ohlcv)} bars')

        # 运行验证
        pipeline = UnifiedPipeline()
        result = pipeline.validate(factor, ohlcv, factor_name=f'oiv_chg_6h_{symbol}')
        print_result(result)


if __name__ == '__main__':
    main()
