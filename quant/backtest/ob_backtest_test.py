"""
盘口策略回测 — 测试集 (美股开盘后)
====================================
训练已完成，用美股开盘后的数据做 out-of-sample 测试。

策略: SHORT imbalance > 0.5
参数已冻结: TP 0.5%, SL 1%, 持仓 4h, 仓位 20%, 杠杆 2x
标的: SNDK, MU, SKHYNIX, HYPE, ZEC, SPCX, XAU, SOXL, SOL

时区说明:
  - 服务器数据: UTC
  - 美股开盘: 21:30 北京时间 = 13:30 UTC
  - 测试集起点: 2026-07-06T13:30:00 UTC
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3
import pandas as pd
import numpy as np
import json
import subprocess
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

# === 配置 ===
TEST_START = '2026-07-06T13:30:00'  # 美股开盘 UTC

TARGET_SYMBOLS = [
    'SNDK/USDT:USDT', 'MU/USDT:USDT', 'SKHYNIX/USDT:USDT',
    'HYPE/USDT:USDT', 'ZEC/USDT:USDT', 'SPCX/USDT:USDT',
    'XAU/USDT:USDT', 'SOXL/USDT:USDT', 'SOL/USDT:USDT',
]

# 冻结参数
PARAMS = {
    'imbalance_threshold': 0.5,
    'tp_pct': 0.5,        # %
    'sl_pct': 1.0,        # %
    'max_hold_hours': 4,
    'pos_pct': 0.20,
    'leverage': 2.0,
}


def load_test_data():
    """从服务器加载测试集数据"""
    query = f"""
    SELECT timestamp, symbol, last_price, bid, ask, spread,
           bid_wall_20, ask_wall_20, imbalance
    FROM snapshots
    WHERE timestamp >= '{TEST_START}'
      AND symbol IN ({','.join(f"'{s}'" for s in TARGET_SYMBOLS)})
    ORDER BY symbol, timestamp
    """

    script = f"""
import sqlite3, json
conn = sqlite3.connect('/opt/xnlh/data/orderbook.db')
cur = conn.cursor()
cur.execute('''{query}''')
rows = cur.fetchall()
cols = [d[0] for d in cur.description]
print(json.dumps({{'columns': cols, 'rows': rows}}))
conn.close()
"""

    result = subprocess.run(
        ['ssh', '-o', 'StrictHostKeyChecking=no', 'root@43.160.193.84',
         f'/opt/xnlh/venv/bin/python -c "{script}"'],
        capture_output=True, text=True, timeout=30
    )

    if result.returncode != 0:
        print(f"Error: {result.stderr}")
        return None

    data = json.loads(result.stdout)
    df = pd.DataFrame(data['rows'], columns=data['columns'])
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    print(f"加载 {len(df)} 条记录, {df['symbol'].nunique()} 个币种")
    return df


def run_short_backtest(coin_data, imbalance_threshold=0.5):
    """
    SHORT策略回测 — 纯Python实现
    逻辑: imbalance > threshold 时做空, TP 0.5%, SL 1%, 最长4h
    """
    fee_taker = 0.0005
    fee_maker = 0.0002
    slippage_bps = 1.0
    max_hold_bars = 4 * 1800  # 4h × 1800 bars/h (2s interval)

    capital = 1.0
    pos_pct = PARAMS['pos_pct']
    leverage = PARAMS['leverage']

    position = None
    trades = []
    prices = coin_data['last_price'].values
    imbalances = coin_data['imbalance'].values
    timestamps = coin_data['timestamp'].values
    N = len(prices)

    for i in range(N):
        price = prices[i]
        imb = imbalances[i]
        t = timestamps[i]

        # === CHECK EXIT ===
        if position is not None:
            # SHORT: 盈利 = price下跌
            ret_from_entry = (position['entry_price'] - price) / position['entry_price']

            # 更新最低价 (SHORT的peak是最低价)
            if price < position['lowest']:
                position['lowest'] = price

            ret_from_lowest = (position['lowest'] - price) / position['lowest'] if position['lowest'] > 0 else 0

            bars_held = i - position['entry_idx']
            exit_reason = None

            # TP: 价格下跌超过阈值 (从最低点反弹)
            if ret_from_entry >= PARAMS['tp_pct'] / 100:
                exit_reason = 'tp'
            # SL: 价格上涨超过阈值
            elif ret_from_entry <= -PARAMS['sl_pct'] / 100:
                exit_reason = 'sl'
            # 时间退出
            elif bars_held >= max_hold_bars:
                exit_reason = 'time'

            if exit_reason:
                exit_slip = price * slippage_bps / 10000
                exit_price = price + exit_slip  # SHORT平仓 = 买回, 价格略高

                actual_ret = (position['entry_price'] - exit_price) / position['entry_price']

                # 手续费
                is_taker = exit_reason == 'sl'
                fee_rate = fee_taker if is_taker else fee_maker
                fee = position['margin'] * fee_rate

                # PnL
                pnl = position['margin'] * actual_ret * leverage - fee
                capital += position['margin'] + pnl

                trades.append({
                    'entry_time': str(position['entry_time']),
                    'exit_time': str(t),
                    'entry_price': position['entry_price'],
                    'exit_price': exit_price,
                    'return_pct': actual_ret * 100,
                    'pnl': pnl,
                    'reason': exit_reason,
                    'bars_held': bars_held,
                    'imbalance': position['entry_imbalance'],
                })
                position = None

        # === CHECK ENTRY ===
        if position is None and imb > imbalance_threshold:
            # SHORT entry: 卖出
            entry_slip = price * slippage_bps / 10000
            entry_price = price - entry_slip  # 卖出价略低

            margin = capital * pos_pct
            if margin > 0.01:
                position = {
                    'entry_price': entry_price,
                    'entry_time': t,
                    'entry_idx': i,
                    'entry_imbalance': imb,
                    'margin': margin,
                    'lowest': entry_price,
                }
                capital -= margin

    # 强制平仓
    if position:
        price = prices[-1]
        exit_slip = price * slippage_bps / 10000
        exit_price = price + exit_slip
        actual_ret = (position['entry_price'] - exit_price) / position['entry_price']
        fee = position['margin'] * fee_taker
        pnl = position['margin'] * actual_ret * leverage - fee
        capital += position['margin'] + pnl
        trades.append({
            'entry_time': str(position['entry_time']),
            'exit_time': str(timestamps[-1]),
            'entry_price': position['entry_price'],
            'exit_price': exit_price,
            'return_pct': actual_ret * 100,
            'pnl': pnl,
            'reason': 'end_of_data',
            'bars_held': N - position['entry_idx'],
            'imbalance': position['entry_imbalance'],
        })

    return trades, capital


def calc_summary(trades, final_capital):
    """计算汇总指标"""
    if not trades:
        return {'trades': 0}

    wins = [t for t in trades if t['pnl'] > 0]
    losses = [t for t in trades if t['pnl'] <= 0]
    win_pnl = sum(t['pnl'] for t in wins)
    loss_pnl = abs(sum(t['pnl'] for t in losses))

    return {
        'trades': len(trades),
        'wins': len(wins),
        'losses': len(losses),
        'win_rate': len(wins) / len(trades) * 100,
        'avg_return': np.mean([t['return_pct'] for t in trades]),
        'avg_win': np.mean([t['return_pct'] for t in wins]) if wins else 0,
        'avg_loss': np.mean([t['return_pct'] for t in losses]) if losses else 0,
        'total_return': (final_capital - 1) * 100,
        'profit_factor': win_pnl / loss_pnl if loss_pnl > 0 else float('inf'),
        'avg_bars_held': np.mean([t['bars_held'] for t in trades]),
    }


def main():
    print("=" * 60)
    print("  盘口策略回测 — 测试集 (美股开盘后)")
    print("=" * 60)
    print(f"  策略: SHORT imbalance > {PARAMS['imbalance_threshold']}")
    print(f"  参数: TP {PARAMS['tp_pct']}%, SL {PARAMS['sl_pct']}%, 持仓 {PARAMS['max_hold_hours']}h")
    print(f"  仓位: {PARAMS['pos_pct']*100}% × {PARAMS['leverage']}x")
    print(f"  测试期: {TEST_START} UTC 至今")
    print("=" * 60)

    df = load_test_data()
    if df is None or len(df) == 0:
        print("无数据，退出")
        return

    all_results = []
    all_trades = []

    for symbol in TARGET_SYMBOLS:
        coin = df[df['symbol'] == symbol].copy()
        if len(coin) == 0:
            print(f"\n{symbol}: 无数据")
            continue

        signal_count = (coin['imbalance'] > PARAMS['imbalance_threshold']).sum()
        trades, final_cap = run_short_backtest(coin)
        summary = calc_summary(trades, final_cap)

        all_results.append({'symbol': symbol, 'data_points': len(coin),
                           'signals': signal_count, **summary})
        all_trades.extend([{**t, 'symbol': symbol} for t in trades])

        print(f"\n{symbol}:")
        print(f"  数据点: {len(coin)} | 信号: {signal_count} | 交易: {summary['trades']}")
        if summary['trades'] > 0:
            print(f"  胜率: {summary['win_rate']:.1f}%")
            print(f"  平均收益: {summary['avg_return']:.3f}%")
            print(f"  总收益: {summary['total_return']:.2f}%")
            print(f"  盈亏比: {summary['profit_factor']:.2f}")
            print(f"  平均持仓: {summary['avg_bars_held']*2:.0f}秒")

    # 汇总
    print("\n" + "=" * 60)
    print("  汇总")
    print("=" * 60)

    total_trades = sum(r['trades'] for r in all_results)
    total_signals = sum(r['signals'] for r in all_results)

    if total_trades > 0:
        total_wins = sum(r.get('wins', 0) for r in all_results)
        overall_wr = total_wins / total_trades * 100
        overall_ret = np.mean([t['return_pct'] for t in all_trades])

        print(f"  总信号: {total_signals}")
        print(f"  总交易: {total_trades}")
        print(f"  总胜率: {overall_wr:.1f}%")
        print(f"  平均收益: {overall_ret:.3f}%")

        # 各币种表格
        print(f"\n  {'Symbol':<20} {'Signals':>7} {'Trades':>7} {'WR%':>6} {'AvgRet%':>8} {'TotRet%':>8} {'PF':>6}")
        print(f"  {'-'*70}")
        for r in all_results:
            if r['trades'] > 0:
                print(f"  {r['symbol']:<20} {r['signals']:>7} {r['trades']:>7} "
                      f"{r['win_rate']:>5.1f}% {r['avg_return']:>7.3f}% "
                      f"{r['total_return']:>7.2f}% {r['profit_factor']:>5.2f}")

        # 保存交易记录
        if all_trades:
            pd.DataFrame(all_trades).to_csv(
                'D:/XNLH/quant/backtest/test_results.csv', index=False)
            print(f"\n  交易记录: backtest/test_results.csv")

    else:
        print("  无交易产生")


if __name__ == '__main__':
    main()
