"""
Extend full market data to 6 months, then scan all pumps.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import ccxt, sqlite3, time, pandas as pd, numpy as np
from datetime import datetime, timedelta, timezone

DB_PATH = '/opt/xnlh/data/full_market.db'


def create_exchange():
    return ccxt.okx({'enableRateLimit': True})


def extend_data(ex, days=180):
    """Fetch older data for all coins."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    since_ms = int(since.timestamp() * 1000)

    conn = sqlite3.connect(DB_PATH)

    # Get all coins we already have
    coins = [r[0] for r in conn.execute("SELECT DISTINCT inst_id FROM klines").fetchall()]
    print(f'Extending {len(coins)} coins to {days} days...')

    total = len(coins)
    for i, inst_id in enumerate(coins):
        # Check earliest data
        earliest = conn.execute(
            "SELECT MIN(ts) FROM klines WHERE inst_id=?", (inst_id,)
        ).fetchone()[0]

        if earliest and earliest < str(since + timedelta(days=30)):
            continue  # Already have enough data

        symbol = inst_id.replace('-USDT-USDT', '/USDT:USDT').replace('-SWAP', '')

        try:
            all_candles = []
            current_since = since_ms
            while True:
                candles = ex.fetch_ohlcv(symbol, '1h', since=current_since, limit=100)
                if not candles:
                    break
                all_candles.extend(candles)
                if len(candles) < 100:
                    break
                current_since = candles[-1][0] + 1
                time.sleep(0.12)

            if all_candles:
                rows = []
                for c in all_candles:
                    ts = datetime.utcfromtimestamp(c[0] / 1000).strftime('%Y-%m-%d %H:%M:%S')
                    rows.append((inst_id, '1H', ts, c[1], c[2], c[3], c[4], c[5]))
                conn.executemany("INSERT OR IGNORE INTO klines VALUES (?,?,?,?,?,?,?,?)", rows)
                conn.commit()

            if (i + 1) % 30 == 0:
                print(f'  [{i+1}/{total}] done')
            time.sleep(0.1)
        except Exception as e:
            if 'NOT_FOUND' in str(e) or 'does not exist' in str(e):
                continue
            time.sleep(0.3)

    # Summary
    r = conn.execute("SELECT COUNT(*), COUNT(DISTINCT inst_id), MIN(ts), MAX(ts) FROM klines").fetchone()
    print(f'\nTotal: {r[0]} rows, {r[1]} coins, {r[2]} -> {r[3]}')
    conn.close()


def scan_all_pumps():
    """Scan ALL coins for pump signals, return per-coin stats."""
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql("SELECT inst_id, ts, open, high, low, close, vol FROM klines WHERE bar='1H' ORDER BY inst_id, ts", conn)
    conn.close()

    df['ts'] = pd.to_datetime(df['ts'])
    all_results = []

    for inst in df['inst_id'].unique():
        coin = df[df['inst_id'] == inst].reset_index(drop=True)
        if len(coin) < 100:
            continue

        close = coin['close']; ret = close.pct_change(); vol = coin['vol']
        vol_ma = vol.rolling(20).mean(); vol_ratio = vol / vol_ma

        for i in range(23, len(coin)):
            if not all(ret.iloc[i-j] > 0 for j in range(3)):
                continue
            gain = close.iloc[i] / close.iloc[i-3] - 1
            if gain < 0.05:
                continue
            has_vol = any(vol_ratio.iloc[i-j] > 1.3 for j in range(3))
            if not has_vol:
                continue

            entry_price = close.iloc[i]
            entry_time = coin['ts'].iloc[i]

            # Simulate exit
            peak = entry_price
            exit_price = None; exit_time = None; exit_reason = None
            for j in range(1, min(48, len(coin) - i)):
                fp = close.iloc[i + j]
                fh = coin['high'].iloc[i + j]
                peak = max(peak, fh)
                r = fp / entry_price - 1
                dd = fp / peak - 1
                if r <= -0.15:
                    exit_price = fp; exit_time = coin['ts'].iloc[i+j]; exit_reason = 'hard_stop'; break
                elif r > 0 and dd <= -0.10:
                    exit_price = fp; exit_time = coin['ts'].iloc[i+j]; exit_reason = 'trailing_stop'; break

            if exit_price is None:
                j_end = min(48, len(coin) - i - 1)
                exit_price = close.iloc[i + j_end]
                exit_time = coin['ts'].iloc[i + j_end]
                exit_reason = 'time_exit'

            all_results.append({
                'inst': inst, 'entry_time': entry_time,
                'return': exit_price / entry_price - 1,
                'peak_return': peak / entry_price - 1,
                'reason': exit_reason,
            })

    return pd.DataFrame(all_results)


def main():
    print('=' * 80)
    print('  Full Market — 6-Month Extended Scan')
    print('=' * 80)

    ex = create_exchange()
    ex.load_markets()

    # Phase 1: Extend data
    extend_data(ex, days=180)

    # Phase 2: Scan
    print('\nScanning all pumps...')
    results = scan_all_pumps()
    print(f'{len(results)} pump signals found')

    if results.empty:
        return

    # Per-coin stats
    coin_stats = results.groupby('inst').agg(
        n=('return', 'count'),
        wr=('return', lambda x: (x > 0).mean() * 100),
        avg_ret=('return', 'mean'),
        total_ret=('return', 'sum'),
        best_peak=('peak_return', 'max'),
        med_ret=('return', 'median'),
    ).sort_values('total_ret', ascending=False)

    # Overall
    wins = results[results['return'] > 0]
    losses = results[results['return'] <= 0]
    wr = len(wins) / len(results) * 100
    avg_w = wins['return'].mean() * 100 if len(wins) > 0 else 0
    avg_l = losses['return'].mean() * 100 if len(losses) > 0 else 0

    print(f'\nOverall: {len(results)} signals, WR={wr:.1f}%, AvgWin={avg_w:+.1f}%, AvgLoss={avg_l:+.1f}%')
    print(f'W/L={abs(avg_w/avg_l) if avg_l else 0:.2f}')

    # Exit reasons
    print('\nExit Reasons:')
    for reason, group in results.groupby('reason'):
        print(f'  {reason:<15} {len(group):>5}  avg={group["return"].mean()*100:+.2f}%')

    # All coins with pumps (sorted by total return)
    print(f'\nAll Pump Coins ({len(coin_stats)} coins):')
    print(f'  {"Coin":<18} {"N":>4} {"WR%":>6} {"AvgRet":>8} {"MedRet":>8} {"Total":>8} {"BestPk":>8}')
    print(f'  {"-"*65}')
    for inst, r in coin_stats.iterrows():
        short = inst.replace('-USDT-USDT', '').replace('-SWAP', '')
        print(f'  {short:<18} {r["n"]:>4.0f} {r["wr"]:>5.1f}% {r["avg_ret"]*100:>+7.2f}% {r["med_ret"]*100:>+7.2f}% {r["total_ret"]*100:>+7.1f}% {r["best_peak"]*100:>+7.1f}%')

    # Monthly
    print('\nMonthly:')
    results['month'] = results['entry_time'].dt.to_period('M')
    monthly = results.groupby('month').agg(
        n=('return', 'count'),
        wr=('return', lambda x: (x > 0).mean() * 100),
        avg=('return', 'mean'),
        total=('return', 'sum'),
    )
    for m, r in monthly.iterrows():
        print(f'  {m} {r["n"]:>4.0f} sigs  WR={r["wr"]:>4.0f}%  avg={r["avg"]*100:>+5.2f}%  total={r["total"]*100:>+7.1f}%')

    # Top 20 winners
    print('\nTop 20 Individual Winners:')
    top = results.nlargest(20, 'return')
    for _, r in top.iterrows():
        short = r['inst'].replace('-USDT-USDT', '').replace('-SWAP', '')
        print(f'  {r["entry_time"].strftime("%Y-%m-%d %H")} {short:<12} {r["return"]*100:+.1f}% peak={r["peak_return"]*100:+.1f}% {r["reason"]}')

    print('\n' + '=' * 80)


if __name__ == '__main__':
    main()
