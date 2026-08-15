"""
Phase 0-R v3: Self-Consistency Ensemble Test (5-vote majority @ temp=0.7)
==========================================================================
Question: does majority voting over sampled reads beat the single temp=0 read?

- Replays the SAME 84 hot-pool points from Phase 0-R v2 (phase0r2_samples.csv),
  rebuilding each snapshot from the DB (no lookahead, same window).
- 5 votes per point at temperature=0.7, same prompt (forced_choice_v1.md).
- Baseline = the recorded temp=0 result from v2 (already graded).
- Metrics: majority-vote ACC vs single-shot ACC; vote dispersion;
  flips gained / flips lost.
- 4 parallel workers, checkpoint idempotent.
"""
import sys, os, json, time, sqlite3, argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from llm.llm_client import LLMClient
from llm.llm_features import build_market_summary

DATA_DIR = os.path.join(PROJECT_ROOT, '..', 'data')
DB_SEMI = os.path.join(DATA_DIR, 'semiconductor_data.db')
DB_ALPHA = os.path.join(DATA_DIR, 'alpha_os.db')
V2_CSV = os.path.join(DATA_DIR, 'phase0r2_samples.csv')
CHECKPOINT = os.path.join(DATA_DIR, 'phase0r3_votes.jsonl')
REPORT_PATH = os.path.join(DATA_DIR, 'phase0r3_ensemble_REPORT.md')
PROMPT_FILE = "forced_choice_v1.md"

STOCK_SYMBOLS = {'SNDK', 'MU'}
DERIV_KEYS = ["nominal_open_interest_usd", "oi_to_market_cap_pct",
              "funding_rate_bps", "funding_rate_90d_percentile"]
BTC_SUPPLY = 19_900_000.0
N_VOTES = 5
WORKERS = 4


def bars_for(sym):
    conn = sqlite3.connect(DB_SEMI if sym in STOCK_SYMBOLS else DB_ALPHA)
    df = pd.read_sql(
        f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
        f"WHERE symbol='{sym}' AND ts <= (SELECT MAX(ts) FROM ohlcv_1h WHERE symbol='{sym}') "
        f"ORDER BY ts ASC", conn)
    conn.close()
    return df


def snapshot_for(sym, ts):
    df = bars_for(sym)
    idx = df.index[df['ts'] == ts]
    if len(idx) == 0:
        return None
    i = int(idx[0])
    hist = df.iloc[:i + 1].tail(30).reset_index(drop=True)
    ctx = build_market_summary(
        symbol=sym, df_ohlcv_1h=hist, current_oi=0.0, funding_rate=0.0,
        funding_history=None, market_cap_estimate=None, capital=547.40,
        timestamp_utc=ts)
    if sym in STOCK_SYMBOLS:
        for k in DERIV_KEYS:
            ctx.pop(k, None)
        ctx["instrument_class"] = "US_STOCK_TOKEN (no perpetual derivatives data)"
    else:
        ctx["instrument_class"] = "CRYPTO_PERP"
    return ctx


def one_vote(client, prompt, phash, sym, ctx):
    user = (f"Blind 1-Hour Market Snapshot for {sym}:\n```json\n"
            f"{json.dumps(ctx, indent=2, ensure_ascii=False)}\n```\n"
            f"Deliver your forced-choice verdict:")
    resp = client.call_structured(system_prompt=prompt, user_prompt=user,
                                  prompt_hash=phash, temperature=0.7)
    parsed = resp.get('parsed_json') or {}
    d = str(parsed.get('direction', '')).upper()
    return d if d in ('LONG', 'SHORT') else 'PARSE_FAILED', resp.get('total_cost_usd', 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0, help='only first N points (pilot)')
    args = ap.parse_args()

    df = pd.read_csv(V2_CSV)
    df = df[df['error'].isna() & df['correct_24h'].notna() & (df['direction'] != 'PARSE_FAILED')].copy()
    df['ts'] = pd.to_datetime(df['ts'], format='mixed').dt.strftime('%Y-%m-%d %H:%M:%S')
    if args.limit:
        df = df.head(args.limit)

    done = set()
    if os.path.exists(CHECKPOINT):
        for line in open(CHECKPOINT, encoding='utf-8'):
            try:
                r = json.loads(line)
                done.add((r['symbol'], r['ts'], r['vote_idx']))
            except Exception:
                continue

    client = LLMClient(env_prefix="MIMO")
    prompt, phash = client.load_prompt_template(PROMPT_FILE)
    print("=" * 100)
    print(f"  Phase 0-R v3: Self-Consistency Ensemble ({N_VOTES} votes @ temp=0.7, {WORKERS} workers)")
    print(f"  Points: {len(df)} | votes done: {len(done)} | prompt sha:{phash}")
    print("=" * 100)

    def vote_job(row, vi):
        key = (row['symbol'], row['ts'], vi)
        if key in done:
            return None
        ctx = snapshot_for(row['symbol'], row['ts'])
        if ctx is None:
            return None
        d, cost = one_vote(client, prompt, phash, row['symbol'], ctx)
        return {'symbol': row['symbol'], 'ts': row['ts'], 'vote_idx': vi,
                'vote': d, 'ret_24h_pct': float(row['ret_24h_pct']),
                'base_dir': row['direction'], 'base_correct': bool(row['correct_24h']),
                'cost_usd': cost}

    jobs = []
    for _, row in df.iterrows():
        for vi in range(N_VOTES):
            jobs.append((row, vi))

    t0 = time.time()
    n_done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(vote_job, r, vi): (r['symbol'], r['ts'], vi) for r, vi in jobs}
        for fut in as_completed(futs):
            rec = fut.result()
            if rec is None:
                continue
            with open(CHECKPOINT, 'a', encoding='utf-8') as f:
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')
            n_done += 1
            if n_done % 20 == 0:
                el = time.time() - t0
                print(f"  {n_done} votes done | {el/60:.1f} min | ETA {(len(jobs)-n_done)/max(n_done/el,0.01)/60:.0f} min")

    aggregate()


def aggregate():
    votes = [json.loads(l) for l in open(CHECKPOINT, encoding='utf-8') if l.strip()]
    vdf = pd.DataFrame(votes)
    grouped = vdf.groupby(['symbol', 'ts'])

    rows = []
    for (sym, ts), g in grouped:
        vs = [v for v in g['vote'] if v != 'PARSE_FAILED']
        if not vs:
            continue
        longs = sum(1 for v in vs if v == 'LONG')
        maj = 'LONG' if longs > len(vs) / 2 else 'SHORT'
        ret24 = float(g['ret_24h_pct'].iloc[0])
        maj_correct = (ret24 > 0) if maj == 'LONG' else (ret24 < 0)
        base_correct = bool(g['base_correct'].iloc[0])
        base_dir = g['base_dir'].iloc[0]
        rows.append({
            'symbol': sym, 'n_votes': len(vs), 'long_share': longs / len(vs),
            'maj': maj, 'maj_correct': maj_correct,
            'base_dir': base_dir, 'base_correct': base_correct,
            'agreement_base': (maj == base_dir),
            'ret_24h_pct': ret24,
        })

    r = pd.DataFrame(rows)
    n = len(r)
    acc_maj = r['maj_correct'].mean()
    acc_base = r['base_correct'].mean()
    stability = r['agreement_base'].mean()
    dispersion = r['long_share'].apply(lambda x: max(x, 1 - x)).mean()
    flips = r[r['maj'] != r['base_dir']]
    gained = (flips['maj_correct'] & ~flips['base_correct']).sum()
    lost = (~flips['maj_correct'] & flips['base_correct']).sum()

    boot = []
    rng = np.random.default_rng(7)
    for _ in range(2000):
        s = rng.integers(0, n, n)
        boot.append(r['maj_correct'].iloc[s].mean() - r['base_correct'].iloc[s].mean())
    ci = np.percentile(boot, [2.5, 97.5])

    lines = [
        "# Phase 0-R v3: Self-Consistency Ensemble Report",
        "",
        f"- 5 votes @ temperature=0.7, majority vs single temp=0 (v2 baseline)",
        f"- Paired points: {n}",
        "",
        "| Metric | Value |",
        "| :--- | :--- |",
        f"| ACC single (temp=0) | {acc_base:.1%} |",
        f"| ACC majority-of-5 | {acc_maj:.1%} |",
        f"| Delta (boot95 CI) | {acc_maj-acc_base:+.1%} [{ci[0]:+.1%}, {ci[1]:+.1%}] |",
        f"| Vote stability (agree w/ temp=0) | {stability:.1%} |",
        f"| Mean vote dispersion | {dispersion:.1%} |",
        f"| Flips: gained / lost | {gained} / {lost} |",
        "",
        "## Per-symbol",
        "",
        r.groupby('symbol')[['maj_correct', 'base_correct']].mean().round(3).to_markdown(),
        "",
        "## Readout",
        "",
    ]
    if acc_maj - acc_base >= 0.03:
        lines.append("**VOTING HELPS** (+3pp or more): ensemble layer is justified in the framework.")
    elif acc_maj - acc_base <= -0.03:
        lines.append("**VOTING HURTS**: single-shot temp=0 stands; skip ensemble layer.")
    else:
        lines.append("**VOTING NEUTRAL**: reads are stable; ensemble adds cost without edge.")

    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write("\n".join(lines))
    print(f"\n  single {acc_base:.1%} vs majority {acc_maj:.1%} | delta {acc_maj-acc_base:+.1%} CI[{ci[0]:+.1%},{ci[1]:+.1%}]")
    print(f"  stability {stability:.1%} | flips +{gained}/-{lost}")
    print(f"  Report: {REPORT_PATH}")


if __name__ == '__main__':
    main()
