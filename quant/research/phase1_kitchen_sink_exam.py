"""
Phase 1 Kitchen Sink Exam: v2 Prompt + MTF + Code Regime
=========================================================
Tests ALL improvements simultaneously on SNDK/MU/BTC (84 points) + ETH (28 points).

SNDK/MU/BTC: kitchen sink vs existing v2 baseline (phase0r2_results.jsonl)
ETH: baseline (v1+1H) AND kitchen sink (v2+MTF+regime), within-script A/B

Components tested:
  - forced_choice_v2.md (80-line prompt with knowledge base)
  - build_mtf_summary (1H + 4H + 1D compressed features)
  - compute_regime (code-level regime classification, fed as input feature)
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
from llm.llm_features import build_market_summary, build_mtf_summary, compute_regime

DATA_DIR = os.path.join(PROJECT_ROOT, '..', 'data')
DB_SEMI = os.path.join(DATA_DIR, 'semiconductor_data.db')
DB_ALPHA = os.path.join(DATA_DIR, 'alpha_os.db')

CHECKPOINT_KS = os.path.join(DATA_DIR, 'phase1_kitchen_sink_results.jsonl')
CHECKPOINT_ETH_BASE = os.path.join(DATA_DIR, 'phase1_eth_baseline_results.jsonl')
CHECKPOINT_ETH_KS = os.path.join(DATA_DIR, 'phase1_eth_kitchen_sink_results.jsonl')
BASELINE = os.path.join(DATA_DIR, 'phase0r2_results.jsonl')
REPORT_PATH = os.path.join(DATA_DIR, 'phase1_kitchen_sink_REPORT.md')

PROMPT_V1 = "forced_choice_v1.md"
PROMPT_V2 = "forced_choice_v2.md"
SEED = 20260816
N_PER_BUCKET = 28
N_ETH_PER_BUCKET = 10
WINDOW_START = '2026-07-04'
WINDOW_END = '2026-08-13'
EXTENDED_BARS = 240

POOL_STOCK = ['SNDK', 'MU', 'BTC']
ETH_SYMBOLS = {'ETH'}
STOCK_SYMBOLS = {'SNDK', 'MU'}
DERIV_KEYS = ["nominal_open_interest_usd", "oi_to_market_cap_pct",
              "funding_rate_bps", "funding_rate_90d_percentile"]
BTC_SUPPLY = 19_900_000.0
VALID_REGIMES = {"TRENDING_BULL", "TRENDING_BEAR", "RANGE_CHOP", "VOLATILITY_EXPANSION"}


def load_bars(sym):
    conn = sqlite3.connect(DB_SEMI if sym in STOCK_SYMBOLS else DB_ALPHA)
    df = pd.read_sql(
        f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
        f"WHERE symbol='{sym}' AND ts >= '{WINDOW_START}' AND ts <= '{WINDOW_END}' ORDER BY ts ASC",
        conn)
    conn.close()
    return df


def collect_points(symbols, target_per_bucket, seed):
    bucket_up, bucket_down, bucket_chop = [], [], []
    for sym in symbols:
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
        f"SELECT oi_value FROM open_interest WHERE symbol='{sym}' AND ts <= '{t_now}' ORDER BY ts DESC LIMIT 1").fetchone()
    current_oi = float(oi_row[0]) if oi_row and oi_row[0] is not None else 0.0
    fr_row = conn.execute(
        f"SELECT rate FROM funding_rate WHERE symbol='{sym}' AND ts <= '{t_now}' ORDER BY ts DESC LIMIT 1").fetchone()
    funding_rate = float(fr_row[0]) if fr_row and fr_row[0] is not None else 0.0001
    fr_hist = conn.execute(
        f"SELECT rate FROM funding_rate WHERE symbol='{sym}' AND ts <= '{t_now}' ORDER BY ts DESC LIMIT 90").fetchall()
    funding_history = [float(r[0]) for r in fr_hist if r[0] is not None]
    conn.close()
    mcap = 0.0
    if sym == 'BTC':
        df_tmp = load_bars('BTC')
        mcap = float(df_tmp['close'].iloc[-1]) * BTC_SUPPLY
    return current_oi, funding_rate, funding_history, mcap


def resample_mtf(df_1h):
    df = df_1h.copy()
    if 'ts' in df.columns:
        df['ts'] = pd.to_datetime(df['ts'])
        df = df.set_index('ts')
    agg = {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'}
    return df.resample('4h').agg(agg).dropna(), df.resample('1D').agg(agg).dropna()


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


def build_ks_context(pt, df, bars_cache):
    """Build kitchen sink context: v2 prompt + MTF + code regime."""
    bar_idx = pt['bar_idx']
    sym = pt['symbol']
    t_now = pt['ts']

    df_1h = df.iloc[:bar_idx + 1].tail(30).reset_index(drop=True)
    df_ext = df.iloc[:bar_idx + 1].tail(EXTENDED_BARS).reset_index(drop=True)

    oi, fr, fr_hist, mcap = fetch_deriv_data(sym, t_now)

    ctx = build_mtf_summary(
        symbol=sym, df_ohlcv_1h=df_1h, df_ohlcv_extended=df_ext,
        current_oi=oi, funding_rate=fr, funding_history=fr_hist,
        market_cap_estimate=mcap, capital=547.40, timestamp_utc=t_now)

    # Resample for code regime
    df_ext_idx = df_ext.copy()
    df_ext_idx['ts'] = pd.to_datetime(df_ext_idx['ts'])
    df_ext_idx = df_ext_idx.set_index('ts')
    agg = {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last', 'volume': 'sum'}
    df_4h = df_ext_idx.resample('4h').agg(agg).dropna()
    df_1d = df_ext_idx.resample('1D').agg(agg).dropna()

    regime = compute_regime(df_1h, df_4h, df_1d)
    ctx["code_regime"] = regime

    if sym in STOCK_SYMBOLS:
        for k in DERIV_KEYS:
            ctx.pop(k, None)
        ctx["instrument_class"] = "US_STOCK_TOKEN"
    else:
        ctx["instrument_class"] = "CRYPTO_PERP"

    return ctx


def build_baseline_context(pt, df, bars_cache):
    """Build baseline context: v1 prompt + 1H only."""
    bar_idx = pt['bar_idx']
    sym = pt['symbol']
    t_now = pt['ts']

    df_1h = df.iloc[:bar_idx + 1].tail(30).reset_index(drop=True)
    oi, fr, fr_hist, mcap = fetch_deriv_data(sym, t_now)

    ctx = build_market_summary(
        symbol=sym, df_ohlcv_1h=df_1h,
        current_oi=oi, funding_rate=fr, funding_history=fr_hist,
        market_cap_estimate=mcap, capital=547.40, timestamp_utc=t_now)

    if sym in STOCK_SYMBOLS:
        for k in DERIV_KEYS:
            ctx.pop(k, None)
        ctx["instrument_class"] = "US_STOCK_TOKEN"
    else:
        ctx["instrument_class"] = "CRYPTO_PERP"

    return ctx


def run_exam(points, prompt_file, context_builder, checkpoint, client, prompt_text, prompt_hash, label):
    done = set()
    if os.path.exists(checkpoint):
        for line in open(checkpoint, encoding='utf-8'):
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
        ctx = context_builder(pt, df, bars_cache)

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

        code_regime = ctx.get("code_regime", {}).get("classification", "N/A")

        rec = {"symbol": pt['symbol'], "ts": pt['ts'], "stratum": pt['stratum'],
               "direction": direction, "confidence": conf, "market_regime": regime,
               "code_regime": code_regime,
               "ret_24h_pct": ret24, "correct_24h": correct24, "latency_s": lat,
               "model": client.model, "exam_type": label,
               "prompt_tokens": resp.get('prompt_tokens', 0),
               "completion_tokens": resp.get('completion_tokens', 0)}
        with open(checkpoint, 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')

        mark = 'Y' if correct24 else ('N' if correct24 is False else '?')
        print(f"  [{label}][{idx:2d}/{len(points)}] {pt['symbol']:5s} {pt['ts'][:16]} => {direction:5s} "
              f"conf={conf} 24H:{mark} ({ret24:+.2f}%) cr={code_regime[:8]} {lat}s")

    print(f"  [{label}] Complete.")


def compare_paired(recs_a, recs_b, label_a, label_b, md_lines):
    """Compare two sets of results."""
    a_map = {(r['symbol'], r['ts']): r for r in recs_a}
    b_map = {(r['symbol'], r['ts']): r for r in recs_b}

    paired = []
    for key in a_map:
        if key in b_map:
            a, b = a_map[key], b_map[key]
            if a.get('correct_24h') is not None and b.get('correct_24h') is not None:
                paired.append((a, b))

    n = len(paired)
    a_c = sum(1 for a, b in paired if a['correct_24h'])
    b_c = sum(1 for a, b in paired if b['correct_24h'])
    acc_a = a_c / n if n else 0
    acc_b = b_c / n if n else 0
    delta = acc_b - acc_a

    a_only = sum(1 for a, b in paired if a['correct_24h'] and not b['correct_24h'])
    b_only = sum(1 for a, b in paired if not a['correct_24h'] and b['correct_24h'])
    if a_only + b_only > 0:
        if a_only + b_only >= 25:
            stat = (abs(a_only - b_only) - 1) ** 2 / (a_only + b_only)
            p = 1 - stats.chi2.cdf(stat, 1)
        else:
            p = stats.binomtest(min(a_only, b_only), a_only + b_only, 0.5).pvalue
    else:
        p = 1.0

    if delta > 0.03 and p < 0.10:
        verdict = f"{label_b} WINS"
    elif delta < -0.03 and p < 0.10:
        verdict = f"{label_b} HURTS"
    else:
        verdict = "NEUTRAL"

    md_lines.extend([
        f"### {label_a} vs {label_b}",
        "",
        f"| Metric | {label_a} | {label_b} |",
        "| :--- | :--- | :--- |",
        f"| Paired | {n} | {n} |",
        f"| ACC 24H | {acc_a:.1%} ({a_c}/{n}) | {acc_b:.1%} ({b_c}/{n}) |",
        f"| Delta | — | **{delta:+.1%}** |",
        f"| McNemar p | — | {p:.4f} (A-only={a_only}, B-only={b_only}) |",
        f"| Verdict | — | **{verdict}** |",
        "",
    ])

    # Code regime breakdown for kitchen sink
    regime_acc = {}
    for a, b in paired:
        cr = b.get('code_regime', 'N/A')
        if cr not in regime_acc:
            regime_acc[cr] = {'correct': 0, 'total': 0}
        regime_acc[cr]['total'] += 1
        if b['correct_24h']:
            regime_acc[cr]['correct'] += 1

    if regime_acc:
        md_lines.extend([
            f"#### Code Regime Breakdown ({label_b})",
            "",
            "| Code Regime | n | ACC |",
            "| :--- | :--- | :--- |",
        ])
        for r in sorted(regime_acc):
            d = regime_acc[r]
            acc = d['correct'] / d['total'] if d['total'] else 0
            md_lines.append(f"| {r} | {d['total']} | {acc:.1%} |")
        md_lines.append("")

    print(f"  {label_a}: {acc_a:.1%} | {label_b}: {acc_b:.1%} | delta={delta:+.1%} | p={p:.4f} | {verdict}")
    return acc_a, acc_b, delta, p


def main():
    client = LLMClient(env_prefix="MIMO")
    v1_text, v1_hash = client.load_prompt_template(PROMPT_V1)
    v2_text, v2_hash = client.load_prompt_template(PROMPT_V2)

    print("=" * 100)
    print("  Phase 1 Kitchen Sink Exam: v2 Prompt + MTF + Code Regime")
    print("=" * 100)

    # Part 1: SNDK/MU/BTC kitchen sink (84 points)
    print("\n--- Part 1: SNDK/MU/BTC Kitchen Sink ---")
    stock_points = collect_points(POOL_STOCK, N_PER_BUCKET, SEED)
    print(f"  Points: {len(stock_points)} | prompt=v2 | features=MTF+regime")
    run_exam(stock_points, PROMPT_V2, build_ks_context, CHECKPOINT_KS,
             client, v2_text, v2_hash, "KS-STOCK")

    # Part 2: ETH baseline (v1+1H)
    print("\n--- Part 2: ETH Baseline (v1+1H) ---")
    eth_points = collect_points(['ETH'], N_ETH_PER_BUCKET, SEED + 1)
    print(f"  Points: {len(eth_points)} | prompt=v1 | features=1H only")
    run_exam(eth_points, PROMPT_V1, build_baseline_context, CHECKPOINT_ETH_BASE,
             client, v1_text, v1_hash, "ETH-BASE")

    # Part 3: ETH kitchen sink (v2+MTF+regime)
    print("\n--- Part 3: ETH Kitchen Sink (v2+MTF+regime) ---")
    print(f"  Points: {len(eth_points)} | prompt=v2 | features=MTF+regime")
    run_exam(eth_points, PROMPT_V2, build_ks_context, CHECKPOINT_ETH_KS,
             client, v2_text, v2_hash, "ETH-KS")

    # Comparison
    print("\n" + "=" * 100)
    print("  Generating Reports...")
    print("=" * 100)

    md = [
        "# Phase 1 Kitchen Sink Exam Report",
        "",
        f"- **Date**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **Model**: MiMo-V2.5-Pro (temperature=0)",
        f"- **Kitchen Sink**: v2 prompt + MTF (4H+1D) + code regime",
        "",
        "## Part 1: SNDK/MU/BTC — Kitchen Sink vs Baseline",
        "",
    ]

    ks_recs = [json.loads(l) for l in open(CHECKPOINT_KS, encoding='utf-8') if l.strip()]
    base_recs = [json.loads(l) for l in open(BASELINE, encoding='utf-8') if l.strip()]
    compare_paired(base_recs, ks_recs, "Baseline (v1+1H)", "Kitchen Sink (v2+MTF+regime)", md)

    md.extend([
        "## Part 2: ETH — Baseline vs Kitchen Sink",
        "",
    ])

    eth_base_recs = [json.loads(l) for l in open(CHECKPOINT_ETH_BASE, encoding='utf-8') if l.strip()]
    eth_ks_recs = [json.loads(l) for l in open(CHECKPOINT_ETH_KS, encoding='utf-8') if l.strip()]
    compare_paired(eth_base_recs, eth_ks_recs, "ETH Baseline (v1+1H)", "ETH Kitchen Sink (v2+MTF+regime)", md)

    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write("\n".join(md))
    print(f"\n  Report: {REPORT_PATH}")


if __name__ == '__main__':
    main()
