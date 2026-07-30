"""
Shadow系统对齐回测 — 2026年6-7月
=================================
参数完全匹配Shadow系统，验证因子在近期的表现。
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import os
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backtest.engine import SLTPEngine

# ============================================================
# 参数（与Shadow系统完全一致）
# ============================================================
LOOKBACK = 168
THRESHOLD = 20
FIXED_SL = 0.05
TRAILING_SL = 0.04
TAKE_PROFIT = 0.05
MAX_HOLD = 24  # 小时
FEE = 0.0007  # 0.07%

# IC权重（固定）
IC_WEIGHTS = {
    'BTC': 0.30,
    'HYPE': 0.334,
    'ZEC': 0.366,
}

# 回测区间
START_DATE = '2026-06-01'
END_DATE = '2026-07-21'

DB_OI = 'D:/XNLH/data/alpha_os.db'
DB_PRICE = 'D:/XNLH/data/clean_data.db'

# 价格数据映射
PRICE_MAP = {
    'BTC': 'BTC-BINANCE',
    'HYPE': 'HYPE-BINANCE',
    'ZEC': 'ZEC-BINANCE',
}


def load_data(symbol, start, end):
    """加载OI和价格数据并计算因子。"""
    # 加载OI数据
    conn_oi = sqlite3.connect(DB_OI)
    oi = pd.read_sql(
        'SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts',
        conn_oi, params=(symbol,)
    )
    conn_oi.close()

    if len(oi) == 0:
        return None

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts')

    # 加载价格数据
    conn_price = sqlite3.connect(DB_PRICE)
    price_symbol = PRICE_MAP.get(symbol, f'{symbol}-BINANCE')
    price = pd.read_sql(
        f'SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol="{price_symbol}" ORDER BY ts',
        conn_price
    )
    conn_price.close()

    if len(price) == 0:
        return None

    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts')

    # 合并OI和价格
    merged = oi.join(price, how='inner').dropna()

    # 计算因子: pct_change(24)
    merged['factor'] = merged['oi_value'].pct_change(24)

    # 截取区间
    merged = merged[start:end]

    return merged


def generate_signals(oi_data, symbol):
    """生成脉冲信号（与AlphaEngine一致）。"""
    factor = oi_data['factor'].dropna()

    if len(factor) < LOOKBACK + 1:
        return pd.Series(0, index=oi_data.index, name='signal')

    signals = pd.Series(0, index=factor.index, name='signal')

    for i in range(LOOKBACK, len(factor)):
        current = factor.iloc[i]
        window = factor.iloc[i - LOOKBACK:i]  # 不包含当前值

        if len(window) < 30:
            continue

        p_high = np.percentile(window, 100 - THRESHOLD)
        p_low = np.percentile(window, THRESHOLD)

        if current >= p_high:
            signals.iloc[i] = 1  # LONG
        elif current <= p_low:
            signals.iloc[i] = -1  # SHORT

    return signals


def run_single_backtest(symbol, weight):
    """跑单个标的回测。"""
    print(f'\n{"="*60}')
    print(f'  {symbol} (权重: {weight*100:.1f}%)')
    print(f'{"="*60}')

    # 加载数据
    oi = load_data(symbol, START_DATE, END_DATE)
    if oi is None or len(oi) < LOOKBACK + 50:
        print(f'  [SKIP] {symbol}: 数据不足')
        return None

    print(f'  数据: {len(oi)} bars ({oi.index[0]} → {oi.index[-1]})')

    # 生成信号
    signals = generate_signals(oi, symbol)

    # 使用实际价格数据
    df = pd.DataFrame({
        'open': oi['open'],
        'high': oi['high'],
        'low': oi['low'],
        'close': oi['close'],
    }, index=oi.index)

    # 过滤有效信号
    valid_signals = signals[signals != 0]
    print(f'  信号: {len(valid_signals)} (LONG: {(valid_signals == 1).sum()}, SHORT: {(valid_signals == -1).sum()})')

    if len(valid_signals) == 0:
        print(f'  [SKIP] {symbol}: 无信号')
        return None

    # 跑回测
    engine = SLTPEngine(
        fixed_sl=FIXED_SL,
        trailing_sl=TRAILING_SL,
        take_profit=TAKE_PROFIT,
        pos_size=weight,
        fee=FEE,
        max_hold=MAX_HOLD,
    )

    results, trades, equity = engine.run(df, signals)

    # 输出结果
    print(f'\n  --- 结果 ---')
    print(f'  交易数: {results.get("Trades", 0)}')
    print(f'  胜率:   {results.get("WR%", 0):.1f}%')
    print(f'  平均盈利: {results.get("AvgWin%", 0):.2f}%')
    print(f'  平均亏损: {results.get("AvgLoss%", 0):.2f}%')
    print(f'  盈亏比:   {results.get("PF", 0):.2f}')
    print(f'  总收益:   {results.get("TotalRet%", 0):.2f}%')
    print(f'  最大回撤: {results.get("MDD%", 0):.2f}%')
    print(f'  Sharpe:   {results.get("Sharpe", 0):.2f}')

    return {
        'symbol': symbol,
        'weight': weight,
        'results': results,
        'trades': trades,
        'equity': equity,
        'signals': signals,
    }


def run_portfolio_backtest():
    """跑组合回测。"""
    print('\n' + '='*70)
    print('  Shadow系统对齐回测')
    print(f'  区间: {START_DATE} → {END_DATE}')
    print(f'  因子: oi_val_chg_24h (lookback={LOOKBACK}, threshold={THRESHOLD}%)')
    print(f'  风控: SL={FIXED_SL*100}%, TP={TAKE_PROFIT*100}%, Trail={TRAILING_SL*100}%, MaxHold={MAX_HOLD}h')
    print('='*70)

    # 跑每个标的
    all_results = {}
    for symbol, weight in IC_WEIGHTS.items():
        result = run_single_backtest(symbol, weight)
        if result:
            all_results[symbol] = result

    if not all_results:
        print('\n[ERROR] 无有效回测结果')
        return

    # 组合统计
    print('\n' + '='*70)
    print('  组合回测结果')
    print('='*70)

    # 汇总交易
    total_trades = sum(r['results'].get('Trades', 0) for r in all_results.values())
    # 胜率需要从交易记录计算
    all_trades_list = []
    for r in all_results.values():
        all_trades_list.extend(r['trades'])
    total_wins = sum(1 for t in all_trades_list if t.get('pnl', 0) > 0)
    total_losses = sum(1 for t in all_trades_list if t.get('pnl', 0) < 0)

    print(f'\n  标的数: {len(all_results)}')
    print(f'  总交易: {total_trades}')
    print(f'  总胜率: {total_wins/total_trades*100:.1f}%' if total_trades > 0 else '  总胜率: N/A')

    # 每个标的详情
    print(f'\n  {"标的":<8} {"权重":>6} {"交易":>6} {"胜率":>8} {"收益":>10} {"回撤":>8} {"Sharpe":>8}')
    print(f'  {"-"*60}')

    for symbol, r in all_results.items():
        res = r['results']
        print(f'  {symbol:<8} {r["weight"]*100:>5.1f}% {res.get("Trades", 0):>6} '
              f'{res.get("WR%", 0):>7.1f}% {res.get("TotalRet%", 0):>9.2f}% '
              f'{res.get("MDD%", 0):>7.2f}% {res.get("Sharpe", 0):>8.2f}')

    # 导出交易记录
    all_trades = []
    for symbol, r in all_results.items():
        for t in r['trades']:
            t['symbol'] = symbol
            all_trades.append(t)

    if all_trades:
        trades_df = pd.DataFrame(all_trades)
        csv_path = 'D:/XNLH/quant/backtest/shadow_match_trades.csv'
        trades_df.to_csv(csv_path, index=False)
        print(f'\n  交易记录已导出: {csv_path}')

    return all_results


if __name__ == '__main__':
    results = run_portfolio_backtest()
