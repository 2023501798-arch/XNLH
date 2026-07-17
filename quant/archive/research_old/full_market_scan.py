"""
Full Market Pump Scanner
=========================
Scan ALL 394 OKX USDT swap pairs for pump signals.
Strategy: 3 consecutive green bars + gain >5% + volume expanding.
Exit: trailing stop 10%, max hold 48h.

Two phases:
  Phase 1: Fetch last 2 months of 1H data for ALL pairs
  Phase 2: Scan for pumps, backtest the full set
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import ccxt, sqlite3, time, pandas as pd, numpy as np
from datetime import datetime, timedelta, timezone

DB_PATH = '/opt/xnlh/data/full_market.db'


def create_exchange():
    return ccxt.okx({'enableRateLimit': True})


def fetch_all_pairs(ex):
    """Get all USDT swap symbols."""
    ex.load_markets()
    return sorted([s for s in ex.symbols if ':USDT' in s and s.endswith(':USDT')])


def fetch_ohlcv_batch(ex, symbols, timeframe='1h', days=60, limit=100):
    """Fetch OHLCV for all symbols."""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    since_ms = int(since.timestamp() * 1000)

    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS klines (
            inst_id TEXT, bar TEXT, ts TEXT,
            open REAL, high REAL, low REAL, close REAL, vol REAL,
            PRIMARY KEY (inst_id, bar, ts)
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_kl_inst ON klines(inst_id, bar)")

    total = len(symbols)
    for i, symbol in enumerate(symbols):
        inst_id = symbol.replace('/', '-').replace(':', '-')

        existing = conn.execute(
            "SELECT COUNT(*) FROM klines WHERE inst_id=? AND bar='1H'", (inst_id,)
        ).fetchone()[0]

        if existing > days * 20:
            continue

        try:
            all_candles = []
            current_since = since_ms
            while True:
                candles = ex.fetch_ohlcv(symbol, timeframe, since=current_since, limit=limit)
                if not candles:
                    break
                all_candles.extend(candles)
                if len(candles) < limit:
                    break
                current_since = candles[-1][0] + 1
                time.sleep(0.12)

            if all_candles:
                rows = []
                for c in all_candles:
                    ts = datetime.utcfromtimestamp(c[0] / 1000).strftime('%Y-%m-%d %H:%M:%S')
                    rows.append((inst_id, '1H', ts, c[1], c[2], c[3], c[4], c[5]))
                conn.executemany(
                    "INSERT OR IGNORE INTO klines VALUES (?,?,?,?,?,?,?,?)", rows
                )
                conn.commit()
                if (i + 1) % 20 == 0 or i == total - 1:
                    print(f'  [{i+1}/{total}] {inst_id}: {len(rows)} bars')
            time.sleep(0.1)
        except Exception as e:
            if (i + 1) % 20 == 0:
                print(f'  [{i+1}/{total}] {inst_id}: {e}')
            time.sleep(0.3)

    conn.close()
    print(f'\n  Fetch complete. {total} pairs processed.')


def scan_pumps():
    """Scan all coins for pump signals."""
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql("SELECT inst_id, ts, open, high, low, close, vol FROM klines WHERE bar='1H' ORDER BY inst_id, ts", conn)
    conn.close()

    if df.empty:
        print('No data')
        return

    df['ts'] = pd.to_datetime(df['ts'])
    results = []

    for inst in df['inst_id'].unique():
        coin = df[df['inst_id'] == inst].reset_index(drop=True)
        if len(coin) < 100:
            continue

        close = coin['close']; ret = close.pct_change(); vol = coin['vol']
        vol_ma = vol.rolling(20).mean(); vol_ratio = vol / vol_ma

        # Detect pumps
        for i in range(23, len(coin)):
            if not all(ret.iloc[i-j] > 0 for j in range(3)):
                continue
            gain = close.iloc[i] / close.iloc[i-3] - 1
            if gain < 0.05:
                continue
            has_vol = any(vol_ratio.iloc[i-j] > 1.3 for j in range(3))
            if not has_vol:
                continue

            # This is a pump signal
            entry_price = close.iloc[i]
            entry_time = coin['ts'].iloc[i]

            # Simulate: what happened after?
            peak = entry_price
            exit_price = None
            exit_time = None
            exit_reason = None
            for j in range(1, min(48, len(coin) - i)):
                future_price = close.iloc[i + j]
                future_high = coin['high'].iloc[i + j]
                peak = max(peak, future_high)
                ret_pct = future_price / entry_price - 1
                dd = future_price / peak - 1

                if ret_pct <= -0.15:
                    exit_price = future_price; exit_time = coin['ts'].iloc[i+j]
                    exit_reason = 'hard_stop'; break
                elif ret_pct > 0 and dd <= -0.10:
                    exit_price = future_price; exit_time = coin['ts'].iloc[i+j]
                    exit_reason = 'trailing_stop'; break

            if exit_price is None:
                # Time exit at 48h or end of data
                j_end = min(48, len(coin) - i - 1)
                exit_price = close.iloc[i + j_end]
                exit_time = coin['ts'].iloc[i + j_end]
                exit_reason = 'time_exit'

            results.append({
                'inst': inst, 'entry_time': entry_time, 'exit_time': exit_time,
                'entry_price': entry_price, 'exit_price': exit_price,
                'return': exit_price / entry_price - 1,
                'peak_return': peak / entry_price - 1,
                'reason': exit_reason,
                'hours': (exit_time - entry_time).total_seconds() / 3600 if exit_time else 0,
            })

    return pd.DataFrame(results)


def main():
    print('=' * 80)
    print('  Full Market Pump Scanner — OKX All USDT Swaps')
    print('=' * 80)

    ex = create_exchange()
    pairs = fetch_all_pairs(ex)
    print(f'\n  {len(pairs)} USDT swap pairs on OKX')

    # Phase 1: Fetch data
    print('\n  Phase 1: Fetching 60-day 1H data...')
    fetch_ohlcv_batch(ex, pairs, days=60)

    # Phase 2: Scan
    print('\n  Phase 2: Scanning for pumps...')
    results = scan_pumps()

    if results is None or results.empty:
        print('No pump signals found')
        return

    print(f'\n  {len(results)} pump signals found')

    # Aggregate
    wins = results[results['return'] > 0]
    losses = results[results['return'] <= 0]
    wr = len(wins) / len(results) * 100
    avg_win = wins['return'].mean() * 100 if len(wins) > 0 else 0
    avg_loss = losses['return'].mean() * 100 if len(losses) > 0 else 0
    total_ret = results['return'].sum() * 100
    avg_ret = results['return'].mean() * 100

    print(f'\n  Overall:')
    print(f'    Signals: {len(results)}')
    print(f'    WR: {wr:.1f}%')
    print(f'    AvgWin: {avg_win:+.1f}%  AvgLoss: {avg_loss:+.1f}%')
    print(f'    W/L ratio: {abs(avg_win/avg_loss) if avg_loss else 0:.2f}')
    print(f'    Avg return per signal: {avg_ret:+.2f}%')
    print(f'    Total return (all signals): {total_ret:+.1f}%')

    # Top coins by signal count
    print('\n  Top 20 Coins by Pump Count:')
    coin_stats = results.groupby('inst').agg(
        n=('return', 'count'),
        wr=('return', lambda x: (x > 0).mean() * 100),
        avg_ret=('return', 'mean'),
        total_ret=('return', 'sum'),
        best_peak=('peak_return', 'max'),
    ).sort_values('total_ret', ascending=False)

    print(f'  {"Coin":<20} {"N":>4} {"WR%":>6} {"AvgRet":>8} {"Total":>8} {"BestPeak":>9}')
    print(f'  {"-"*57}')
    for inst, r in coin_stats.head(20).iterrows():
        short = inst.replace('-USDT-USDT', '').replace('-SWAP', '')
        print(f'  {short:<20} {r["n"]:>4.0f} {r["wr"]:>5.1f}% {r["avg_ret"]*100:>+7.2f}% {r["total_ret"]*100:>+7.1f}% {r["best_peak"]*100:>+8.1f}%')

    # Worst coins
    print('\n  Bottom 10 (avoid these):')
    for inst, r in coin_stats.tail(10).iterrows():
        short = inst.replace('-USDT-USDT', '').replace('-SWAP', '')
        print(f'  {short:<20} {r["n"]:>4.0f} {r["wr"]:>5.1f}% {r["avg_ret"]*100:>+7.2f}% {r["total_ret"]*100:>+7.1f}%')

    # Exit reasons
    print('\n  Exit Reasons:')
    for reason, group in results.groupby('reason'):
        print(f'    {reason:<15} {len(group):>4}  avg={group["return"].mean()*100:+.2f}%')

    # Recent pumps (last 7 days)
    recent = results[results['entry_time'] > results['entry_time'].max() - timedelta(days=7)]
    if len(recent) > 0:
        print(f'\n  Recent Pumps (last 7 days): {len(recent)} signals')
        for _, r in recent.sort_values('return', ascending=False).head(10).iterrows():
            short = r['inst'].replace('-USDT-USDT', '').replace('-SWAP', '')
            print(f'    {r["entry_time"].strftime("%m-%d %H")} {short:<12} {r["return"]*100:+.1f}% peak={r["peak_return"]*100:+.1f}% {r["reason"]}')

    # Monthly
    print('\n  Monthly:')
    results['month'] = results['entry_time'].dt.to_period('M')
    monthly = results.groupby('month').agg(
        n=('return', 'count'),
        wr=('return', lambda x: (x > 0).mean() * 100),
        avg=('return', 'mean'),
        total=('return', 'sum'),
    )
    for m, r in monthly.iterrows():
        bar = '+' * max(0, int(r['total'] * 100 / 5)) if r['total'] > 0 else '-' * max(0, int(-r['total'] * 100 / 5))
        print(f'    {m} {r["n"]:>3.0f} signals  WR={r["wr"]:>4.0f}%  avg={r["avg"]*100:>+5.2f}%  total={r["total"]*100:>+6.1f}%  {bar}')

    print('\n' + '=' * 80)


if __name__ == '__main__':
    main()
