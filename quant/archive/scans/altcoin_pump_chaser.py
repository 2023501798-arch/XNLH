"""
Altcoin Pump Chaser
====================
Monitor all altcoins. When one starts pumping, ride the momentum.

Entry: 3 consecutive green bars + total gain >5% + volume expanding
Exit:  trailing stop 10% (from peak)
       or time exit 48h (pumps don't last forever)
       or signal reversal (2 consecutive red bars)

Key insight: altcoin pumps are asymmetric.
Small loss on failed pumps (-10%), big wins on real pumps (+30-100%).
Need WR > 30% with avg_win/avg_loss > 2 to be profitable.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'D:/XNLH/quant')
import duckdb, pandas as pd, numpy as np

DB = 'D:/XNLH/data/market_data_server.duckdb'

# All altcoins with decent volume
COINS = [
    'PEPE-USDT-SWAP', 'SHIB-USDT-SWAP', 'DOGE-USDT-SWAP',
    'ADA-USDT-SWAP', 'XRP-USDT-SWAP', 'ARB-USDT-SWAP',
    'SUI-USDT-SWAP', 'WIF-USDT-SWAP', 'OP-USDT-SWAP',
    'TRX-USDT-SWAP', 'NEAR-USDT-SWAP', 'DOT-USDT-SWAP',
    'APT-USDT-SWAP', 'UNI-USDT-SWAP', 'SOL-USDT-SWAP',
]


def load_all():
    con = duckdb.connect(DB, read_only=True)
    data = {}
    for inst in COINS:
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


def detect_pump(df, min_green=3, min_gain=0.05, vol_mult=1.3):
    """
    Detect pump signals.
    Returns Series of entry signals (1 = enter).
    """
    close = df['close']; ret = close.pct_change()
    vol = df['vol']
    vol_ma = vol.rolling(20).mean()
    vol_ratio = vol / vol_ma
    N = len(df)

    signal = pd.Series(0, index=df.index, dtype=int)
    for i in range(max(min_green, 21), N):
        # Check N consecutive green bars
        green_streak = all(ret.iloc[i-j] > 0 for j in range(min_green))
        if not green_streak:
            continue

        # Total gain over the streak
        total_gain = close.iloc[i] / close.iloc[i - min_green] - 1
        if total_gain < min_gain:
            continue

        # Volume expanding (at least one bar with high volume)
        has_vol = any(vol_ratio.iloc[i-j] > vol_mult for j in range(min_green))
        if not has_vol:
            continue

        signal.iloc[i] = 1

    return signal


def backtest(data, trailing_stop=0.10, max_hold=48, min_green=3,
             min_gain=0.05, vol_mult=1.3, max_positions=3):
    """
    Backtest pump chasing across all coins.
    """
    # Build signal matrix
    sigs = {}
    for inst, df in data.items():
        sigs[inst] = detect_pump(df, min_green, min_gain, vol_mult)

    # Common timeline
    all_times = set()
    for df in data.values():
        all_times.update(df.index)
    timeline = sorted(all_times)

    capital = 1.0
    positions = {}  # inst -> {entry_price, entry_time, size, peak_price}
    trades = []
    equity_curve = []
    fee = 0.001  # 0.1% per side
    cooldown = {}  # inst -> last exit time (prevent re-entry too soon)

    for t in timeline:
        # Check exits
        to_close = []
        for inst, pos in positions.items():
            if inst not in data or t not in data[inst].index:
                continue
            df = data[inst]
            price = df.loc[t, 'close']
            high_price = df.loc[t, 'high']

            # Update peak
            pos['peak'] = max(pos.get('peak', pos['entry']), high_price)

            ret_pct = price / pos['entry'] - 1
            hours = (t - pos['time']).total_seconds() / 3600
            dd_from_peak = price / pos['peak'] - 1

            exit_reason = None

            # Trailing stop: only after we're in profit
            if ret_pct > 0 and dd_from_peak <= -trailing_stop:
                exit_reason = 'trailing_stop'

            # Hard stop: max loss 1.5x trailing stop
            if ret_pct <= -trailing_stop * 1.5:
                exit_reason = 'hard_stop'

            # Time exit
            if hours >= max_hold:
                exit_reason = 'time_exit'

            # Signal reversal: 2 consecutive red bars while in position
            idx = df.index.get_loc(t)
            if idx >= 2:
                r1 = df['close'].iloc[idx] / df['close'].iloc[idx-1] - 1
                r2 = df['close'].iloc[idx-1] / df['close'].iloc[idx-2] - 1
                if r1 < -0.01 and r2 < -0.01 and hours > 4:
                    exit_reason = 'reversal'

            if exit_reason:
                pnl = pos['size'] * ret_pct * (1 - fee)
                capital += pos['size'] + pnl
                trades.append({
                    'inst': inst, 'entry_time': pos['time'], 'exit_time': t,
                    'entry_price': pos['entry'], 'exit_price': price,
                    'return': ret_pct, 'pnl': pnl, 'reason': exit_reason,
                    'hours': hours, 'peak_ret': pos['peak'] / pos['entry'] - 1,
                })
                cooldown[inst] = t
                to_close.append(inst)

        for inst in to_close:
            del positions[inst]

        # Check for new entries
        for inst in data:
            if inst in positions:
                continue
            if len(positions) >= max_positions:
                break
            if inst in cooldown:
                hours_since = (t - cooldown[inst]).total_seconds() / 3600
                if hours_since < 6:  # 6h cooldown between trades on same coin
                    continue

            if t in sigs[inst].index and sigs[inst].loc[t] == 1:
                price = data[inst].loc[t, 'close']
                # Position size: small (1/max_positions of capital)
                size = capital * (1 / max_positions) * 0.9
                if size < 0.01:
                    continue
                positions[inst] = {
                    'entry': price, 'time': t, 'size': size, 'peak': price
                }
                capital -= size

        # Equity
        eq = capital
        for inst, pos in positions.items():
            if inst in data and t in data[inst].index:
                price = data[inst].loc[t, 'close']
                eq += pos['size'] * (price / pos['entry'])
        equity_curve.append({'time': t, 'equity': eq})

    # Close remaining
    for inst, pos in list(positions.items()):
        if inst in data:
            price = data[inst]['close'].iloc[-1]
            ret_pct = price / pos['entry'] - 1
            pnl = pos['size'] * ret_pct * (1 - fee)
            capital += pos['size'] + pnl
            trades.append({
                'inst': inst, 'entry_time': pos['time'],
                'exit_time': data[inst].index[-1],
                'entry_price': pos['entry'], 'exit_price': price,
                'return': ret_pct, 'pnl': pnl, 'reason': 'end_of_data',
                'hours': 0, 'peak_ret': pos['peak'] / pos['entry'] - 1,
            })

    return trades, pd.DataFrame(equity_curve), capital


def main():
    print('=' * 80)
    print('  Altcoin Pump Chaser')
    print('=' * 80)

    data = load_all()
    print(f'\n  {len(data)} coins loaded')

    # Count signals per coin
    print('\n  Pump signals per coin:')
    for inst, df in data.items():
        sig = detect_pump(df, 3, 0.05, 1.3)
        short = inst.replace('-USDT-SWAP', '')
        if sig.sum() > 0:
            print(f'    {short:<8} {sig.sum():>3} signals')

    # Config sweep
    configs = [
        {'trailing_stop': 0.08, 'max_hold': 24, 'min_green': 3, 'min_gain': 0.05, 'max_positions': 2},
        {'trailing_stop': 0.10, 'max_hold': 48, 'min_green': 3, 'min_gain': 0.05, 'max_positions': 3},
        {'trailing_stop': 0.10, 'max_hold': 48, 'min_green': 3, 'min_gain': 0.03, 'max_positions': 3},
        {'trailing_stop': 0.15, 'max_hold': 72, 'min_green': 3, 'min_gain': 0.05, 'max_positions': 3},
        {'trailing_stop': 0.10, 'max_hold': 48, 'min_green': 2, 'min_gain': 0.03, 'max_positions': 5},
    ]

    print('\n  ' + '-' * 85)
    hdr = '  {:<6} {:>4} {:>5} {:>5} {:>4} {:>5} {:>8} {:>8} {:>6} {:>6} {:>8}'.format(
        'Cfg', 'TS%', 'Hold', 'Gain', 'Grn', 'MaxP', 'Return', 'MDD', 'Trades', 'WR%', 'AvgWin')
    print(hdr)
    print('  ' + '-' * 85)

    best_ret = -999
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
        wins = [t for t in trades if t['pnl'] > 0]
        losses = [t for t in trades if t['pnl'] <= 0]
        wr = len(wins) / len(trades) * 100 if trades else 0
        avg_win = np.mean([t['return'] for t in wins]) * 100 if wins else 0
        avg_loss = np.mean([t['return'] for t in losses]) * 100 if losses else 0

        print('  {:<6} {:>4.0f}% {:>4}h {:>4.0f}% {:>4} {:>5} {:>+7.1f}% {:>7.1f}% {:>6} {:>5.1f}% {:>+7.1f}%'.format(
            f'C{i+1}', cfg['trailing_stop']*100, cfg['max_hold'],
            cfg['min_gain']*100, cfg['min_green'], cfg['max_positions'],
            total_ret, mdd, len(trades), wr, avg_win))

        if total_ret > best_ret:
            best_ret = total_ret
            best_trades = trades
            best_eq = eq
            best_cfg = cfg
            best_wr = wr
            best_avg_win = avg_win
            best_avg_loss = avg_loss

    if best_trades:
        print(f'\n  Best: TS={best_cfg["trailing_stop"]*100}%, hold={best_cfg["max_hold"]}h, '
              f'gain>{best_cfg["min_gain"]*100}%, green={best_cfg["min_green"]}, '
              f'max_pos={best_cfg["max_positions"]}')
        print(f'  WR={best_wr:.1f}%, AvgWin={best_avg_win:+.1f}%, AvgLoss={best_avg_loss:+.1f}%')
        if best_avg_loss != 0:
            print(f'  Win/Loss ratio: {abs(best_avg_win/best_avg_loss):.2f}')

        # Per-coin
        print('\n  Per-Coin:')
        cs = {}
        for t in best_trades:
            inst = t['inst']
            if inst not in cs: cs[inst] = {'n':0,'w':0,'ret':0,'peak':0}
            cs[inst]['n'] += 1
            if t['pnl'] > 0: cs[inst]['w'] += 1
            cs[inst]['ret'] += t['return']
            cs[inst]['peak'] = max(cs[inst]['peak'], t.get('peak_ret', 0))

        for inst, s in sorted(cs.items(), key=lambda x: -x[1]['ret']):
            wr = s['w']/s['n']*100 if s['n'] else 0
            short = inst.replace('-USDT-SWAP','')
            print(f'    {short:<8} {s["n"]:>2} trades  WR={wr:.0f}%  '
                  f'total={s["ret"]*100:+.1f}%  best_peak={s["peak"]*100:+.1f}%')

        # Exit reasons
        print('\n  Exit Reasons:')
        reasons = {}
        for t in best_trades:
            r = t['reason']
            if r not in reasons: reasons[r] = {'n':0,'ret':[]}
            reasons[r]['n'] += 1
            reasons[r]['ret'].append(t['return'])
        for r, s in sorted(reasons.items(), key=lambda x: -x[1]['n']):
            avg = np.mean(s['ret'])*100
            print(f'    {r:<15} {s["n"]:>3} trades  avg={avg:+.2f}%')

        # Best trades
        print('\n  Top 5 Winners:')
        for t in sorted(best_trades, key=lambda x: -x['return'])[:5]:
            short = t['inst'].replace('-USDT-SWAP','')
            print(f'    {t["entry_time"].strftime("%m-%d %H")} {short:<6} '
                  f'{t["return"]*100:+.1f}%  peak={t.get("peak_ret",0)*100:+.1f}%  '
                  f'{t["hours"]:.0f}h  {t["reason"]}')

        # Worst trades
        print('\n  Top 5 Losers:')
        for t in sorted(best_trades, key=lambda x: x['return'])[:5]:
            short = t['inst'].replace('-USDT-SWAP','')
            print(f'    {t["entry_time"].strftime("%m-%d %H")} {short:<6} '
                  f'{t["return"]*100:+.1f}%  {t["hours"]:.0f}h  {t["reason"]}')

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
