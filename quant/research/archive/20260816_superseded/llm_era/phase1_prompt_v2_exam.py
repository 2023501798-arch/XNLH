"""
Phase 1 Prompt v2 A/B Exam: Knowledge-Enhanced Prompt vs Baseline
==================================================================
Same 84 sample points as Phase 0-R v2 (seed=20260816, SNDK/MU/BTC).
Tests: does adding market knowledge + decision process to the prompt improve accuracy?

Group A = existing v2 results (phase0r2_results.jsonl) — v1 prompt (24 lines, bare)
Group B = this run, using forced_choice_v2.md (80 lines, with knowledge base)

Same features (30-bar 1H only, no MTF), same model, same seed.
Only difference: the prompt.

Pre-registered verdict:
  v2 wins if ACC(B) > ACC(A) + 3pp AND McNemar p < 0.10
  NEUTRAL if |ACC(B) - ACC(A)| < 3pp
  v2 hurts if ACC(B) < ACC(A) - 3pp AND McNemar p < 0.10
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
CHECKPOINT = os.path.join(DATA_DIR, 'phase1_prompt_v2_results.jsonl')
BASELINE = os.path.join(DATA_DIR, 'phase0r2_results.jsonl')
REPORT_PATH = os.path.join(DATA_DIR, 'phase1_prompt_v2_REPORT.md')

PROMPT_FILE = "forced_choice_v2.md"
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


def load_bars(sym):
    conn = sqlite3.connect(DB_SEMI if sym in STOCK_SYMBOLS else DB_ALPHA)
    df = pd.read_sql(
        f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
        f"WHERE symbol='{sym}' AND ts >= '{WINDOW_START}' AND ts <= '{WINDOW_END}' ORDER BY ts ASC",
        conn)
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
        return 0.0, 0.0, None, None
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
    print("  Phase 1 Prompt v2 A/B Exam: Knowledge-Enhanced vs Baseline")
    print("=" * 100)
    print(f"  Points: {len(points)} | seed={SEED} | prompt={PROMPT_FILE}")

    client = LLMClient(env_prefix="MIMO")
    prompt_text, prompt_hash = client.load_prompt_template(PROMPT_FILE)
    print(f"  Model={client.model} | Prompt sha:{prompt_hash}")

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
            ctx["instrument_class"] = "US_STOCK_TOKEN (no perpetual derivatives data)"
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
               "model": client.model, "prompt_version": "v2",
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
    v2_recs = [json.loads(l) for l in open(CHECKPOINT, encoding='utf-8') if l.strip()]
    base_recs = [json.loads(l) for l in open(BASELINE, encoding='utf-8') if l.strip()]

    base_map = {(r['symbol'], r['ts']): r for r in base_recs}
    v2_map = {(r['symbol'], r['ts']): r for r in v2_recs}

    paired = []
    for key in base_map:
        if key in v2_map:
            b = base_map[key]
            m = v2_map[key]
            if b.get('correct_24h') is not None and m.get('correct_24h') is not None:
                paired.append((b, m))

    n = len(paired)
    b_correct = sum(1 for b, m in paired if b['correct_24h'])
    m_correct = sum(1 for b, m in paired if m['correct_24h'])
    acc_b = b_correct / n if n else 0
    acc_m = m_correct / n if n else 0
    delta = acc_m - acc_b

    b_only = sum(1 for b, m in paired if b['correct_24h'] and not m['correct_24h'])
    m_only = sum(1 for b, m in paired if not b['correct_24h'] and m['correct_24h'])
    if b_only + m_only > 0:
        if b_only + m_only >= 25:
            mcnemar_stat = (abs(b_only - m_only) - 1) ** 2 / (b_only + m_only)
            mcnemar_p = 1 - stats.chi2.cdf(mcnemar_stat, 1)
        else:
            mcnemar_p = stats.binomtest(min(b_only, m_only), b_only + m_only, 0.5).pvalue
    else:
        mcnemar_p = 1.0

    strata = {}
    for b, m in paired:
        s = b.get('stratum', '?')
        strata.setdefault(s, {'base': [], 'v2': []})
        strata[s]['base'].append(b['correct_24h'])
        strata[s]['v2'].append(m['correct_24h'])

    syms = {}
    for b, m in paired:
        s = b['symbol']
        syms.setdefault(s, {'base': [], 'v2': []})
        syms[s]['base'].append(b['correct_24h'])
        syms[s]['v2'].append(m['correct_24h'])

    if delta > 0.03 and mcnemar_p < 0.10:
        verdict = "PROMPT_V2_WINS: knowledge-enhanced prompt improves accuracy"
    elif delta < -0.03 and mcnemar_p < 0.10:
        verdict = "PROMPT_V2_HURTS: knowledge-enhanced prompt degrades accuracy"
    else:
        verdict = "NEUTRAL: no significant difference"

    v2_tokens = [r.get('prompt_tokens', 0) for r in v2_recs if r.get('prompt_tokens', 0) > 0]
    base_tokens = [r.get('prompt_tokens', 0) for r in base_recs if r.get('prompt_tokens', 0) > 0]
    avg_v2_tok = np.mean(v2_tokens) if v2_tokens else 0
    avg_base_tok = np.mean(base_tokens) if base_tokens else 0

    # Confidence calibration
    v2_conf_correct = [(m['confidence'], m['correct_24h']) for b, m in paired if m['confidence'] is not None]
    base_conf_correct = [(b['confidence'], b['correct_24h']) for b, m in paired if b['confidence'] is not None]

    md = [
        "# Phase 1 Prompt v2 A/B Exam: Knowledge-Enhanced vs Baseline",
        "",
        f"- **Date**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **Model**: MiMo-V2.5-Pro (temperature=0)",
        f"- **Prompt A (baseline)**: forced_choice_v1.md (24 lines, bare)",
        f"- **Prompt B (v2)**: forced_choice_v2.md (80 lines, with knowledge base)",
        f"- **Features**: identical (30-bar 1H, no MTF) — only prompt differs",
        f"- **Seed**: {SEED} (identical sample points as Phase 0-R v2)",
        "",
        "## Scorecard",
        "",
        "| Metric | Baseline (v1 prompt) | v2 prompt |",
        "| :--- | :--- | :--- |",
        f"| Paired valid | {n} | {n} |",
        f"| ACC 24H | {acc_b:.1%} ({b_correct}/{n}) | {acc_m:.1%} ({m_correct}/{n}) |",
        f"| **Delta** | — | **{delta:+.1%}** |",
        f"| McNemar p | — | {mcnemar_p:.4f} (B-only={b_only}, V2-only={m_only}) |",
        f"| Avg prompt tokens | {avg_base_tok:.0f} | {avg_v2_tok:.0f} (+{avg_v2_tok-avg_base_tok:.0f}) |",
        "",
        "## Per-Stratum",
        "",
        "| Stratum | n | Baseline ACC | v2 ACC | Delta |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for s in sorted(strata):
        d = strata[s]
        ab = sum(d['base']) / len(d['base']) if d['base'] else 0
        am = sum(d['v2']) / len(d['v2']) if d['v2'] else 0
        md.append(f"| {s} | {len(d['base'])} | {ab:.1%} | {am:.1%} | {am-ab:+.1%} |")

    md += [
        "",
        "## Per-Symbol",
        "",
        "| Symbol | n | Baseline ACC | v2 ACC | Delta |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for s in sorted(syms):
        d = syms[s]
        ab = sum(d['base']) / len(d['base']) if d['base'] else 0
        am = sum(d['v2']) / len(d['v2']) if d['v2'] else 0
        md.append(f"| {s} | {len(d['base'])} | {ab:.1%} | {am:.1%} | {am-ab:+.1%} |")

    # Confidence calibration comparison
    if v2_conf_correct and base_conf_correct:
        md += [
            "",
            "## Confidence Calibration",
            "",
            "| Prompt | High-conf (>0.6) ACC | Low-conf (<0.4) ACC | Spread |",
            "| :--- | :--- | :--- | :--- |",
        ]
        for label, confs in [("v1 baseline", base_conf_correct), ("v2 knowledge", v2_conf_correct)]:
            hi = [c for c, _ in confs if c >= 0.6]
            hi_c = [correct for c, correct in confs if c >= 0.6]
            lo = [c for c, _ in confs if c < 0.4]
            lo_c = [correct for c, correct in confs if c < 0.4]
            hi_acc = sum(hi_c) / len(hi_c) if hi_c else 0
            lo_acc = sum(lo_c) / len(lo_c) if lo_c else 0
            md.append(f"| {label} | {hi_acc:.1%} ({len(hi_c)}) | {lo_acc:.1%} ({len(lo_c)}) | {hi_acc-lo_acc:+.1%} |")

    md += [
        "",
        "## Verdict (pre-registered)",
        "",
        f"**{verdict}**",
        "",
    ]

    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write("\n".join(md))

    print(f"\n  Baseline (v1): {acc_b:.1%} ({b_correct}/{n})")
    print(f"  v2 prompt:     {acc_m:.1%} ({m_correct}/{n})")
    print(f"  Delta:         {delta:+.1%}  McNemar p={mcnemar_p:.4f}")
    print(f"  Tokens:        base={avg_base_tok:.0f}  v2={avg_v2_tok:.0f}  (+{avg_v2_tok-avg_base_tok:.0f})")
    print(f"  VERDICT:       {verdict}")
    print(f"  Report:        {REPORT_PATH}")


if __name__ == '__main__':
    main()
