"""
Pump Chaser — Filtered Version
================================
Only trade coins that historically show positive pump behavior.
Filter: WR>55%, total_ret>0, N>=10

Backtests with position sizing: top N coins, equal weight.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np
from datetime import datetime, timedelta

DB_PATH = '/opt/xnlh/data/full_market.db'


def load_data():
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql("SELECT inst_id, ts, open, high, low, close, vol FROM klines WHERE bar='1H' ORDER BY inst_id, ts", conn)
    conn.close()
    df['ts'] = pd.to_datetime(df['ts'])
    return df


def detect_pump(df, min_green=3, min_gain=0.05, vol_mult=1.3):
    close = df['close']; ret = close.pct_change(); vol = df['vol']
    vol_ma = vol.rolling(20).mean(); vol_ratio = vol / vol_ma
    N = len(df)
    sig = pd.Series(0, index=df.index, dtype=int)
    for i in range(max(min_green, 21), N):
        if not all(ret.iloc[i-j] > 0 for j in range(min_green)):
            continue
        gain = close.iloc[i] / close.iloc[i - min_green] - 1
        if gain < min_gain:
            continue
        has_vol = any(vol_ratio.iloc[i-j] > vol_mult for j in range(min_green))
        if not has_vol:
            continue
        sig.iloc[i] = 1
    return sig


def find_strong_coins(data, lookback_months=4):
    """Find coins with positive pump history in recent months."""
    now = max(df['ts'].max() for df in data.values())
    cutoff = now - pd.DateOffset(months=lookback_months)

    coin_stats = []
    for inst, df in data.items():
        recent = df[df['ts'] >= cutoff].reset_index(drop=True)
        if len(recent) < 100:
            continue
        sig = detect_pump(recent)
        if sig.sum() < 3:
            continue

        # Simulate simple exit: hold 48h, trailing stop 10%
        trades = []
        for idx in recent.index[sig == 1]:
            entry_price = recent.loc[idx, 'close']
            peak = entry_price
            exit_ret = None
            for j in range(1, min(48, len(recent) - idx)):
                fp = recent.iloc[idx + j]['close']
                fh = recent.iloc[idx + j]['high']
                peak = max(peak, fh)
                r = fp / entry_price - 1
                dd = fp / peak - 1
                if r <= -0.15:
                    exit_ret = r; break
                elif r > 0 and dd <= -0.10:
                    exit_ret = r; break
            if exit_ret is None:
                j_end = min(48, len(recent) - idx - 1)
                exit_ret = recent.iloc[idx + j_end]['close'] / entry_price - 1
            trades.append(exit_ret)

        n = len(trades)
        wins = sum(1 for t in trades if t > 0)
        wr = wins / n * 100
        avg = np.mean(trades) * 100
        total = sum(trades) * 100

        coin_stats.append({
            'inst': inst, 'n': n, 'wr': wr, 'avg_ret': avg,
            'total_ret': total, 'signals': int(sig.sum()),
        })

    stats = pd.DataFrame(coin_stats)
    # Filter: WR>55%, total>0, N>=3
    strong = stats[(stats['wr'] > 55) & (stats['total_ret'] > 0) & (stats['n'] >= 3)]
    return strong.sort_values('total_ret', ascending=False)


def backtest_filtered(data, strong_coins, trailing_stop=0.10, max_hold=48, max_positions=3):
    """Backtest only on strong coins."""
    whitelist = set(strong_coins['inst'].tolist())

    sigs = {}
    for inst, df in data.items():
        if inst in whitelist:
            sigs[inst] = detect_pump(df)

    all_times = set()
    for df in data.values():
        all_times.update(df['ts'])
    timeline = sorted(all_times)

    cap = 1.0; positions = {}; trades = []; eq_curve = []; fee = 0.001; cooldown = {}

    for t in timeline:
        to_close = []
        for inst, pos in positions.items():
            if inst not in data or t not in data[inst].index:
                continue
            mask = data[inst]['ts'] == t
            if not mask.any():
                continue
            price = data[inst].loc[mask, 'close'].iloc[0]
            high_p = data[inst].loc[mask, 'high'].iloc[0]
            pos['pk'] = max(pos.get('pk', pos['e']), high_p)
            ret = price / pos['e'] - 1
            hrs = (t - pos['t']).total_seconds() / 3600
            dd = price / pos['pk'] - 1
            ex = None
            if ret <= -trailing_stop * 1.5:
                ex = 'hard_stop'
            elif ret > 0 and dd <= -trailing_stop:
                ex = 'trailing_stop'
            elif hrs >= max_hold:
                ex = 'time_exit'
            if ex:
                pnl = pos['sz'] * ret * (1 - fee)
                cap += pos['sz'] + pnl
                trades.append({'inst': inst, 'ret': ret, 'pnl': pnl, 'reason': ex,
                               'hrs': hrs, 'peak': pos['pk'] / pos['e'] - 1, 't': pos['t']})
                cooldown[inst] = t
                to_close.append(inst)
        for inst in to_close:
            del positions[inst]

        for inst in sigs:
            if inst in positions or len(positions) >= max_positions:
                continue
            if inst in cooldown and (t - cooldown[inst]).total_seconds() / 3600 < 6:
                continue
            df = data[inst]
            mask = df['ts'] == t
            if not mask.any():
                continue
            idx = df.index[mask][0]
            if idx < len(sigs[inst]) and sigs[inst].iloc[idx] == 1:
                price = df.loc[mask, 'close'].iloc[0]
                sz = cap / max_positions * 0.9
                if sz < 0.01:
                    continue
                positions[inst] = {'e': price, 't': t, 'sz': sz, 'pk': price}
                cap -= sz

        eq = cap
        for inst, pos in positions.items():
            df = data[inst]
            mask = df['ts'] == t
            if mask.any():
                eq += pos['sz'] * (df.loc[mask, 'close'].iloc[0] / pos['e'])
        eq_curve.append({'t': t, 'eq': eq})

    for inst, pos in list(positions.items()):
        price = data[inst]['close'].iloc[-1]
        ret = price / pos['e'] - 1
        cap += pos['sz'] + pos['sz'] * ret * (1 - fee)
        trades.append({'inst': inst, 'ret': ret, 'pnl': pos['sz'] * ret * (1 - fee),
                       'reason': 'end', 'hrs': 0, 'peak': pos['pk'] / pos['e'] - 1, 't': pos['t']})

    return trades, pd.DataFrame(eq_curve), cap


def main():
    print('=' * 80)
    print('  Pump Chaser — Filtered (Strong Coins Only)')
    print('=' * 80)

    raw = load_data()
    data = {}
    for inst in raw['inst_id'].unique():
        data[inst] = raw[raw['inst_id'] == inst].reset_index(drop=True)
    print(f'\n  {len(data)} coins loaded')

    # Find strong coins
    print('\n  Finding strong coins (lookback=4 months, WR>55%, N>=3)...')
    strong = find_strong_coins(data, lookback_months=4)
    print(f'  {len(strong)} strong coins found:\n')
    print(f'  {"Coin":<18} {"N":>4} {"WR%":>6} {"AvgRet":>8} {"Total":>8}')
    print(f'  {"-"*46}')
    for _, r in strong.head(40).iterrows():
        short = r['inst'].replace('-USDT-USDT', '').replace('-SWAP', '')
        print(f'  {short:<18} {r["n"]:>4.0f} {r["wr"]:>5.1f}% {r["avg_ret"]*100:>+7.2f}% {r["total_ret"]*100:>+7.1f}%')

    # Config sweep
    configs = [
        {'trailing_stop': 0.08, 'max_hold': 24, 'max_positions': 2},
        {'trailing_stop': 0.10, 'max_hold': 48, 'max_positions': 3},
        {'trailing_stop': 0.10, 'max_hold': 48, 'max_positions': 5},
        {'trailing_stop': 0.15, 'max_hold': 72, 'max_positions': 3},
    ]

    print('\n  ' + '-' * 80)
    hdr = '  {:<6} {:>4} {:>5} {:>5} {:>8} {:>8} {:>6} {:>6} {:>8} {:>8}'.format(
        'Cfg', 'TS%', 'Hold', 'MaxP', 'Return', 'MDD', 'Trades', 'WR%', 'AvgWin', 'AvgLoss')
    print(hdr)
    print('  ' + '-' * 80)

    best_ret = -999
    best_trades = None
    best_eq = None
    best_cfg = None

    for i, cfg in enumerate(configs):
        trades, eq, final = backtest_filtered(data, strong, **cfg)
        if not trades:
            continue
        peak = eq['eq'].expanding().max()
        mdd = ((eq['eq'] - peak) / peak).min() * 100
        total_ret = (final - 1) * 100
        wins = [t for t in trades if t['pnl'] > 0]
        losses = [t for t in trades if t['pnl'] <= 0]
        wr = len(wins) / len(trades) * 100 if trades else 0
        avg_w = np.mean([t['ret'] for t in wins]) * 100 if wins else 0
        avg_l = np.mean([t['ret'] for t in losses]) * 100 if losses else 0

        print('  {:<6} {:>4.0f}% {:>4}h {:>5} {:>+7.1f}% {:>7.1f}% {:>6} {:>5.1f}% {:>+7.1f}% {:>+7.1f}%'.format(
            f'C{i+1}', cfg['trailing_stop']*100, cfg['max_hold'], cfg['max_positions'],
            total_ret, mdd, len(trades), wr, avg_w, avg_l))

        if total_ret > best_ret:
            best_ret = total_ret
            best_trades = trades
            best_eq = eq
            best_cfg = cfg

    if best_trades:
        wins = [t for t in best_trades if t['pnl'] > 0]
        losses = [t for t in best_trades if t['pnl'] <= 0]
        wr = len(wins) / len(best_trades) * 100
        avg_w = np.mean([t['ret'] for t in wins]) * 100 if wins else 0
        avg_l = np.mean([t['ret'] for t in losses]) * 100 if losses else 0

        print(f'\n  Best: TS={best_cfg["trailing_stop"]*100}%, hold={best_cfg["max_hold"]}h, max_pos={best_cfg["max_positions"]}')
        print(f'  WR={wr:.1f}%  AvgWin={avg_w:+.1f}%  AvgLoss={avg_l:+.1f}%  W/L={abs(avg_w/avg_l) if avg_l else 0:.2f}')

        # Per-coin
        print('\n  Per-Coin:')
        cs = {}
        for t in best_trades:
            inst = t['inst']
            if inst not in cs:
                cs[inst] = {'n': 0, 'w': 0, 'ret': 0, 'pk': 0}
            cs[inst]['n'] += 1
            if t['pnl'] > 0:
                cs[inst]['w'] += 1
            cs[inst]['ret'] += t['ret']
            cs[inst]['pk'] = max(cs[inst]['pk'], t.get('peak', 0))

        for inst, s in sorted(cs.items(), key=lambda x: -x[1]['ret']):
            wr2 = s['w'] / s['n'] * 100 if s['n'] else 0
            short = inst.replace('-USDT-USDT', '').replace('-SWAP', '')
            print(f'    {short:<12} {s["n"]:>2} trades  WR={wr2:.0f}%  total={s["ret"]*100:+.1f}%  best_peak={s["pk"]*100:+.1f}%')

        # Exit reasons
        print('\n  Exit Reasons:')
        reasons = {}
        for t in best_trades:
            r = t['reason']
            if r not in reasons:
                reasons[r] = {'n': 0, 'ret': []}
            reasons[r]['n'] += 1
            reasons[r]['ret'].append(t['ret'])
        for r, s in sorted(reasons.items(), key=lambda x: -x[1]['n']):
            print(f'    {r:<15} {s["n"]:>3}  avg={np.mean(s["ret"])*100:+.2f}%')

        # Monthly
        print('\n  Monthly:')
        best_eq['month'] = best_eq['t'].dt.to_period('M')
        monthly = best_eq.groupby('month')['eq'].last().pct_change().dropna()
        for m, r in monthly.items():
            bar = '+' * max(0, int(r * 100 / 3)) if r > 0 else '-' * max(0, int(-r * 100 / 3))
            print(f'    {m} {r*100:>+7.1f}%  {bar}')

        # Top winners
        print('\n  Top 5 Winners:')
        for t in sorted(best_trades, key=lambda x: -x['ret'])[:5]:
            short = t['inst'].replace('-USDT-USDT', '').replace('-SWAP', '')
            print(f'    {t["t"].strftime("%m-%d %H")} {short:<8} {t["ret"]*100:+.1f}% peak={t["peak"]*100:+.1f}% {t["hrs"]:.0f}h {t["reason"]}')
        print('  Top 5 Losers:')
        for t in sorted(best_trades, key=lambda x: x['ret'])[:5]:
            short = t['inst'].replace('-USDT-USDT', '').replace('-SWAP', '')
            print(f'    {t["t"].strftime("%m-%d %H")} {short:<8} {t["ret"]*100:+.1f}% {t["hrs"]:.0f}h {t["reason"]}')

    print('\n' + '=' * 80)


if __name__ == '__main__':
    main()
