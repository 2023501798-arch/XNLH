"""
标准化盘口回测模板 v2
======================
共享资金池，每币20%仓位，无杠杆，满仓忽略新信号。
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import argparse
import numpy as np
import pandas as pd
from datetime import datetime

from ob_signals import SignalFactory, load_orderbook, split_by_symbol

CONFIG = {
    'signal': 'ask_pressure_vol_only',
    'threshold': 0.3,
    'symbols': ['SNDK', 'MU', 'SKHYNIX', 'HYPE', 'ZEC', 'SPCX', 'XAU', 'SOXL', 'SOL', 'BTC', 'ETH'],
    'direction': 'short',
    'tp_pct': 0.005,
    'sl_pct': 0.01,
    'max_hold_hours': 4,
    'pos_pct': 0.10,       # 10% per position
    'leverage': 5.0,       # 5x杠杆
    'fee_taker': 0.0005,
    'fee_maker': 0.0002,
    'slippage_bps': 2.0,
    'train_end': '2026-07-06 21:30:00',
    'us_hours_only': False,  # 全天24小时
    'data_tz_offset': 0,     # 数据时区偏移(小时)，0=已是北京时间，8=UTC需+8转北京时间
}


def run_backtest_shared(df, cfg):
    """共享资金池回测。所有币种共用一个 capital。

    规则：
    - 每个币种最多持 1 个仓位
    - 每个仓位占用 capital * pos_pct
    - 总仓位不超过 100%（即最多 5 个币种同时持仓）
    - 满仓时新信号忽略
    """
    factory = SignalFactory()
    signal_fn = factory.get(cfg['signal'])
    coins = split_by_symbol(df)

    direction = cfg['direction']
    tp = cfg['tp_pct']
    sl = cfg['sl_pct']
    max_hold = cfg['max_hold_hours']
    pos_pct = cfg['pos_pct']
    leverage = cfg['leverage']
    fee_maker = cfg['fee_maker']
    fee_taker = cfg['fee_taker']
    slip = cfg['slippage_bps'] / 10000

    # 合并所有币种数据，按时间排序
    all_rows = []
    for sym, df_sym in coins.items():
        signals = signal_fn(df_sym, threshold=cfg['threshold'])
        df_sym = df_sym.copy()
        df_sym['signal'] = signals.values
        all_rows.append(df_sym)

    merged = pd.concat(all_rows).sort_values('timestamp').reset_index(drop=True)

    capital = 1000.0
    positions = {}  # symbol -> position dict
    trades = []
    equity = []

    for _, row in merged.iterrows():
        sym = row['symbol']
        price = row['last_price']
        t = row['timestamp']
        sig = row['signal']

        # === EXIT CHECK ===
        if sym in positions:
            pos = positions[sym]
            if direction == 'short':
                ret = (pos['entry_price'] - price) / pos['entry_price']
            else:
                ret = (price - pos['entry_price']) / pos['entry_price']

            hours = (t - pos['entry_time']) / np.timedelta64(1, 'h')
            exit_reason = None

            if ret >= tp:
                exit_reason = 'tp'
            elif ret <= -sl:
                exit_reason = 'sl'
            elif hours >= max_hold:
                exit_reason = 'timeout'

            if exit_reason:
                if direction == 'short':
                    exit_price = price * (1 + slip)
                    actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
                else:
                    exit_price = price * (1 - slip)
                    actual_ret = (exit_price - pos['entry_price']) / pos['entry_price']

                notional = pos['margin'] * leverage
                fee = notional * fee_maker * 2  # 开仓+平仓各收一次
                pnl = notional * actual_ret - fee
                capital += pos['margin'] + pnl

                trades.append({
                    'symbol': sym.replace('/USDT:USDT', ''),
                    'signal_imb': pos['signal_imb'],
                    'entry_time': str(pos['entry_time'])[:19],
                    'exit_time': str(t)[:19],
                    'entry_price': pos['entry_price'],
                    'exit_price': exit_price,
                    'return_pct': actual_ret * 100,
                    'pnl': pnl,
                    'margin': pos['margin'],
                    'reason': exit_reason,
                    'hours': hours,
                })
                del positions[sym]

        # === ENTRY CHECK ===
        if sym not in positions and sig == 1:
            # 美股时段过滤：22:00~04:00 北京时间
            if cfg.get('us_hours_only'):
                from datetime import timedelta as _td
                tz_offset = cfg.get('data_tz_offset', 0)
                t_local = t + _td(hours=tz_offset)
                hour = t_local.hour + t_local.minute / 60.0
                if not (hour >= 22.0 or hour < 4.0):
                    continue

            # Spread 过滤：> 50bps 不开仓
            spread_bps = float(row.get('spread', 0)) / price * 10000 if price > 0 else 0
            if spread_bps > 50:
                continue

            # 检查是否还有可用资金
            total_margin = sum(p['margin'] for p in positions.values())
            available = capital - total_margin
            needed = capital * pos_pct

            if available >= needed and needed > 1.0:
                if direction == 'short':
                    entry_price = price * (1 - slip)
                else:
                    entry_price = price * (1 + slip)

                positions[sym] = {
                    'entry_price': entry_price,
                    'entry_time': t,
                    'margin': needed,
                    'signal_imb': row['imbalance'],
                }
                capital -= needed

        # Track equity
        eq = capital
        for s, p in positions.items():
            if s == sym:
                cur_price = price
            else:
                # 用最近已知价格
                cur_price = p['entry_price']
            if direction == 'short':
                unrealized = p['margin'] * ((p['entry_price'] - cur_price) / p['entry_price']) * leverage
            else:
                unrealized = p['margin'] * ((cur_price - p['entry_price']) / p['entry_price']) * leverage
            eq += p['margin'] + unrealized
        equity.append({'timestamp': t, 'equity': eq})

    # Close remaining positions
    for sym in list(positions.keys()):
        pos = positions[sym]
        last_row = merged[merged['symbol'] == sym].iloc[-1]
        price = last_row['last_price']
        if direction == 'short':
            exit_price = price * (1 + slip)
            actual_ret = (pos['entry_price'] - exit_price) / pos['entry_price']
        else:
            exit_price = price * (1 - slip)
            actual_ret = (exit_price - pos['entry_price']) / pos['entry_price']
        notional = pos['margin'] * leverage
        fee = notional * fee_taker * 2  # 开仓+平仓各收一次
        pnl = notional * actual_ret - fee
        capital += pos['margin'] + pnl
        trades.append({
            'symbol': sym.replace('/USDT:USDT', ''),
            'signal_imb': pos['signal_imb'],
            'entry_time': str(pos['entry_time'])[:19],
            'exit_time': str(last_row['timestamp'])[:19],
            'entry_price': pos['entry_price'],
            'exit_price': exit_price,
            'return_pct': actual_ret * 100,
            'pnl': pnl,
            'margin': pos['margin'],
            'reason': 'end_of_data',
            'hours': 0,
        })

    equity_df = pd.DataFrame(equity)
    if len(equity_df) > 0:
        equity_df = equity_df.groupby('timestamp')['equity'].last().reset_index()
        equity_df = equity_df.sort_values('timestamp').reset_index(drop=True)

    return trades, equity_df


def print_summary(trades, equity_df, label):
    print(f'\n{"="*60}')
    print(f'  {label}')
    print(f'{"="*60}')

    if not trades:
        print('  No trades.')
        return {}

    wins = [t for t in trades if t['pnl'] > 0]
    losses = [t for t in trades if t['pnl'] <= 0]

    total_pnl = sum(t['pnl'] for t in trades)
    win_rate = len(wins) / len(trades) * 100

    avg_win = np.mean([t['return_pct'] for t in wins]) if wins else 0
    avg_loss = np.mean([t['return_pct'] for t in losses]) if losses else 0

    eq = equity_df['equity'].values
    peak = np.maximum.accumulate(eq)
    dd = (eq - peak) / peak
    max_dd = dd.min() * 100

    pf = abs(sum(t['pnl'] for t in wins)) / abs(sum(t['pnl'] for t in losses)) if losses and sum(t['pnl'] for t in losses) != 0 else float('inf')

    print(f'  Trades:      {len(trades)}')
    print(f'  Wins/Losses: {len(wins)}/{len(losses)}')
    print(f'  Win Rate:    {win_rate:.1f}%')
    print(f'  Avg Win:     {avg_win:+.3f}%')
    print(f'  Avg Loss:    {avg_loss:+.3f}%')
    print(f'  Total PnL:   {total_pnl:+.2f} USDT')
    print(f'  Return:      {(eq[-1]/eq[0]-1)*100:+.2f}%')
    print(f'  Max DD:      {max_dd:.2f}%')
    print(f'  Profit Factor: {pf:.2f}')

    # Per-symbol
    print(f'\n  Per-Symbol:')
    print(f'  {"Symbol":<12} {"Trades":>7} {"WR%":>6} {"AvgRet%":>9} {"PnL":>10}')
    print(f'  {"-"*44}')
    for sym in sorted(set(t['symbol'] for t in trades)):
        st = [t for t in trades if t['symbol'] == sym]
        sw = [t for t in st if t['pnl'] > 0]
        wr = len(sw) / len(st) * 100 if st else 0
        avg_r = np.mean([t['return_pct'] for t in st])
        pnl = sum(t['pnl'] for t in st)
        print(f'  {sym:<12} {len(st):>7} {wr:>5.0f}% {avg_r:>+8.3f}% {pnl:>+9.2f}')

    # Exit reasons
    print(f'\n  Exit Reasons:')
    reasons = {}
    for t in trades:
        r = t['reason']
        if r not in reasons:
            reasons[r] = {'count': 0, 'pnl': 0}
        reasons[r]['count'] += 1
        reasons[r]['pnl'] += t['pnl']
    for r, d in sorted(reasons.items()):
        print(f'    {r:<12} {d["count"]:>4} trades  PnL: {d["pnl"]:>+.2f}')

    return {'trades': len(trades), 'wr': win_rate, 'pf': pf, 'mdd': max_dd, 'pnl': total_pnl}


def main():
    parser = argparse.ArgumentParser(description='标准化盘口回测 v2')
    parser.add_argument('--signal', default=CONFIG['signal'])
    parser.add_argument('--threshold', type=float, default=CONFIG['threshold'])
    parser.add_argument('--symbols', default=','.join(CONFIG['symbols']))
    parser.add_argument('--start', default=None)
    parser.add_argument('--end', default=None)
    parser.add_argument('--direction', default=CONFIG['direction'])
    parser.add_argument('--tp', type=float, default=CONFIG['tp_pct'])
    parser.add_argument('--sl', type=float, default=CONFIG['sl_pct'])
    parser.add_argument('--hold', type=float, default=CONFIG['max_hold_hours'])
    parser.add_argument('--walk-forward', action='store_true')
    parser.add_argument('--us-hours', action='store_true', help='只在美股时段交易 (22:00~04:00)')
    parser.add_argument('--tz-offset', type=int, default=0, help='数据时区偏移(小时)，0=北京时间，8=UTC')
    parser.add_argument('--list-signals', action='store_true')
    args = parser.parse_args()

    if args.list_signals:
        factory = SignalFactory()
        for name in factory.list():
            print(f'  {name:<25} {factory.describe(name)}')
        return

    cfg = CONFIG.copy()
    cfg['signal'] = args.signal
    cfg['threshold'] = args.threshold
    cfg['symbols'] = args.symbols.split(',')
    cfg['direction'] = args.direction
    cfg['tp_pct'] = args.tp
    cfg['sl_pct'] = args.sl
    cfg['max_hold_hours'] = args.hold
    cfg['us_hours_only'] = args.us_hours
    cfg['data_tz_offset'] = args.tz_offset

    print(f'Signal: {cfg["signal"]} (threshold={cfg["threshold"]})')
    print(f'Direction: {cfg["direction"]} | TP: {cfg["tp_pct"]*100}% | SL: {cfg["sl_pct"]*100}% | Hold: {cfg["max_hold_hours"]}h')
    print(f'Position: {cfg["pos_pct"]*100}% per coin | Leverage: {cfg["leverage"]}x | Slippage: {cfg["slippage_bps"]}bps')

    print('Loading data...')
    df = load_orderbook(symbols=cfg['symbols'], start=args.start, end=args.end)
    print(f'Loaded {len(df)} rows, {df["symbol"].nunique()} coins')

    if df.empty:
        print('No data found.')
        return

    if args.walk_forward:
        cutoff = pd.Timestamp(cfg['train_end'])
        train = df[df['timestamp'] < cutoff].copy()
        test = df[df['timestamp'] >= cutoff].copy()
        print(f'Train: {len(train)} rows ({train["timestamp"].min()} ~ {train["timestamp"].max()})')
        print(f'Test:  {len(test)} rows ({test["timestamp"].min()} ~ {test["timestamp"].max()})')

        print('\n--- TRAIN ---')
        trades, eq = run_backtest_shared(train, cfg)
        print_summary(trades, eq, 'TRAIN SET')

        print('\n--- TEST ---')
        trades, eq = run_backtest_shared(test, cfg)
        print_summary(trades, eq, 'TEST SET')
    else:
        trades, eq = run_backtest_shared(df, cfg)
        print_summary(trades, eq, f'{cfg["signal"]} @ {cfg["threshold"]}')


if __name__ == '__main__':
    main()
