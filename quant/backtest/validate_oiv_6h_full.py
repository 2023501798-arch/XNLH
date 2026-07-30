"""
oiv_chg_6h 完整验证报告
=======================
5-Gate Pipeline + 回测 + 年度分析
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime

sys.path.insert(0, 'D:/XNLH/quant')
from validation.pipeline import UnifiedPipeline, print_result
from backtest.engine import SLTPEngine

DB_OI = 'D:/XNLH/data/alpha_os.db'
DB_PRICE = 'D:/XNLH/data/clean_data.db'

SYMBOLS = ['BTC', 'HYPE', 'ZEC']


def load_data(symbol):
    """加载并聚合6H数据。"""
    conn_oi = sqlite3.connect(DB_OI)
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn_oi, params=(symbol,))
    conn_oi.close()
    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts')

    conn_price = sqlite3.connect(DB_PRICE)
    price = pd.read_sql(f'SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol="{symbol}-BINANCE" ORDER BY ts', conn_price)
    conn_price.close()
    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts')

    merged = oi.join(price, how='inner').dropna()
    merged_6h = merged.resample('6h').agg({
        'oi_value': 'last',
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
    }).dropna()

    merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
    return merged_6h


def run_backtest(data, symbol, weight=0.33):
    """跑回测。"""
    factor = data['factor'].dropna()
    ohlcv = data[['open', 'high', 'low', 'close']]

    # 生成信号
    lookback = 24
    threshold = 20
    signals = pd.Series(0, index=factor.index)
    for i in range(lookback, len(factor)):
        window = factor.iloc[max(0, i-lookback):i]
        if len(window) < 10:
            continue
        val = factor.iloc[i]
        p_high = np.percentile(window, 100 - threshold)
        p_low = np.percentile(window, threshold)
        if val >= p_high:
            signals.iloc[i] = 1
        elif val <= p_low:
            signals.iloc[i] = -1

    # 对齐
    signals = signals.reindex(ohlcv.index).fillna(0).astype(int)

    engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, pos_size=weight, fee=0.0007, max_hold=8)
    results, trades, equity = engine.run(ohlcv, signals)
    return results, trades, equity


def yearly_breakdown(trades, symbol):
    """年度分解。"""
    if not trades:
        return

    df = pd.DataFrame(trades)
    # 检查列名
    if 'entry_idx' in df.columns:
        # 需要从index推断年份
        return

    print(f'\n  {symbol} 年度统计:')
    print(f'  {"年份":<6} {"交易":>6} {"胜率":>8} {"收益":>10} {"PF":>8}')
    print(f'  {"-"*45}')


def main():
    print('\n' + '='*70)
    print('  oiv_chg_6h 完整验证报告')
    print('='*70)

    all_results = {}

    for symbol in SYMBOLS:
        print(f'\n\n{"="*70}')
        print(f'  {symbol}')
        print(f'{"="*70}')

        # 加载数据
        data = load_data(symbol)
        factor = data['factor'].dropna()
        ohlcv = data[['open', 'high', 'low', 'close']]

        print(f'\n  数据: {len(data)} bars ({data.index[0]} -> {data.index[-1]})')
        print(f'  因子: {len(factor)} 有效值')

        # 5-Gate验证
        print(f'\n  --- 5-Gate Pipeline ---')
        pipeline = UnifiedPipeline()
        result = pipeline.validate(factor, ohlcv, factor_name=f'oiv_chg_6h_{symbol}')
        print_result(result)

        # 回测
        print(f'\n  --- 回测结果 ---')
        results, trades, equity = run_backtest(data, symbol)
        print(f'  交易数: {results.get("Trades", 0)}')
        print(f'  胜率:   {results.get("WR%", 0):.1f}%')
        print(f'  平均盈利: {results.get("AvgWin%", 0):.2f}%')
        print(f'  平均亏损: {results.get("AvgLoss%", 0):.2f}%')
        print(f'  盈亏比:   {results.get("PF", 0):.2f}')
        print(f'  总收益:   {results.get("TotalRet%", 0):.2f}%')
        print(f'  最大回撤: {results.get("MDD%", 0):.2f}%')
        print(f'  Sharpe:   {results.get("Sharpe", 0):.2f}')

        all_results[symbol] = {
            'pipeline': result,
            'backtest': results,
            'trades': trades,
        }

    # 汇总
    print(f'\n\n{"="*70}')
    print(f'  汇总对比')
    print(f'{"="*70}')

    print(f'\n  {"标的":<6} {"Pipeline":<12} {"交易":>6} {"胜率":>8} {"PF":>8} {"收益":>10} {"回撤":>8} {"Sharpe":>8}')
    print(f'  {"-"*70}')

    for symbol in SYMBOLS:
        r = all_results[symbol]
        pr = r['pipeline']
        bt = r['backtest']
        verdict = f'{pr.passed}/{pr.total}'
        print(f'  {symbol:<6} {verdict:<12} {bt.get("Trades", 0):>6} '
              f'{bt.get("WR%", 0):>7.1f}% {bt.get("PF", 0):>8.2f} '
              f'{bt.get("TotalRet%", 0):>9.2f}% {bt.get("MDD%", 0):>7.2f}% '
              f'{bt.get("Sharpe", 0):>8.2f}')

    print(f'\n  结论:')
    for symbol in SYMBOLS:
        pr = all_results[symbol]['pipeline']
        if pr.verdict == 'PROCEED':
            print(f'    {symbol}: PROCEED (全部通过)')
        else:
            failed = [g.name for g in pr.gates if not g.passed]
            print(f'    {symbol}: REJECT ({", ".join(failed)})')


if __name__ == '__main__':
    main()
