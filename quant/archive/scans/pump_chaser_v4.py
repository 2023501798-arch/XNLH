"""
Pump Chaser v4
===============
Changes from v3:
- Signal strength ranking (vol_ratio * gain)
- Hard stop 5% (cut fake pumps fast)
- Position: 5% of capital per trade
- Leverage: 2x
- Time exit: 48h
- Trailing stop: 10% (from peak)
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np
from datetime import datetime

DB_PATH = '/opt/xnlh/data/full_market.db'
BLACKLIST = {'OP-USDT-USDT'}


def load_data():
    conn = sqlite3.connect(DB_PATH)
    raw = pd.read_sql("SELECT inst_id, ts, open, high, low, close, vol FROM klines WHERE bar='1H' ORDER BY inst_id, ts", conn)
    conn.close()
    raw['ts'] = pd.to_datetime(raw['ts'])
    data = {}
    for inst in raw['inst_id'].unique():
        data[inst] = raw[raw['inst_id'] == inst].reset_index(drop=True)
    return data


def detect_pumps(df):
    """Detect pump signals. Returns DataFrame with signal strength."""
    close = df['close']; ret = close.pct_change()
    vol = df['vol']; high = df['high']; low = df['low']
    vol_ma = vol.rolling(20).mean()
    vol_ratio = vol / vol_ma
    N = len(df)

    signals = pd.DataFrame(index=df.index)
    signals['signal'] = 0
    signals['strength'] = 0.0

    for i in range(24, N):
        # 3 consecutive green bars
        if not all(ret.iloc[i-j] > 0 for j in range(3)):
            continue
        # 5% gain
        gain = close.iloc[i] / close.iloc[i-3] - 1
        if gain < 0.05:
            continue
        # Volume expanding
        has_vol = any(vol_ratio.iloc[i-j] > 1.3 for j in range(3))
        if not has_vol:
            continue

        signals.iloc[i, signals.columns.get_loc('signal')] = 1
        # Strength = volume ratio * gain (higher = stronger pump)
        strength = vol_ratio.iloc[i] * gain * 100
        signals.iloc[i, signals.columns.get_loc('strength')] = strength

    return signals


def backtest(data, trailing_stop=0.10, hard_stop=0.05, max_hold=48,
             pos_pct=0.05, leverage=2.0, max_positions=10):
    """Backtest with signal ranking and position sizing."""
    # Compute signals for all coins
    sigs = {}
    for inst, df in data.items():
        if inst not in BLACKLIST:
            sig = detect_pumps(df)
            sigs[inst] = sig

    # Timeline
    all_times = set()
    for df in data.values():
        all_times.update(df['ts'])
    timeline = sorted(all_times)

    cap = 1.0
    positions = {}
    trades = []
    eq_curve = []
    fee = 0.001
    cooldown = {}

    for t in timeline:
        # === EXIT LOGIC ===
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
            if ret <= -hard_stop:
                ex = 'hard_stop'
            elif ret > 0 and dd <= -trailing_stop:
                ex = 'trailing_stop'
            elif hrs >= max_hold:
                ex = 'time_exit'

            if ex:
                pnl = pos['sz'] * ret * (1 - fee)
                cap += pos['sz'] + pnl
                trades.append({
                    'inst': inst, 'ret': ret, 'pnl': pnl, 'reason': ex,
                    'hrs': hrs, 'peak': pos['pk'] / pos['e'] - 1,
                    't': pos['t'], 'strength': pos.get('strength', 0),
                })
                cooldown[inst] = t
                to_close.append(inst)

        for inst in to_close:
            del positions[inst]

        # === ENTRY LOGIC: rank by signal strength ===
        candidates = []
        for inst in sigs:
            if inst in positions:
                continue
            if inst in cooldown and (t - cooldown[inst]).total_seconds() / 3600 < 6:
                continue
            df = data[inst]
            mask = df['ts'] == t
            if not mask.any():
                continue
            idx = df.index[mask][0]
            if idx < len(sigs[inst]) and sigs[inst].iloc[idx]['signal'] == 1:
                strength = sigs[inst].iloc[idx]['strength']
                price = df.loc[mask, 'close'].iloc[0]
                candidates.append({
                    'inst': inst, 'price': price, 'strength': strength, 'idx': idx,
                })

        # Sort by strength (strongest first)
        candidates.sort(key=lambda x: -x['strength'])

        # Open positions for top candidates
        slots = max_positions - len(positions)
        for c in candidates[:slots]:
            # Position size: 5% of capital * leverage
            sz = cap * pos_pct * leverage
            if sz < 0.01 or cap < sz:
                continue
            positions[c['inst']] = {
                'e': c['price'], 't': t, 'sz': sz,
                'pk': c['price'], 'strength': c['strength'],
            }
            cap -= sz

        # === EQUITY ===
        eq = cap
        for inst, pos in positions.items():
            df = data[inst]
            mask = df['ts'] == t
            if mask.any():
                eq += pos['sz'] * (df.loc[mask, 'close'].iloc[0] / pos['e'])
        eq_curve.append({'t': t, 'eq': eq})

    # Close remaining
    for inst, pos in list(positions.items()):
        price = data[inst]['close'].iloc[-1]
        ret = price / pos['e'] - 1
        cap += pos['sz'] + pos['sz'] * ret * (1 - fee)
        trades.append({
            'inst': inst, 'ret': ret, 'pnl': pos['sz'] * ret * (1 - fee),
            'reason': 'end', 'hrs': 0, 'peak': pos['pk'] / pos['e'] - 1,
            't': pos['t'], 'strength': pos.get('strength', 0),
        })

    return trades, pd.DataFrame(eq_curve), cap


def main():
    print('=' * 70)
    print('  Pump Chaser v4 — Signal Ranking + 5% Stop + 5% Pos + 2x Lev')
    print('=' * 70)

    data = load_data()
    print(f'  {len(data)} coins loaded')

    # Count signals
    total_sigs = 0
    for inst, df in data.items():
        if inst not in BLACKLIST:
            sig = detect_pumps(df)
            total_sigs += sig['signal'].sum()
    print(f'  {total_sigs} pump signals (5% threshold)')

    # Config sweep
    configs = [
        {'trailing_stop': 0.10, 'hard_stop': 0.05, 'max_hold': 48, 'pos_pct': 0.05, 'leverage': 2.0, 'max_positions': 5},
        {'trailing_stop': 0.10, 'hard_stop': 0.05, 'max_hold': 48, 'pos_pct': 0.05, 'leverage': 2.0, 'max_positions': 10},
        {'trailing_stop': 0.10, 'hard_stop': 0.05, 'max_hold': 48, 'pos_pct': 0.03, 'leverage': 2.0, 'max_positions': 10},
        {'trailing_stop': 0.10, 'hard_stop': 0.05, 'max_hold': 24, 'pos_pct': 0.05, 'leverage': 2.0, 'max_positions': 5},
        {'trailing_stop': 0.15, 'hard_stop': 0.05, 'max_hold': 48, 'pos_pct': 0.05, 'leverage': 2.0, 'max_positions': 5},
    ]

    print(f'\n  {"Cfg":<5} {"TS%":>4} {"SL%":>4} {"Hold":>5} {"Pos%":>5} {"Lev":>4} {"MaxP":>5} {"Return":>8} {"MDD":>8} {"Trades":>7} {"WR%":>6} {"AvgW":>7} {"AvgL":>7} {"W/L":>5}')
    print(f'  {"-"*85}')

    best_ret = -999
    best_trades = None
    best_eq = None
    best_cfg = None

    for i, cfg in enumerate(configs):
        trades, eq, final = backtest(data, **cfg)
        if not trades:
            continue
        peak = eq['eq'].expanding().max()
        mdd = ((eq['eq'] - peak) / peak).min() * 100
        total_ret = (final - 1) * 100
        wins = [t for t in trades if t['pnl'] > 0]
        losses = [t for t in trades if t['pnl'] <= 0]
        wr = len(wins) / len(trades) * 100
        avg_w = np.mean([t['ret'] for t in wins]) * 100 if wins else 0
        avg_l = np.mean([t['ret'] for t in losses]) * 100 if losses else 0
        wl = abs(avg_w / avg_l) if avg_l else 0

        print(f'  C{i+1:<4} {cfg["trailing_stop"]*100:>4.0f}% {cfg["hard_stop"]*100:>3.0f}% {cfg["max_hold"]:>4}h {cfg["pos_pct"]*100:>4.0f}% {cfg["leverage"]:>3.0f}x {cfg["max_positions"]:>5} {total_ret:>+7.1f}% {mdd:>7.1f}% {len(trades):>7} {wr:>5.1f}% {avg_w:>+6.1f}% {avg_l:>+6.1f}% {wl:>4.2f}')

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

        print(f'\n  Best: TS={best_cfg["trailing_stop"]*100}%, SL={best_cfg["hard_stop"]*100}%, '
              f'hold={best_cfg["max_hold"]}h, pos={best_cfg["pos_pct"]*100}%, '
              f'lev={best_cfg["leverage"]}x, max_pos={best_cfg["max_positions"]}')
        print(f'  WR={wr:.1f}%  AvgWin={avg_w:+.1f}%  AvgLoss={avg_l:+.1f}%  W/L={abs(avg_w/avg_l) if avg_l else 0:.2f}')

        # Per-coin
        print(f'\n  Per-Coin (top 15):')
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
        for inst, s in sorted(cs.items(), key=lambda x: -x[1]['ret'])[:15]:
            wr2 = s['w'] / s['n'] * 100 if s['n'] else 0
            short = inst.replace('-USDT-USDT', '').replace('-SWAP', '')
            print(f'    {short:<12} {s["n"]:>3} trades  WR={wr2:.0f}%  total={s["ret"]*100:+.1f}%  best={s["pk"]*100:+.1f}%')

        # Signal strength analysis
        print(f'\n  Signal Strength vs Outcome:')
        strength_bins = [(0, 10), (10, 20), (20, 50), (50, 100), (100, 9999)]
        for lo, hi in strength_bins:
            bin_trades = [t for t in best_trades if lo <= t.get('strength', 0) < hi]
            if bin_trades:
                bin_wr = sum(1 for t in bin_trades if t['pnl'] > 0) / len(bin_trades) * 100
                bin_avg = np.mean([t['ret'] for t in bin_trades]) * 100
                print(f'    strength {lo:>3}-{hi:<4}: {len(bin_trades):>3} trades  WR={bin_wr:.0f}%  avg={bin_avg:+.2f}%')

        # Exit reasons
        print(f'\n  Exit Reasons:')
        reasons = {}
        for t in best_trades:
            r = t['reason']
            if r not in reasons:
                reasons[r] = {'n': 0, 'ret': []}
            reasons[r]['n'] += 1
            reasons[r]['ret'].append(t['ret'])
        for r, s in sorted(reasons.items(), key=lambda x: -x[1]['n']):
            print(f'    {r:<15} {s["n"]:>4}  avg={np.mean(s["ret"])*100:+.2f}%')

        # Monthly
        print(f'\n  Monthly:')
        best_eq['month'] = best_eq['t'].dt.to_period('M')
        monthly = best_eq.groupby('month')['eq'].last().pct_change().dropna()
        for m, r in monthly.items():
            bar = '+' * max(0, int(r * 100 / 3)) if r > 0 else '-' * max(0, int(-r * 100 / 3))
            print(f'    {m} {r*100:>+7.1f}%  {bar}')

        # Top winners
        print(f'\n  Top 5 Winners:')
        for t in sorted(best_trades, key=lambda x: -x['ret'])[:5]:
            short = t['inst'].replace('-USDT-USDT', '').replace('-SWAP', '')
            print(f'    {t["t"].strftime("%m-%d %H")} {short:<10} {t["ret"]*100:+.1f}% peak={t["peak"]*100:+.1f}% str={t["strength"]:.0f} {t["hrs"]:.0f}h {t["reason"]}')

    print('\n' + '=' * 70)


if __name__ == '__main__':
    main()
