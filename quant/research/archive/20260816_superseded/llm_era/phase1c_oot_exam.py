"""
Phase 1-C Out-of-Time Exam: Is SNDK 73.5% regime luck or a stable edge?
=======================================================================
Same config as Phase 0-R v2 (v1 prompt, 30-bar 1H, stock pool), but sampled
from a NON-OVERLAPPING earlier window: 2026-04-11 .. 2026-07-03 (token listing
depth limit). Zero overlap with the 07-04..08-13 window used by every prior exam.

Pre-registered verdict (per symbol, n>=25 valid):
  SNDK OOT ACC >= 60%            -> STABLE: edge transfers across regimes
  SNDK OOT ACC <= 55%            -> REGIME_LUCK: Jul-Aug narrative was the edge
  otherwise                      -> INCONCLUSIVE
Also reports combined (in-window + OOT) accuracy with exact binomial p.
"""
import sys, os, json, time, random, sqlite3
from datetime import datetime, timezone
import pandas as pd
from scipy import stats

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from llm.llm_client import LLMClient
from llm.llm_features import build_market_summary

DATA_DIR = os.path.join(PROJECT_ROOT, '..', 'data')
DB_SEMI = os.path.join(DATA_DIR, 'semiconductor_data.db')
CHECKPOINT = os.path.join(DATA_DIR, 'phase1c_oot_results.jsonl')
BASELINE = os.path.join(DATA_DIR, 'phase0r2_results.jsonl')
REPORT_PATH = os.path.join(DATA_DIR, 'phase1c_oot_REPORT.md')

PROMPT_FILE = "forced_choice_v1.md"
SEED = 20260411
PER_SYM_PER_BUCKET = 10
WINDOW_START = '2026-04-11'
WINDOW_END = '2026-07-03'
POOL = ['SNDK', 'MU']
DERIV_KEYS = ["nominal_open_interest_usd", "oi_to_market_cap_pct",
              "funding_rate_bps", "funding_rate_90d_percentile"]
VALID_REGIMES = {"TRENDING_BULL", "TRENDING_BEAR", "RANGE_CHOP", "VOLATILITY_EXPANSION"}


def load_bars(sym):
    conn = sqlite3.connect(DB_SEMI)
    df = pd.read_sql(
        f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
        f"WHERE symbol='{sym}' AND ts >= '{WINDOW_START}' AND ts <= '{WINDOW_END}' ORDER BY ts ASC",
        conn)
    conn.close()
    return df


def collect_points():
    pts = []
    random.seed(SEED)
    for sym in POOL:
        df = load_bars(sym)
        buckets = {'TREND_UP': [], 'TREND_DOWN': [], 'RANGE_CHOP': []}
        for i in range(30, len(df) - 24, 2):
            entry_p = float(df['close'].iloc[i])
            ret_24h = (float(df['close'].iloc[i + 24]) / entry_p - 1.0) * 100
            ret_6h = (float(df['close'].iloc[i + 6]) / entry_p - 1.0) * 100
            cand = {"symbol": sym, "bar_idx": i, "ts": str(df['ts'].iloc[i]),
                    "ret_6h_pct": ret_6h, "ret_24h_pct": ret_24h}
            if ret_24h >= 2.5:
                buckets['TREND_UP'].append(cand)
            elif ret_24h <= -2.5:
                buckets['TREND_DOWN'].append(cand)
            elif abs(ret_24h) <= 1.2:
                buckets['RANGE_CHOP'].append(cand)
        for s, lst in buckets.items():
            random.shuffle(lst)
            for item in lst[:PER_SYM_PER_BUCKET]:
                item['stratum'] = s
                pts.append(item)
        print(f"  {sym}: bars={len(df)} candidates "
              f"up={len(buckets['TREND_UP'])} down={len(buckets['TREND_DOWN'])} chop={len(buckets['RANGE_CHOP'])}")
    random.shuffle(pts)
    return pts


def main():
    print("=" * 100)
    print("  Phase 1-C Out-of-Time Exam (window 2026-04-11 .. 2026-07-03, zero overlap)")
    print("=" * 100)
    points = collect_points()
    print(f"  Sampled: {len(points)} | seed={SEED}")

    done = set()
    if os.path.exists(CHECKPOINT):
        for line in open(CHECKPOINT, encoding='utf-8'):
            try:
                r = json.loads(line)
                done.add((r['symbol'], r['ts']))
            except Exception:
                continue

    client = LLMClient(env_prefix="MIMO")
    prompt_text, prompt_hash = client.load_prompt_template(PROMPT_FILE)
    print(f"  Model={client.model} | Prompt={PROMPT_FILE} sha256:{prompt_hash} | Done={len(done)}\n")

    bars_cache = {s: load_bars(s) for s in POOL}

    for idx, pt in enumerate(points, 1):
        key = (pt['symbol'], pt['ts'])
        if key in done:
            continue
        sym, t_now, bar_idx = pt['symbol'], pt['ts'], pt['bar_idx']
        df = bars_cache[sym]
        df_1h = df.iloc[:bar_idx + 1].tail(30).reset_index(drop=True)

        ctx = build_market_summary(symbol=sym, df_ohlcv_1h=df_1h, capital=547.40,
                                   timestamp_utc=t_now)
        for k in DERIV_KEYS:
            ctx.pop(k, None)
        ctx["instrument_class"] = "US_STOCK_TOKEN (no perpetual derivatives data)"

        user_prompt = (f"Blind 1-Hour Market Snapshot for {sym}:\n```json\n"
                       f"{json.dumps(ctx, indent=2, ensure_ascii=False)}\n```\n"
                       f"Deliver your forced-choice verdict:")

        t0 = time.time()
        resp = client.call_structured(system_prompt=prompt_text, user_prompt=user_prompt,
                                      prompt_hash=prompt_hash, max_tokens=4096)
        lat = round(time.time() - t0, 2)

        parsed = resp.get('parsed_json') or {}
        direction = str(parsed.get('direction', '')).upper()
        if direction not in ('LONG', 'SHORT'):
            direction = 'PARSE_FAILED'
        try:
            conf = float(parsed.get('confidence'))
            if conf > 1.5:
                conf /= 100.0
        except (TypeError, ValueError):
            conf = None
        regime = str(parsed.get('market_regime', '')).upper()
        if regime not in VALID_REGIMES:
            regime = regime or 'MISSING'

        ret24 = pt['ret_24h_pct']
        correct24 = None
        if direction in ('LONG', 'SHORT') and ret24 != 0.0:
            correct24 = (ret24 > 0) if direction == 'LONG' else (ret24 < 0)

        rec = {"symbol": sym, "ts": t_now, "stratum": pt['stratum'],
               "direction": direction, "confidence": conf, "regime": regime,
               "ret_24h_pct": round(ret24, 3), "correct_24h": correct24,
               "latency_s": lat, "cost_usd": resp.get('total_cost_usd', 0.0),
               "model": client.model, "prompt_hash": prompt_hash}
        with open(CHECKPOINT, 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')

        mark = 'Y' if correct24 else ('N' if correct24 is False else '?')
        print(f"[{idx:3d}/{len(points)}] [{pt['stratum']:10s}] {sym:5s} @ {t_now[:16]} "
              f"=> {direction:5s} conf={conf if conf is not None else '?'} "
              f"24H:{mark} ({ret24:+.2f}%) {lat}s", flush=True)

    print("\nOOT run complete. Analyzing...")
    analyze()


def analyze():
    oot = []
    for line in open(CHECKPOINT, encoding='utf-8'):
        try:
            r = json.loads(line)
            if r.get('correct_24h') is not None:
                oot.append(r)
        except Exception:
            continue
    base = []
    if os.path.exists(BASELINE):
        for line in open(BASELINE, encoding='utf-8'):
            try:
                r = json.loads(line)
                if r.get('symbol') in POOL and r.get('correct_24h') is not None:
                    base.append(r)
            except Exception:
                continue

    lines = ["=" * 100, "  Phase 1-C Out-of-Time Scorecard", "=" * 100]
    md = ["# Phase 1-C Out-of-Time Exam",
          "",
          f"- **Date**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
          f"- **Window**: {WINDOW_START} .. {WINDOW_END} (zero overlap with Jul-Aug exams)",
          f"- **Prompt**: `{PROMPT_FILE}` sha:`{prompt_hash_ref}`",
          "",
          "| Symbol | OOT n | OOT ACC | Jul-Aug ACC (n) | Combined ACC (n) | binom p (combined) | Verdict |",
          "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |"]

    for sym in POOL:
        o = [r for r in oot if r['symbol'] == sym]
        b = [r for r in base if r['symbol'] == sym]
        if not o:
            continue
        n_o = len(o)
        acc_o = sum(r['correct_24h'] for r in o) / n_o
        n_b = len(b)
        acc_b = sum(r['correct_24h'] for r in b) / n_b if b else float('nan')
        allc = [r['correct_24h'] for r in (o + b)]
        k = sum(allc); n = len(allc)
        acc_c = k / n
        p_c = stats.binomtest(k, n, 0.5, alternative='greater').pvalue
        if sym == 'SNDK':
            verdict = ("STABLE: edge transfers" if acc_o >= 0.60 else
                       "REGIME_LUCK: Jul-Aug narrative was the edge" if acc_o <= 0.55 else
                       "INCONCLUSIVE")
        else:
            verdict = "reference only (MU edge was never significant)"
        lines.append(f"  {sym}: OOT {acc_o:.1%} ({n_o}) | Jul-Aug {acc_b:.1%} ({n_b}) "
                     f"| combined {acc_c:.1%} ({n}) p={p_c:.4f} -> {verdict}")
        md.append(f"| {sym} | {n_o} | {acc_o:.1%} | {acc_b:.1%} ({n_b}) | {acc_c:.1%} ({n}) | {p_c:.4f} | {verdict} |")

    oot_all = sum(r['correct_24h'] for r in oot)
    lines.append(f"  Pool OOT overall: {oot_all/len(oot):.1%} ({oot_all}/{len(oot)})")
    md += ["", f"**Pool OOT overall: {oot_all/len(oot):.1%} ({oot_all}/{len(oot)})**", ""]

    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write("\n".join(md))
    print("\n".join(lines))
    print(f"\n  Report -> {REPORT_PATH}")


prompt_hash_ref = ""
if __name__ == '__main__':
    client_tmp = LLMClient(env_prefix="MIMO")
    _, prompt_hash_ref = client_tmp.load_prompt_template(PROMPT_FILE)
    main()
