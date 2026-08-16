"""
Phase 1 Market Hours Filter Exam: Clean Data vs 24/7 Noise
============================================================
Same seed (20260816), same pool (SNDK/MU/BTC), same v1 prompt.

Key change: for SNDK/MU, only load 1H bars during US market hours (13:00-20:00 UTC).
This removes ~70% noise bars from pre/post-market sessions.
BTC unchanged (24/7 market).

30 bars of market-hours data ≈ 4-5 trading days of real price action.
vs baseline: 30 bars of 24/7 data ≈ 30 hours (only ~7 bars real signal).

Compare against phase0r2_results.jsonl (baseline with 24/7 data).
"""
import sys, os, json, time, random, sqlite3
from datetime import datetime, timezone
import pandas as pd
import numpy as np
from scipy import stats

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from llm.llm_client import LLMClient
from llm.llm_features import build_market_summary

DATA_DIR = os.path.join(PROJECT_ROOT, '..', 'data')
DB_SEMI = os.path.join(DATA_DIR, 'semiconductor_data.db')
DB_ALPHA = os.path.join(DATA_DIR, 'alpha_os.db')
CHECKPOINT = os.path.join(DATA_DIR, 'phase1_markethours_results.jsonl')
BASELINE = os.path.join(DATA_DIR, 'phase0r2_results.jsonl')
REPORT_PATH = os.path.join(DATA_DIR, 'phase1_markethours_REPORT.md')

PROMPT_FILE = "forced_choice_v1.md"
SEED = 20260816
N_PER_BUCKET = 28
WINDOW_START = '2026-07-04'
WINDOW_END = '2026-08-13'

POOL = ['SNDK', 'MU', 'BTC']
STOCK_SYMBOLS = {'SNDK', 'MU'}
DERIV_KEYS = ["nominal_open_interest_usd", "oi_to_market_cap_pct",
              "funding_rate_bps", "funding_rate_90d_percentile"]
BTC_SUPPLY = 19_900_000.0
VALID_REGIMES = {"TRENDING_BULL", "TRENDING_BEAR", "RANGE_CHOP", "VOLATILITY_EXPANSION"}

# US market hours (summer DST): 13:30-20:00 UTC → use 13-20 inclusive
MARKET_HOUR_START = 13
MARKET_HOUR_END = 20


def load_bars(sym):
    conn = sqlite3.connect(DB_SEMI if sym in STOCK_SYMBOLS else DB_ALPHA)
    if sym in STOCK_SYMBOLS:
        df = pd.read_sql(
            f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
            f"WHERE symbol='{sym}' AND ts >= '{WINDOW_START}' AND ts <= '{WINDOW_END}' "
            f"AND CAST(strftime('%H', ts) AS INTEGER) >= {MARKET_HOUR_START} "
            f"AND CAST(strftime('%H', ts) AS INTEGER) <= {MARKET_HOUR_END} "
            f"ORDER BY ts ASC",
            conn)
        print(f"  {sym}: {len(df)} market-hours bars (filtered)")
    else:
        df = pd.read_sql(
            f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
            f"WHERE symbol='{sym}' AND ts >= '{WINDOW_START}' AND ts <= '{WINDOW_END}' ORDER BY ts ASC",
            conn)
        print(f"  {sym}: {len(df)} bars (all hours)")
    conn.close()
    return df


def collect_stratified_points(target_per_bucket, seed):
    bucket_up, bucket_down, bucket_chop = [], [], []
    for sym in POOL:
        df = load_bars(sym)
        for i in range(30, len(df) - 24, 2):
            entry_p = float(df['close'].iloc[i])
            ret_24h = (float(df['close'].iloc[i + 24]) / entry_p - 1.0) * 100
            ret_6h = (float(df['close'].iloc[i + 6]) / entry_p - 1.0) * 100
            cand = {"symbol": sym, "bar_idx": i, "ts": str(df['ts'].iloc[i]),
                    "entry_price": entry_p, "ret_6h_pct": ret_6h, "ret_24h_pct": ret_24h}
            if ret_24h >= 2.5:
                bucket_up.append(cand)
            elif ret_24h <= -2.5:
                bucket_down.append(cand)
            elif abs(ret_24h) <= 1.2:
                bucket_chop.append(cand)
    random.seed(seed)
    random.shuffle(bucket_up); random.shuffle(bucket_down); random.shuffle(bucket_chop)
    for item in bucket_up[:target_per_bucket]: item["stratum"] = "TREND_UP"
    for item in bucket_down[:target_per_bucket]: item["stratum"] = "TREND_DOWN"
    for item in bucket_chop[:target_per_bucket]: item["stratum"] = "RANGE_CHOP"
    combined = bucket_up[:target_per_bucket] + bucket_down[:target_per_bucket] + bucket_chop[:target_per_bucket]
    random.shuffle(combined)
    return combined


def fetch_deriv_data(sym, t_now):
    if sym in STOCK_SYMBOLS:
        return 0.0, 0.0001, None, 0.0
    conn = sqlite3.connect(DB_ALPHA)
    oi_row = conn.execute(
        f"SELECT oi_value FROM open_interest WHERE symbol='BTC' AND ts <= '{t_now}' ORDER BY ts DESC LIMIT 1").fetchone()
    current_oi = float(oi_row[0]) if oi_row and oi_row[0] is not None else 0.0
    fr_row = conn.execute(
        f"SELECT rate FROM funding_rate WHERE symbol='BTC' AND ts <= '{t_now}' ORDER BY ts DESC LIMIT 1").fetchone()
    funding_rate = float(fr_row[0]) if fr_row and fr_row[0] is not None else 0.0001
    fr_hist = conn.execute(
        f"SELECT rate FROM funding_rate WHERE symbol='BTC' AND ts <= '{t_now}' ORDER BY ts DESC LIMIT 90").fetchall()
    funding_history = [float(r[0]) for r in fr_hist if r[0] is not None]
    conn.close()
    return current_oi, funding_rate, funding_history, 0.0


def parse_direction(resp):
    parsed = resp.get('parsed_json') or {}
    direction = str(parsed.get('direction', '')).upper()
    if direction not in ('LONG', 'SHORT'):
        direction = 'PARSE_FAILED'
    try:
        conf = float(parsed.get('confidence'))
        if conf > 1.5: conf /= 100.0
    except (TypeError, ValueError):
        conf = None
    regime = str(parsed.get('market_regime', '')).upper()
    if regime not in VALID_REGIMES:
        regime = regime or 'MISSING'
    return direction, conf, regime


def main():
    points = collect_stratified_points(N_PER_BUCKET, SEED)
    print("=" * 100)
    print("  Phase 1 Market Hours Filter Exam: Clean Data vs 24/7 Baseline")
    print("=" * 100)
    print(f"  Points: {len(points)} | seed={SEED}")
    print(f"  Stock filter: UTC {MARKET_HOUR_START}:00-{MARKET_HOUR_END}:00 (US market hours)")
    print(f"  BTC: all hours (24/7 market)")

    client = LLMClient(env_prefix="MIMO")
    prompt_text, prompt_hash = client.load_prompt_template(PROMPT_FILE)
    print(f"  Model={client.model} | Prompt={PROMPT_FILE} sha:{prompt_hash}")

    done = set()
    if os.path.exists(CHECKPOINT):
        for line in open(CHECKPOINT, encoding='utf-8'):
            try:
                r = json.loads(line)
                done.add((r['symbol'], r['ts']))
            except Exception:
                continue

    bars_cache = {}
    def bars(sym):
        if sym not in bars_cache:
            bars_cache[sym] = load_bars(sym)
        return bars_cache[sym]

    for idx, pt in enumerate(points, 1):
        key = (pt['symbol'], pt['ts'])
        if key in done:
            continue

        df = bars(pt['symbol'])
        bar_idx = pt['bar_idx']
        t_now = pt['ts']
        df_1h = df.iloc[:bar_idx + 1].tail(30).reset_index(drop=True)

        oi, fr, fr_hist, mcap = fetch_deriv_data(pt['symbol'], t_now)
        if pt['symbol'] == 'BTC':
            mcap = float(df_1h['close'].iloc[-1]) * BTC_SUPPLY

        ctx = build_market_summary(
            symbol=pt['symbol'], df_ohlcv_1h=df_1h,
            current_oi=oi, funding_rate=fr, funding_history=fr_hist,
            market_cap_estimate=mcap, capital=547.40, timestamp_utc=t_now)

        if pt['symbol'] in STOCK_SYMBOLS:
            for k in DERIV_KEYS:
                ctx.pop(k, None)
            ctx["instrument_class"] = "US_STOCK_TOKEN (market-hours filtered)"
        else:
            ctx["instrument_class"] = "CRYPTO_PERP"

        user_prompt = (f"Blind 1-Hour Market Snapshot for {pt['symbol']}:\n```json\n"
                       f"{json.dumps(ctx, indent=2, ensure_ascii=False)}\n```\n"
                       f"Deliver your forced-choice verdict:")

        t0 = time.time()
        resp = client.call_structured(
            system_prompt=prompt_text, user_prompt=user_prompt,
            prompt_hash=prompt_hash, max_tokens=4096)
        lat = round(time.time() - t0, 2)

        direction, conf, regime = parse_direction(resp)
        ret24 = pt['ret_24h_pct']
        correct24 = None
        if direction in ('LONG', 'SHORT') and ret24 != 0.0:
            correct24 = (ret24 > 0) if direction == 'LONG' else (ret24 < 0)

        rec = {"symbol": pt['symbol'], "ts": pt['ts'], "stratum": pt['stratum'],
               "direction": direction, "confidence": conf, "market_regime": regime,
               "ret_24h_pct": ret24, "correct_24h": correct24, "latency_s": lat,
               "model": client.model, "data_type": "market_hours",
               "prompt_tokens": resp.get('prompt_tokens', 0),
               "completion_tokens": resp.get('completion_tokens', 0)}
        with open(CHECKPOINT, 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')

        mark = 'Y' if correct24 else ('N' if correct24 is False else '?')
        print(f"  [{idx:2d}/{len(points)}] {pt['symbol']:5s} {pt['ts'][:16]} => {direction:5s} "
              f"conf={conf if conf is not None else '?'} 24H:{mark} ({ret24:+.2f}%) {lat}s")

    print("\nExam complete. Running comparison...")
    compare()


def compare():
    mh_recs = [json.loads(l) for l in open(CHECKPOINT, encoding='utf-8') if l.strip()]
    base_recs = [json.loads(l) for l in open(BASELINE, encoding='utf-8') if l.strip()]

    # Unpaired comparison (different sample points due to market-hours filtering)
    mh_valid = [r for r in mh_recs if r.get('correct_24h') is not None]
    base_valid = [r for r in base_recs if r.get('correct_24h') is not None]

    mh_c = sum(1 for r in mh_valid if r['correct_24h'])
    base_c = sum(1 for r in base_valid if r['correct_24h'])
    acc_mh = mh_c / len(mh_valid) if mh_valid else 0
    acc_base = base_c / len(base_valid) if base_valid else 0
    delta = acc_mh - acc_base

    # Per-symbol
    syms_mh = {}
    syms_base = {}
    for r in mh_valid:
        syms_mh.setdefault(r['symbol'], []).append(r['correct_24h'])
    for r in base_valid:
        syms_base.setdefault(r['symbol'], []).append(r['correct_24h'])

    # Per-stratum
    strata_mh = {}
    strata_base = {}
    for r in mh_valid:
        strata_mh.setdefault(r.get('stratum', '?'), []).append(r['correct_24h'])
    for r in base_valid:
        strata_base.setdefault(r.get('stratum', '?'), []).append(r['correct_24h'])

    # Binomial test
    mh_p = stats.binomtest(mh_c, len(mh_valid), 0.5).pvalue if mh_valid else 1.0

    md = [
        "# Phase 1 Market Hours Filter Exam",
        "",
        f"- **Date**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **Model**: MiMo-V2.5-Pro (temperature=0)",
        f"- **Prompt**: {PROMPT_FILE} (same as baseline)",
        f"- **Change**: SNDK/MU bars filtered to UTC 13:00-20:00 (US market hours only)",
        f"- **BTC**: unchanged (24/7 market)",
        f"- **Note**: Unpaired comparison (different sample points due to filtering)",
        "",
        "## Overall",
        "",
        "| Metric | Baseline (24/7) | Market Hours |",
        "| :--- | :--- | :--- |",
        f"| Valid | {len(base_valid)} | {len(mh_valid)} |",
        f"| ACC | {acc_base:.1%} ({base_c}/{len(base_valid)}) | {acc_mh:.1%} ({mh_c}/{len(mh_valid)}) |",
        f"| Delta | — | **{delta:+.1%}** |",
        f"| Binomial p (vs 50%) | — | {mh_p:.4f} |",
        "",
        "## Per-Symbol",
        "",
        "| Symbol | n_base | Base ACC | n_mh | MH ACC | Delta |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    print(f"\n  Overall: baseline={acc_base:.1%} | market_hours={acc_mh:.1%} | delta={delta:+.1%}")
    print(f"  Per-symbol:")
    for sym in sorted(set(list(syms_mh.keys()) + list(syms_base.keys()))):
        b = syms_base.get(sym, [])
        m = syms_mh.get(sym, [])
        ab = sum(b)/len(b) if b else 0
        am = sum(m)/len(m) if m else 0
        d = am - ab
        print(f"    {sym:5s}  base={ab:.1%} ({len(b)})  mh={am:.1%} ({len(m)})  delta={d:+.1%}")
        md.append(f"| {sym} | {len(b)} | {ab:.1%} | {len(m)} | {am:.1%} | {d:+.1%} |")

    md += [
        "",
        "## Per-Stratum",
        "",
        "| Stratum | n_base | Base ACC | n_mh | MH ACC | Delta |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for s in sorted(set(list(strata_mh.keys()) + list(strata_base.keys()))):
        b = strata_base.get(s, [])
        m = strata_mh.get(s, [])
        ab = sum(b)/len(b) if b else 0
        am = sum(m)/len(m) if m else 0
        d = am - ab
        md.append(f"| {s} | {len(b)} | {ab:.1%} | {len(m)} | {am:.1%} | {d:+.1%} |")

    if delta > 0.03:
        verdict = "MARKET HOURS WINS: filtering to market hours improves accuracy"
    elif delta < -0.03:
        verdict = "MARKET HOURS HURTS: filtering degrades accuracy"
    else:
        verdict = "NEUTRAL: no significant difference"

    md += ["", "## Verdict", "", f"**{verdict}**", ""]

    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write("\n".join(md))
    print(f"\n  VERDICT: {verdict}")
    print(f"  Report: {REPORT_PATH}")


if __name__ == '__main__':
    main()
