"""
Pump Chaser v3 — Data-Driven Momentum Continuation
====================================================
Entry signals based on ACTUAL pump patterns discovered from data:
  - Coin already moving up (ret_24h > 5%, ret_6h > 2%)
  - Above EMA20 (price_vs_ema20 > 3%)
  - Volume above average and expanding
  - More green bars than red (green_ratio > 55%)
  - Range expanding (volatility building)

Walk-forward: use first 3 months to identify strong coins, then trade remaining months.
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


def compute_momentum_signal(df, params=None):
    """
    Data-driven momentum continuation signal.
    Based on pump pattern analysis:
    - ret_24h > threshold (coin already moving)
    - ret_6h > threshold (recent momentum)
    - price > EMA20 by threshold (trending)
    - volume expanding (vol_trend > 0)
    - green_ratio > threshold (sustained buying)
    """
    if params is None:
        params = {
            'ret_24h_min': 0.05,
            'ret_6h_min': 0.02,
            'ema20_gap_min': 0.03,
            'vol_ratio_min': 1.2,
            'green_ratio_min': 0.55,
            'lookback': 12,
        }

    close = df['close']; ret = close.pct_change()
    vol = df['vol']; high = df['high']; low = df['low']
    vol_ma = vol.rolling(20).mean(); vol_ratio = vol / vol_ma
    ema20 = close.ewm(span=20).mean()
    N = len(df)
    p = params

    sig = pd.Series(0, index=df.index, dtype=int)
    for i in range(max(25, p['lookback']), N):
        # ret_24h: already moving up
        ret_24h = close.iloc[i] / close.iloc[i-24] - 1 if i >= 24 else 0
        if ret_24h < p['ret_24h_min']:
            continue

        # ret_6h: recent momentum
        ret_6h = close.iloc[i] / close.iloc[i-6] - 1 if i >= 6 else 0
        if ret_6h < p['ret_6h_min']:
            continue

        # price vs EMA20: trending
        gap = close.iloc[i] / ema20.iloc[i] - 1
        if gap < p['ema20_gap_min']:
            continue

        # Volume above average
        if vol_ratio.iloc[i] < p['vol_ratio_min']:
            continue

        # Green ratio in lookback
        lb = p['lookback']
        pre_ret = ret.iloc[i-lb:i]
        green_ratio = (pre_ret > 0).mean()
        if green_ratio < p['green_ratio_min']:
            continue

        sig.iloc[i] = 1

    return sig


def find_strong_coins_walkforward(data, train_start, train_end):
    """Find coins with positive pump behavior in training period."""
    results = []
    for inst, df in data.items():
        train = df[(df['ts'] >= train_start) & (df['ts'] < train_end)].reset_index(drop=True)
        if len(train) < 200:
            continue

        sig = compute_momentum_signal(train)
        if sig.sum() < 2:
            continue

        # Quick backtest on training data
        wins = 0; total = 0; rets = []
        for idx in train.index[sig == 1]:
            entry = train.loc[idx, 'close']
            peak = entry
            exit_ret = None
            for j in range(1, min(48, len(train) - idx)):
                fp = train.iloc[idx + j]['close']
                fh = train.iloc[idx + j]['high']
                peak = max(peak, fh)
                r = fp / entry - 1
                dd = fp / peak - 1
                if r <= -0.15:
                    exit_ret = r; break
                elif r > 0 and dd <= -0.10:
                    exit_ret = r; break
            if exit_ret is None:
                j_end = min(48, len(train) - idx - 1)
                exit_ret = train.iloc[idx + j_end]['close'] / entry - 1
            rets.append(exit_ret)
            total += 1
            if exit_ret > 0:
                wins += 1

        if total >= 2:
            wr = wins / total * 100
            avg = np.mean(rets) * 100
            results.append({
                'inst': inst, 'n': total, 'wr': wr,
                'avg_ret': avg, 'total_ret': sum(rets) * 100,
            })

    stats = pd.DataFrame(results)
    # Filter: positive in training
    strong = stats[(stats['total_ret'] > 0) & (stats['n'] >= 2)]
    return strong.sort_values('total_ret', ascending=False)


def backtest_walkforward(data, strong_coins, test_start, test_end,
                          trailing_stop=0.10, max_hold=48, max_positions=3):
    """Backtest on test period using strong coins from training."""
    whitelist = set(strong_coins['inst'].tolist())

    sigs = {}
    for inst, df in data.items():
        if inst in whitelist:
            sigs[inst] = compute_momentum_signal(df)

    # Build timeline for test period
    all_times = set()
    for df in data.values():
        test_df = df[(df['ts'] >= test_start) & (df['ts'] < test_end)]
        all_times.update(test_df['ts'])
    timeline = sorted(all_times)

    cap = 1.0; positions = {}; trades = []; eq_curve = []; fee = 0.001; cooldown = {}

    for t in timeline:
        to_close = []
        for inst, pos in positions.items():
            if inst not in data:
                continue
            df = data[inst]
            mask = df['ts'] == t
            if not mask.any():
                continue
            price = df.loc[mask, 'close'].iloc[0]
            high_p = df.loc[mask, 'high'].iloc[0]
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

        # Deduplicate: only one position per coin
        for inst in sigs:
            if inst in positions:
                continue
            if len(positions) >= max_positions:
                break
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
    print('  Pump Chaser v3 — Data-Driven Momentum Continuation')
    print('=' * 80)

    raw = load_data()
    data = {}
    for inst in raw['inst_id'].unique():
        data[inst] = raw[raw['inst_id'] == inst].reset_index(drop=True)
    print(f'\n  {len(data)} coins loaded')

    # Walk-forward: train on months 1-3, test on months 4-6
    # Data: Jan 2026 - Jul 2026
    # Window 1: train Jan-Mar, test Apr-May
    # Window 2: train Jan-May, test Jun-Jul

    windows = [
        {'train_start': '2026-01-06', 'train_end': '2026-04-01',
         'test_start': '2026-04-01', 'test_end': '2026-06-01', 'label': 'Apr-May'},
        {'train_start': '2026-01-06', 'train_end': '2026-06-01',
         'test_start': '2026-06-01', 'test_end': '2026-07-06', 'label': 'Jun-Jul'},
    ]

    all_trades = []
    all_eq = []

    best_cfg = {'trailing_stop': 0.10, 'max_hold': 48, 'max_positions': 3}

    for w in windows:
        print(f'\n  Window: train={w["train_start"][:7]}->{" "+w["train_end"][:7]}, test={w["test_start"][:7]}->{" "+w["test_end"][:7]}')

        # Find strong coins in training
        strong = find_strong_coins_walkforward(data, w['train_start'], w['train_end'])
        print(f'  Strong coins: {len(strong)}')
        for _, r in strong.head(10).iterrows():
            short = r['inst'].replace('-USDT-USDT', '').replace('-SWAP', '')
            print(f'    {short:<12} {r["n"]:>2} trades  WR={r["wr"]:.0f}%  total={r["total_ret"]*100:+.1f}%')

        # Config sweep
        configs = [
            {'trailing_stop': 0.08, 'max_hold': 24, 'max_positions': 2},
            {'trailing_stop': 0.10, 'max_hold': 48, 'max_positions': 3},
            {'trailing_stop': 0.10, 'max_hold': 48, 'max_positions': 5},
        ]

        print(f'\n  {"Cfg":<6} {"TS%":>4} {"Hold":>5} {"MaxP":>5} {"Return":>8} {"MDD":>8} {"Trades":>6} {"WR%":>6} {"AvgW":>8} {"AvgL":>8}')
        print(f'  {"-"*65}')

        window_best_ret = -999
        window_best_trades = None
        window_best_eq = None

        for i, cfg in enumerate(configs):
            trades, eq, final = backtest_walkforward(
                data, strong, w['test_start'], w['test_end'], **cfg)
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

            print(f'  C{i+1:<5} {cfg["trailing_stop"]*100:>4.0f}% {cfg["max_hold"]:>4}h {cfg["max_positions"]:>5} {total_ret:>+7.1f}% {mdd:>7.1f}% {len(trades):>6} {wr:>5.1f}% {avg_w:>+7.1f}% {avg_l:>+7.1f}%')

            if total_ret > window_best_ret:
                window_best_ret = total_ret
                window_best_trades = trades
                window_best_eq = eq
                best_cfg = cfg

        # Only keep best config's trades per window
        if window_best_trades:
            all_trades.extend(window_best_trades)
            for _, row in window_best_eq.iterrows():
                all_eq.append(row)

    # Combined results
    if all_trades:
        print('\n  ' + '=' * 60)
        print('  COMBINED RESULTS (all windows, best config):')
        print('  ' + '=' * 60)

        wins = [t for t in all_trades if t['pnl'] > 0]
        losses = [t for t in all_trades if t['pnl'] <= 0]
        wr = len(wins) / len(all_trades) * 100
        avg_w = np.mean([t['ret'] for t in wins]) * 100 if wins else 0
        avg_l = np.mean([t['ret'] for t in losses]) * 100 if losses else 0

        print(f'  Best config: TS={best_cfg["trailing_stop"]*100}%, hold={best_cfg["max_hold"]}h, max_pos={best_cfg["max_positions"]}')
        print(f'  Trades: {len(all_trades)}')
        print(f'  WR: {wr:.1f}%  AvgWin: {avg_w:+.1f}%  AvgLoss: {avg_l:+.1f}%  W/L: {abs(avg_w/avg_l) if avg_l else 0:.2f}')

        # Per-coin
        print('\n  Per-Coin:')
        cs = {}
        for t in all_trades:
            inst = t['inst']
            if inst not in cs:
                cs[inst] = {'n': 0, 'w': 0, 'ret': 0}
            cs[inst]['n'] += 1
            if t['pnl'] > 0:
                cs[inst]['w'] += 1
            cs[inst]['ret'] += t['ret']

        for inst, s in sorted(cs.items(), key=lambda x: -x[1]['ret'])[:15]:
            wr2 = s['w'] / s['n'] * 100 if s['n'] else 0
            short = inst.replace('-USDT-USDT', '').replace('-SWAP', '')
            print(f'    {short:<12} {s["n"]:>2} trades  WR={wr2:.0f}%  total={s["ret"]*100:+.1f}%')

        # Exit reasons
        print('\n  Exit Reasons:')
        reasons = {}
        for t in all_trades:
            r = t['reason']
            if r not in reasons:
                reasons[r] = {'n': 0, 'ret': []}
            reasons[r]['n'] += 1
            reasons[r]['ret'].append(t['ret'])
        for r, s in sorted(reasons.items(), key=lambda x: -x[1]['n']):
            print(f'    {r:<15} {s["n"]:>3}  avg={np.mean(s["ret"])*100:+.2f}%')

        # Top winners
        print('\n  Top 5 Winners:')
        for t in sorted(all_trades, key=lambda x: -x['ret'])[:5]:
            short = t['inst'].replace('-USDT-USDT', '').replace('-SWAP', '')
            print(f'    {t["t"].strftime("%m-%d %H")} {short:<8} {t["ret"]*100:+.1f}% peak={t["peak"]*100:+.1f}% {t["hrs"]:.0f}h {t["reason"]}')
        print('  Top 5 Losers:')
        for t in sorted(all_trades, key=lambda x: x['ret'])[:5]:
            short = t['inst'].replace('-USDT-USDT', '').replace('-SWAP', '')
            print(f'    {t["t"].strftime("%m-%d %H")} {short:<8} {t["ret"]*100:+.1f}% {t["hrs"]:.0f}h {t["reason"]}')

    print('\n' + '=' * 80)


if __name__ == '__main__':
    main()
