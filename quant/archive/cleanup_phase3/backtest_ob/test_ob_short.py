"""
盘口 SHORT Imbalance 回测
========================
训练/测试分割: 美股开盘时间 2026-07-06 13:30 UTC (21:30 UTC+8)

策略参数 (已冻结):
- Signal: imbalance > 0.5 → SHORT
- TP: 0.5%, SL: 1%, Hold: 4h
- Position: 20%, Leverage: 2x
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3
import pandas as pd
import numpy as np
from pathlib import Path

# === 配置 ===
DB_PATH = Path('D:/XNLH/data/orderbook.db')  # 本地同步的数据
SPLIT_TIME = '2026-07-06T13:30:00'  # 美股开盘 UTC

TARGET_COINS = [
    'SNDK/USDT:USDT', 'MU/USDT:USDT', 'SKHYNIX/USDT:USDT',
    'HYPE/USDT:USDT', 'ZEC/USDT:USDT', 'SPCX/USDT:USDT',
    'XAU/USDT:USDT', 'SOXL/USDT:USDT', 'SOL/USDT:USDT',
]

# 冻结参数
IMB_THRESHOLD = 0.5
TP_PCT = 0.5
SL_PCT = 1.0
HOLD_HOURS = 4
POS_PCT = 0.2
LEVERAGE = 2.0


def load_data(symbol, split_time=SPLIT_TIME):
    """加载盘口数据，返回训练集和测试集"""
    conn = sqlite3.connect(DB_PATH)
    query = f"""
        SELECT timestamp, symbol, last_price, bid, ask, spread,
               bid_wall_20, ask_wall_20, imbalance
        FROM snapshots
        WHERE symbol = ?
        ORDER BY timestamp
    """
    df = pd.read_sql_query(query, conn, params=(symbol,))
    conn.close()

    if df.empty:
        return None, None

    df['timestamp'] = pd.to_datetime(df['timestamp'])
    train = df[df['timestamp'] < split_time].copy()
    test = df[df['timestamp'] >= split_time].copy()
    return train, test


def generate_signals(df, threshold=IMB_THRESHOLD):
    """生成SHORT信号: imbalance > threshold → 做空"""
    signals = (df['imbalance'] > threshold).astype(int)
    return signals


def backtest_short(data, signals, tp_pct=TP_PCT, sl_pct=SL_PCT,
                   hold_hours=HOLD_HOURS, pos_pct=POS_PCT, leverage=LEVERAGE):
    """
    SHORT 回测引擎
    - Entry: signal=1 → 下一根bar做空 (卖空)
    - Exit: TP / SL / 时间限制
    - PnL: margin * (entry_price/exit_price - 1) * leverage - fee
    """
    fee_taker = 0.0005
    fee_maker = 0.0002
    slippage_bps = 1.0
    latency_bars = 1

    prices = data['last_price'].values
    times = pd.to_datetime(data['timestamp']).values
    N = len(data)

    capital = 1.0
    position = None
    trades = []
    equity = []

    for i in range(N):
        price = prices[i]
        t = times[i]

        # === CHECK EXIT (平仓) ===
        if position is not None:
            # 做空: 价格下跌赚钱
            ret_from_entry = position['entry_price'] / price - 1  # 正=盈利
            td = pd.Timestamp(t) - pd.Timestamp(position['entry_time'])
            hours_held = td.total_seconds() / 3600

            # 更新最低价 (做空peak是最低价)
            if price < position['lowest']:
                position['lowest'] = price

            exit_reason = None
            if ret_from_entry <= -sl_pct / 100:  # 亏损超过SL
                exit_reason = 'hard_stop'
            elif ret_from_entry >= tp_pct / 100:  # 盈利达到TP
                exit_reason = 'take_profit'
            elif hours_held >= hold_hours:
                exit_reason = 'time_exit'

            if exit_reason:
                # 平仓: 买入平空，有滑点
                exit_slip = price * slippage_bps / 10000
                exit_price = price + exit_slip  # 买入价更高（不利）

                actual_ret = position['entry_price'] / exit_price - 1

                # 手续费
                is_taker = exit_reason in ('hard_stop',)
                fee_rate = fee_taker if is_taker else fee_maker
                fee = position['margin'] * fee_rate

                # PnL = margin * return * leverage - fee
                pnl = position['margin'] * actual_ret * leverage - fee
                capital += position['margin'] + pnl

                trades.append({
                    'entry_time': position['entry_time'],
                    'exit_time': t,
                    'entry_price': position['entry_price'],
                    'exit_price': exit_price,
                    'return': actual_ret,
                    'pnl_on_capital': pnl,
                    'reason': exit_reason,
                    'hours': hours_held,
                    'lowest_ret': position['entry_price'] / position['lowest'] - 1 if position['lowest'] > 0 else 0,
                })
                position = None

        # === CHECK ENTRY (开仓) ===
        if position is None and i >= latency_bars:
            sig_idx = i - latency_bars
            if sig_idx >= 0 and signals.iloc[sig_idx] == 1:
                # 做空: 卖出开仓，有滑点
                entry_slip = price * slippage_bps / 10000
                entry_price = price - entry_slip  # 卖出价更低（不利）

                margin = capital * pos_pct
                if margin > 0.01:
                    position = {
                        'entry_price': entry_price,
                        'entry_time': t,
                        'margin': margin,
                        'lowest': entry_price,
                    }
                    capital -= margin

        # Track equity
        eq = capital
        if position:
            # 持仓中: unrealized PnL
            eq += position['margin'] * (position['entry_price'] / price)
        equity.append({'timestamp': t, 'equity': eq})

    # 强制平仓
    if position:
        price = prices[-1]
        exit_slip = price * slippage_bps / 10000
        exit_price = price + exit_slip
        actual_ret = position['entry_price'] / exit_price - 1
        fee = position['margin'] * fee_taker
        pnl = position['margin'] * actual_ret * leverage - fee
        capital += position['margin'] + pnl
        trades.append({
            'entry_time': position['entry_time'],
            'exit_time': times[-1],
            'entry_price': position['entry_price'],
            'exit_price': exit_price,
            'return': actual_ret,
            'pnl_on_capital': pnl,
            'reason': 'end_of_data',
            'hours': 0,
            'lowest_ret': 0,
        })

    return trades, pd.DataFrame(equity)


def summarize(trades, equity_df, label=''):
    """输出回测摘要"""
    if not trades:
        print(f'\n  [{label}] 无交易')
        return {}

    wins = [t for t in trades if t['pnl_on_capital'] > 0]
    losses = [t for t in trades if t['pnl_on_capital'] <= 0]

    eq = equity_df['equity'].values
    peak = np.maximum.accumulate(eq)
    dd = (eq - peak) / peak

    win_rets = [t['return'] for t in wins]
    loss_rets = [t['return'] for t in losses]

    stats = {
        'trades': len(trades),
        'wins': len(wins),
        'losses': len(losses),
        'win_rate': len(wins) / len(trades) * 100,
        'avg_return': np.mean([t['return'] for t in trades]) * 100,
        'avg_win': np.mean(win_rets) * 100 if win_rets else 0,
        'avg_loss': np.mean(loss_rets) * 100 if loss_rets else 0,
        'total_return': (eq[-1] / eq[0] - 1) * 100,
        'max_drawdown': dd.min() * 100,
        'profit_factor': abs(sum(t['pnl_on_capital'] for t in wins)) /
                         abs(sum(t['pnl_on_capital'] for t in losses))
                         if losses and sum(t['pnl_on_capital'] for t in losses) != 0 else float('inf'),
    }

    print(f'\n  [{label}]')
    print(f'  交易次数: {stats["trades"]}  (赢{stats["wins"]} / 亏{stats["losses"]})')
    print(f'  胜率: {stats["win_rate"]:.1f}%')
    print(f'  平均收益: {stats["avg_return"]:.3f}%')
    print(f'  平均赢: {stats["avg_win"]:.3f}%  平均亏: {stats["avg_loss"]:.3f}%')
    print(f'  盈亏比: {abs(stats["avg_win"]/stats["avg_loss"]):.2f}' if stats['avg_loss'] != 0 else '  盈亏比: inf')
    print(f'  总收益: {stats["total_return"]:.3f}%')
    print(f'  最大回撤: {stats["max_drawdown"]:.3f}%')
    print(f'  Profit Factor: {stats["profit_factor"]:.2f}')

    # 退出原因统计
    reasons = {}
    for t in trades:
        r = t['reason']
        reasons[r] = reasons.get(r, 0) + 1
    print(f'  退出原因: {reasons}')

    return stats


def run():
    print('=' * 60)
    print('  SHORT Imbalance > 0.5 回测')
    print('  训练/测试分割: 2026-07-06 13:30 UTC (美股开盘)')
    print('=' * 60)

    all_train_stats = []
    all_test_stats = []

    for coin in TARGET_COINS:
        print(f'\n{"="*50}')
        print(f'  {coin}')
        print(f'{"="*50}')

        train, test = load_data(coin)
        if train is None or test is None:
            print(f'  无数据，跳过')
            continue

        print(f'  训练集: {len(train)} rows ({train["timestamp"].min()} to {train["timestamp"].max()})')
        print(f'  测试集: {len(test)} rows ({test["timestamp"].min()} to {test["timestamp"].max()})')

        # 训练集回测
        train_signals = generate_signals(train)
        n_signals_train = train_signals.sum()
        print(f'  训练集信号数: {n_signals_train}')

        if n_signals_train > 0:
            train_trades, train_eq = backtest_short(train, train_signals)
            stats = summarize(train_trades, train_eq, f'{coin} 训练集')
            if stats:
                stats['coin'] = coin
                all_train_stats.append(stats)

        # 测试集回测
        test_signals = generate_signals(test)
        n_signals_test = test_signals.sum()
        print(f'  测试集信号数: {n_signals_test}')

        if n_signals_test > 0:
            test_trades, test_eq = backtest_short(test, test_signals)
            stats = summarize(test_trades, test_eq, f'{coin} 测试集')
            if stats:
                stats['coin'] = coin
                all_test_stats.append(stats)

    # 汇总
    print('\n' + '=' * 60)
    print('  汇总')
    print('=' * 60)

    for label, stats_list in [('训练集', all_train_stats), ('测试集', all_test_stats)]:
        if not stats_list:
            print(f'\n  [{label}] 无交易')
            continue

        total_trades = sum(s['trades'] for s in stats_list)
        total_wins = sum(s['wins'] for s in stats_list)
        avg_wr = total_wins / total_trades * 100 if total_trades else 0
        avg_ret = np.mean([s['avg_return'] for s in stats_list])

        print(f'\n  [{label}]')
        print(f'  总交易: {total_trades}  总赢: {total_wins}')
        print(f'  整体胜率: {avg_wr:.1f}%')
        print(f'  平均每笔收益: {avg_ret:.3f}%')

        # 每币明细
        print(f'\n  {"币种":<20s} {"交易":>5s} {"胜率":>6s} {"平均收益":>8s} {"总收益":>8s} {"最大回撤":>8s}')
        print(f'  {"-"*55}')
        for s in stats_list:
            print(f'  {s["coin"]:<20s} {s["trades"]:>5d} {s["win_rate"]:>5.1f}% {s["avg_return"]:>7.3f}% {s["total_return"]:>7.3f}% {s["max_drawdown"]:>7.3f}%')


if __name__ == '__main__':
    run()
