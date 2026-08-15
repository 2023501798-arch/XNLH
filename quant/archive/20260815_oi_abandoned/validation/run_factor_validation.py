"""
5-Gate Factor Validation — oiv_chg_6h
=====================================
用修复后的验证管道对实盘因子做完整 5-Gate 验证。
数据源: alpha_os.db (与实盘物理同源)
参数: strategy_config v1.1 (lookback=24, threshold=20, TP=5%, SL=5%, Trail=4%)
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
from validation.pipeline import UnifiedPipeline, print_result


def load_factor_data(conn, symbol):
    """从 alpha_os.db 加载数据并计算 oiv_chg_6h 因子 (与 signal_builder.py 物理同源)。"""
    # OHLCV 1H
    ohlcv = pd.read_sql(
        'SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts',
        conn, params=(symbol,)
    )
    ohlcv['ts'] = pd.to_datetime(ohlcv['ts'], format='mixed', utc=True)
    ohlcv = ohlcv.set_index('ts').sort_index()

    # OI 1H
    oi = pd.read_sql(
        'SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts',
        conn, params=(symbol,)
    )
    oi['ts'] = pd.to_datetime(oi['ts'], format='mixed', utc=True)
    oi = oi.set_index('ts').sort_index()

    # 重采样到 6H
    d6 = ohlcv.resample('6h').agg({
        'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'
    }).dropna()

    o6 = oi['oi_value'].resample('6h').last().dropna()
    o6 = o6[o6 > 0]

    # inner join
    merged = d6.join(o6.rename('oiv'), how='inner').dropna(subset=['oiv'])
    merged['factor'] = merged['oiv'].pct_change()
    merged['factor'] = merged['factor'].replace([np.inf, -np.inf], np.nan)
    merged = merged.dropna(subset=['factor'])

    return merged


def main():
    conn = sqlite3.connect('D:/XNLH/data/alpha_os.db')

    from trading.strategy_config import UNIVERSE as symbols
    all_results = []

    for symbol in symbols:
        print(f'\n{"="*60}')
        print(f'  Validating {symbol} — oiv_chg_6h')
        print(f'{"="*60}')

        df = load_factor_data(conn, symbol)
        print(f'  Data: {len(df)} bars, {df.index[0]} → {df.index[-1]}')

        factor = df['factor']
        ohlcv = df[['open', 'high', 'low', 'close']]

        pipeline = UnifiedPipeline()
        result = pipeline.validate(factor, ohlcv, f'oiv_chg_6h_{symbol}')
        print_result(result)
        all_results.append((symbol, result))

    conn.close()

    # Summary
    print(f'\n{"="*60}')
    print(f'  FACTOR VALIDATION SUMMARY — oiv_chg_6h')
    print(f'{"="*60}')
    for symbol, result in all_results:
        status = '✅ PROCEED' if result.verdict == 'PROCEED' else '❌ REJECT'
        print(f'  {symbol}: {status} ({result.passed}/{result.total})')
        for g in result.gates:
            gate_status = 'PASS' if g.passed else 'FAIL'
            print(f'    {g.name:30s} [{gate_status}]  {g.detail}')
    print(f'{"="*60}')


if __name__ == '__main__':
    main()
