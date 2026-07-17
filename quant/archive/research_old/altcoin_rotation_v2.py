"""
Altcoin Rotation v2 — Pre-Move Detection
==========================================
v1 problem: buying AFTER the move (vol spike + price up = chasing)
v2 fix: detect accumulation BEFORE the price move

New signals (pre-move):
  A1: Volume surging (>1.5x) but price flat (<0.5%) — smart money accumulating
  A2: Volume expanding 3 bars + price holding above EMA20 — stealth accumulation
  A3: Spread tightening + volume increasing — preparing for breakout
  A4: OI increasing + price stable — new positions being built

Exit: longer hold (24-48h), trailing stop instead of fixed TP
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
import duckdb, pandas as pd, numpy as np

DB = 'D:/XNLH/data/market_data_server.duckdb'

ALTCOINS = [
    'PEPE-USDT-SWAP', 'SHIB-USDT-SWAP', 'DOGE-USDT-SWAP',
    'ADA-USDT-SWAP', 'XRP-USDT-SWAP', 'ARB-USDT-SWAP',
    'SUI-USDT-SWAP', 'WIF-USDT-SWAP', 'OP-USDT-SWAP',
    'TRX-USDT-SWAP', 'NEAR-USDT-SWAP', 'DOT-USDT-SWAP',
    'APT-USDT-SWAP', 'UNI-USDT-SWAP', 'SOL-USDT-SWAP',
]


def load_all():
    con = duckdb.connect(DB, read_only=True)
    data = {}
    for inst in ALTCOINS:
        df = con.execute("""
            SELECT ts, open, high, low, close, vol
            FROM klines WHERE inst_id = '{}' AND bar = '1H'
            ORDER BY ts
        """.format(inst)).fetchdf()
        if len(df) > 100:
            df['ts'] = pd.to_datetime(df['ts'])
            df = df.set_index('ts')
            data[inst] = df
    con.close()
    return data


def compute_premove_signals(df):
    """Pre-move accumulation signals."""
    close = df['close']; high = df['high']; low = df['low']
    vol = df['vol']; ret = close.pct_change()
    vol_ma20 = vol.rolling(20).mean()
    vol_ratio = vol / vol_ma20
    ema20 = close.ewm(span=20).mean()
    range_bar = high - low
    range_ma = range_bar.rolling(20).mean()
    N = len(df)

    # A1: Volume surging, price flat — accumulation
    a1 = pd.Series(0, index=df.index, dtype=int)
    for i in range(21, N):
        if vol_ratio.iloc[i] > 1.5 and abs(ret.iloc[i]) < 0.005:
            a1.iloc[i] = 1

    # A2: Volume expanding 3 bars + price above EMA20
    a2 = pd.Series(0, index=df.index, dtype=int)
    for i in range(24, N):
        vol_expanding = (vol_ratio.iloc[i] > vol_ratio.iloc[i-1] and
                        vol_ratio.iloc[i-1] > vol_ratio.iloc[i-2])
        above_ema = close.iloc[i] > ema20.iloc[i]
        if vol_expanding and above_ema and vol_ratio.iloc[i] > 1.2:
            a2.iloc[i] = 1

    # A3: Range contracting + volume building — squeeze
    a3 = pd.Series(0, index=df.index, dtype=int)
    for i in range(24, N):
        range_shrink = (range_bar.iloc[i] < range_ma.iloc[i] * 0.7 and
                       range_bar.iloc[i-1] < range_ma.iloc[i-1] * 0.7)
        vol_build = vol_ratio.iloc[i] > 1.3
        if range_shrink and vol_build:
            a3.iloc[i] = 1

    # A4: Price near EMA20 + volume above average — coiling
    a4 = pd.Series(0, index=df.index, dtype=int)
    for i in range(21, N):
        near_ema = abs(close.iloc[i] / ema20.iloc[i] - 1) < 0.02
        vol_above = vol_ratio.iloc[i] > 1.3
        if near_ema and vol_above:
            a4.iloc[i] = 1

    score = a1 + a2 + a3 + a4
    return score


def backtest(data, top_n=3, hold_hours=24, rebalance_hours=6,
             stop_loss=0.08, trailing_stop=0.05):
    """Backtest with pre-move signals and trailing stop."""
    all_times = set()
    for df in data.values():
        all_times.update(df.index)
    timeline = sorted(all_times)

    scores = {}
    for inst, df in data.items():
        scores[inst] = compute_premove_signals(df)

    capital = 1.0
    positions = {}
    trades = []
    equity_curve = []
    fee = 0.001
    slippage = 0.001

    for t in timeline:
        # Update trailing stop and check exits
        to_close = []
        for inst, pos in positions.items():
            if inst not in data or t not in data[inst].index:
                continue
            price = data[inst].loc[t, 'close']
            ret = price / pos['entry_price'] - 1
            hours_held = (t - pos['entry_time']).total_seconds() / 3600

            # Update peak price for trailing stop
            if price > pos.get('peak_price', pos['entry_price']):
                pos['peak_price'] = price

            exit_reason = None
            if ret <= -stop_loss:
                exit_reason = 'stop_loss'
            elif pos.get('peak_price', 0) > 0:
                drawdown = price / pos['peak_price'] - 1
                if drawdown <= -trailing_stop and ret > 0:
                    exit_reason = 'trailing_stop'
            if hours_held >= hold_hours:
                exit_reason = 'time_exit'
            # Signal fade: score drops to 0 for 2+ consecutive bars
            if scores[inst].get(t, 0) == 0:
                pos['zero_streak'] = pos.get('zero_streak', 0) + 1
                if pos['zero_streak'] >= 3:
                    exit_reason = 'signal_fade'
            else:
                pos['zero_streak'] = 0

            if exit_reason:
                pnl = pos['size'] * ret * (1 - fee - slippage)
                capital += pos['size'] + pnl
                trades.append({
                    'inst': inst, 'entry_time': pos['entry_time'], 'exit_time': t,
                    'entry_price': pos['entry_price'], 'exit_price': price,
                    'return': ret, 'pnl': pnl, 'reason': exit_reason,
                    'hours_held': hours_held,
                })
                to_close.append(inst)

        for inst in to_close:
            del positions[inst]

        # Rebalance
        if t.minute == 0 and t.hour % rebalance_hours == 0:
            current_scores = {}
            for inst in data:
                if t in scores[inst].index:
                    s = scores[inst].loc[t]
                    if s > 0 and inst not in positions:
                        current_scores[inst] = s

            ranked = sorted(current_scores.items(), key=lambda x: -x[1])
            to_buy = [inst for inst, _ in ranked[:top_n - len(positions)]]

            if to_buy and capital > 0:
                n_buy = len(to_buy)
                n_total = top_n
                size_per = min(capital / n_buy, capital * 0.9 / n_total)
                for inst in to_buy:
                    if inst in data and t in data[inst].index:
                        price = data[inst].loc[t, 'close']
                        actual_size = size_per * (1 - fee - slippage)
                        positions[inst] = {
                            'entry_price': price, 'entry_time': t,
                            'size': actual_size, 'peak_price': price, 'zero_streak': 0
                        }
                        capital -= size_per

        # Equity
        total_equity = capital
        for inst, pos in positions.items():
            if inst in data and t in data[inst].index:
                price = data[inst].loc[t, 'close']
                total_equity += pos['size'] * (price / pos['entry_price'])
        equity_curve.append({'time': t, 'equity': total_equity})

    # Close remaining
    for inst, pos in list(positions.items()):
        if inst in data:
            last_price = data[inst]['close'].iloc[-1]
            ret = last_price / pos['entry_price'] - 1
            pnl = pos['size'] * ret * (1 - fee - slippage)
            capital += pos['size'] + pnl
            trades.append({
                'inst': inst, 'entry_time': pos['entry_time'],
                'exit_time': data[inst].index[-1],
                'entry_price': pos['entry_price'], 'exit_price': last_price,
                'return': ret, 'pnl': pnl, 'reason': 'end_of_data',
                'hours_held': 0,
            })

    return trades, pd.DataFrame(equity_curve), capital


def main():
    print('=' * 80)
    print('  Altcoin Rotation v2 — Pre-Move Detection')
    print('=' * 80)

    data = load_all()
    print(f'\n  {len(data)} coins loaded')

    configs = [
        {'top_n': 2, 'hold_hours': 24, 'rebalance_hours': 6, 'stop_loss': 0.08, 'trailing_stop': 0.05},
        {'top_n': 3, 'hold_hours': 24, 'rebalance_hours': 6, 'stop_loss': 0.08, 'trailing_stop': 0.05},
        {'top_n': 3, 'hold_hours': 48, 'rebalance_hours': 8, 'stop_loss': 0.10, 'trailing_stop': 0.06},
        {'top_n': 5, 'hold_hours': 24, 'rebalance_hours': 6, 'stop_loss': 0.08, 'trailing_stop': 0.05},
        {'top_n': 3, 'hold_hours': 24, 'rebalance_hours': 6, 'stop_loss': 0.10, 'trailing_stop': 0.03},
    ]

    print('\n  ' + '-' * 80)
    hdr = '  {:<6} {:>5} {:>6} {:>4} {:>5} {:>5} {:>8} {:>8} {:>6} {:>7}'.format(
        'Cfg', 'TopN', 'Hold', 'RB', 'SL%', 'TS%', 'Return', 'MDD', 'Trades', 'WR%')
    print(hdr)
    print('  ' + '-' * 80)

    best_return = -999
    best_trades = None
    best_eq = None
    best_cfg = None

    for i, cfg in enumerate(configs):
        trades, eq, final = backtest(data, **cfg)
        if not trades:
            continue

        peak = eq['equity'].expanding().max()
        dd = (eq['equity'] - peak) / peak
        mdd = dd.min() * 100
        total_ret = (final - 1) * 100
        wins = sum(1 for t in trades if t['pnl'] > 0)
        wr = wins / len(trades) * 100

        print('  {:<6} {:>5} {:>5}h {:>3}h {:>4.1f}% {:>4.1f}% {:>+7.1f}% {:>7.1f}% {:>6} {:>6.1f}%'.format(
            f'C{i+1}', cfg['top_n'], cfg['hold_hours'], cfg['rebalance_hours'],
            cfg['stop_loss']*100, cfg['trailing_stop']*100,
            total_ret, mdd, len(trades), wr))

        if total_ret > best_return:
            best_return = total_ret
            best_trades = trades
            best_eq = eq
            best_cfg = cfg

    if best_cfg:
        print(f'\n  Best: top_n={best_cfg["top_n"]}, hold={best_cfg["hold_hours"]}h, '
              f'SL={best_cfg["stop_loss"]*100}%, TS={best_cfg["trailing_stop"]*100}%')

        # Per-coin
        print('\n  Per-Coin:')
        coin_stats = {}
        for t in best_trades:
            inst = t['inst']
            if inst not in coin_stats:
                coin_stats[inst] = {'n': 0, 'w': 0, 'ret': 0}
            coin_stats[inst]['n'] += 1
            if t['pnl'] > 0: coin_stats[inst]['w'] += 1
            coin_stats[inst]['ret'] += t['return']

        for inst, s in sorted(coin_stats.items(), key=lambda x: -x[1]['ret']):
            wr = s['w']/s['n']*100 if s['n'] else 0
            avg = s['ret']/s['n']*100 if s['n'] else 0
            short = inst.replace('-USDT-SWAP','')
            print(f'    {short:<8} {s["n"]:>3} trades  WR={wr:.0f}%  avg={avg:+.2f}%  total={s["ret"]*100:+.1f}%')

        # Exit reasons
        print('\n  Exit Reasons:')
        reasons = {}
        for t in best_trades:
            r = t['reason']
            if r not in reasons: reasons[r] = {'n': 0, 'ret': 0}
            reasons[r]['n'] += 1
            reasons[r]['ret'] += t['return']
        for r, s in sorted(reasons.items(), key=lambda x: -x[1]['n']):
            print(f'    {r:<15} {s["n"]:>3} trades  avg={s["ret"]/s["n"]*100:+.2f}%')

        # Monthly
        print('\n  Monthly:')
        best_eq['month'] = best_eq['time'].dt.to_period('M')
        monthly = best_eq.groupby('month')['equity'].last().pct_change().dropna()
        for m, r in monthly.items():
            bar = '+'*max(0,int(r*100/3)) if r > 0 else '-'*max(0,int(-r*100/3))
            print(f'    {m} {r*100:>+7.1f}%  {bar}')

    print('\n' + '=' * 80)


if __name__ == '__main__':
    main()
