"""
Phase 1-B BTC MTF Expansion Exam: v1 prompt + market-structure (4H/1D) features
===============================================================================
Prior evidence: BTC with v1+MTF hit 66.7% vs 44.4% baseline, but n=18 only.
This exam quadruples the BTC sample (60 new points, zero overlap with the 19
already-used BTC timestamps) and runs BOTH conditions on every point (paired).

BTC-adapted strata thresholds (BTC 24H vol is lower than stock tokens):
  TREND_UP: ret24 >= +1.5%   TREND_DOWN: ret24 <= -1.5%   RANGE_CHOP: |ret24| <= 0.6%

Pre-registered verdict (n>=50 valid pairs):
  MTF delta > +3pp AND McNemar p < 0.10   -> BTC adopts MTF (market structure)
  otherwise                                -> BTC stays 1H-only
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
from llm.llm_features import build_market_summary, build_mtf_summary

DATA_DIR = os.path.join(PROJECT_ROOT, '..', 'data')
DB_ALPHA = os.path.join(DATA_DIR, 'alpha_os.db')
CKPT_BASE = os.path.join(DATA_DIR, 'phase1b_btc_base.jsonl')
CKPT_MTF = os.path.join(DATA_DIR, 'phase1b_btc_mtf.jsonl')
OLD_RESULTS = [os.path.join(DATA_DIR, f) for f in
               ('phase0r2_results.jsonl', 'phase1_mtf_results.jsonl',
                'phase1_kitchen_sink_RESULTS.jsonl')]
REPORT_PATH = os.path.join(DATA_DIR, 'phase1b_btc_mtf_REPORT.md')

PROMPT_FILE = "forced_choice_v1.md"
SEED = 20260818
N_PER_BUCKET = 20
WINDOW_START = '2026-06-20'   # extra head-room so every point has 240 extended bars
WINDOW_END = '2026-08-13'
SAMPLE_START = '2026-07-04'   # actual sampling window (matches old exams)
UP_TH, CHOP_TH = 1.5, 0.6
EXTENDED_BARS = 240
BTC_SUPPLY = 19_900_000.0
VALID_REGIMES = {"TRENDING_BULL", "TRENDING_BEAR", "RANGE_CHOP", "VOLATILITY_EXPANSION"}


def load_bars():
    conn = sqlite3.connect(DB_ALPHA)
    df = pd.read_sql(
        f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
        f"WHERE symbol='BTC' AND ts >= '{WINDOW_START}' AND ts <= '{WINDOW_END}' ORDER BY ts ASC",
        conn)
    conn.close()
    return df


def collect_points(df, exclude_ts):
    buckets = {'TREND_UP': [], 'TREND_DOWN': [], 'RANGE_CHOP': []}
    for i in range(EXTENDED_BARS, len(df) - 24, 2):
        ts = str(df['ts'].iloc[i])
        if ts < SAMPLE_START or ts in exclude_ts:
            continue
        entry_p = float(df['close'].iloc[i])
        ret_24h = (float(df['close'].iloc[i + 24]) / entry_p - 1.0) * 100
        cand = {"bar_idx": i, "ts": ts, "ret_24h_pct": ret_24h}
        if ret_24h >= UP_TH:
            buckets['TREND_UP'].append(cand)
        elif ret_24h <= -UP_TH:
            buckets['TREND_DOWN'].append(cand)
        elif abs(ret_24h) <= CHOP_TH:
            buckets['RANGE_CHOP'].append(cand)
    random.seed(SEED)
    pts = []
    for s, lst in buckets.items():
        random.shuffle(lst)
        for item in lst[:N_PER_BUCKET]:
            item['stratum'] = s
            pts.append(item)
        print(f"  {s}: {len(lst)} fresh candidates -> took {min(N_PER_BUCKET, len(lst))}")
    random.shuffle(pts)
    return pts


def fetch_deriv(t_now):
    conn = sqlite3.connect(DB_ALPHA)
    oi_row = conn.execute(
        f"SELECT oi_value FROM open_interest WHERE symbol='BTC' AND ts <= '{t_now}' "
        f"ORDER BY ts DESC LIMIT 1").fetchone()
    oi = float(oi_row[0]) if oi_row and oi_row[0] is not None else 0.0
    fr_row = conn.execute(
        f"SELECT rate FROM funding_rate WHERE symbol='BTC' AND ts <= '{t_now}' "
        f"ORDER BY ts DESC LIMIT 1").fetchone()
    fr = float(fr_row[0]) if fr_row and fr_row[0] is not None else 0.0001
    fr_hist = conn.execute(
        f"SELECT rate FROM funding_rate WHERE symbol='BTC' AND ts <= '{t_now}' "
        f"ORDER BY ts DESC LIMIT 90").fetchall()
    conn.close()
    return oi, fr, [float(r[0]) for r in fr_hist if r[0] is not None]


def parse_direction(resp):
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
    return direction, conf


def load_done(path):
    done = set()
    if os.path.exists(path):
        for line in open(path, encoding='utf-8'):
            try:
                done.add(json.loads(line)['ts'])
            except Exception:
                continue
    return done


def main():
    exclude_ts = set()
    for p in OLD_RESULTS:
        if os.path.exists(p):
            for line in open(p, encoding='utf-8'):
                try:
                    r = json.loads(line)
                    if r.get('symbol') == 'BTC':
                        exclude_ts.add(r['ts'])
                except Exception:
                    continue
    print("=" * 100)
    print("  Phase 1-B BTC MTF Expansion (paired base vs MTF, v1 prompt)")
    print("=" * 100)
    df = load_bars()
    print(f"  BTC bars: {len(df)} | {df['ts'].iloc[0]} .. {df['ts'].iloc[-1]} | excluded old ts={len(exclude_ts)}")
    points = collect_points(df, exclude_ts)
    print(f"  Sampled: {len(points)} | seed={SEED} | th up/down={UP_TH}% chop={CHOP_TH}%")

    client = LLMClient(env_prefix="MIMO")
    prompt_text, prompt_hash = client.load_prompt_template(PROMPT_FILE)
    done_base, done_mtf = load_done(CKPT_BASE), load_done(CKPT_MTF)
    print(f"  Model={client.model} | Prompt={PROMPT_FILE} sha256:{prompt_hash} "
          f"| done base={len(done_base)} mtf={len(done_mtf)}\n")

    for idx, pt in enumerate(points, 1):
        t_now, bar_idx = pt['ts'], pt['bar_idx']
        df_1h = df.iloc[:bar_idx + 1].tail(30).reset_index(drop=True)
        df_ext = df.iloc[:bar_idx + 1].tail(EXTENDED_BARS).reset_index(drop=True)
        oi, fr, fr_hist = fetch_deriv(t_now)
        mcap = float(df_1h['close'].iloc[-1]) * BTC_SUPPLY

        for cond, ckpt, done in (('BASE', CKPT_BASE, done_base), ('MTF', CKPT_MTF, done_mtf)):
            if t_now in done:
                continue
            if cond == 'BASE':
                ctx = build_market_summary(symbol='BTC', df_ohlcv_1h=df_1h,
                                           current_oi=oi, funding_rate=fr,
                                           funding_history=fr_hist,
                                           market_cap_estimate=mcap, capital=547.40,
                                           timestamp_utc=t_now)
            else:
                ctx = build_mtf_summary(symbol='BTC', df_ohlcv_1h=df_1h,
                                        df_ohlcv_extended=df_ext,
                                        current_oi=oi, funding_rate=fr,
                                        funding_history=fr_hist,
                                        market_cap_estimate=mcap, capital=547.40,
                                        timestamp_utc=t_now)
            ctx["instrument_class"] = "CRYPTO_PERP"

            user_prompt = (f"Blind 1-Hour Market Snapshot for BTC:\n```json\n"
                           f"{json.dumps(ctx, indent=2, ensure_ascii=False)}\n```\n"
                           f"Deliver your forced-choice verdict:")
            t0 = time.time()
            resp = client.call_structured(system_prompt=prompt_text, user_prompt=user_prompt,
                                          prompt_hash=prompt_hash, max_tokens=4096)
            lat = round(time.time() - t0, 2)
            direction, conf = parse_direction(resp)

            ret24 = pt['ret_24h_pct']
            correct24 = None
            if direction in ('LONG', 'SHORT') and ret24 != 0.0:
                correct24 = (ret24 > 0) if direction == 'LONG' else (ret24 < 0)
            rec = {"symbol": "BTC", "ts": t_now, "stratum": pt['stratum'], "cond": cond,
                   "direction": direction, "confidence": conf,
                   "ret_24h_pct": round(ret24, 3), "correct_24h": correct24,
                   "latency_s": lat, "cost_usd": resp.get('total_cost_usd', 0.0),
                   "model": client.model, "prompt_hash": prompt_hash,
                   "has_4h": "timeframe_4h" in ctx, "has_1d": "timeframe_1d" in ctx}
            with open(ckpt, 'a', encoding='utf-8') as f:
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')

            mark = 'Y' if correct24 else ('N' if correct24 is False else '?')
            print(f"[{idx:2d}/{len(points)}] [{cond:4s}] {t_now[:16]} => {direction:5s} "
                  f"conf={conf if conf is not None else '?'} 24H:{mark} ({ret24:+.2f}%) {lat}s",
                  flush=True)

    print("\nExpansion complete. Analyzing...")
    analyze(prompt_hash)


def analyze(prompt_hash):
    base_map, mtf_map = {}, {}
    for path, m in ((CKPT_BASE, base_map), (CKPT_MTF, mtf_map)):
        if os.path.exists(path):
            for line in open(path, encoding='utf-8'):
                try:
                    r = json.loads(line)
                    m[r['ts']] = r
                except Exception:
                    continue

    paired = [(base_map[t], mtf_map[t]) for t in base_map if t in mtf_map
              and base_map[t].get('correct_24h') is not None
              and mtf_map[t].get('correct_24h') is not None]
    n = len(paired)
    acc_b = sum(1 for b, m in paired if b['correct_24h']) / n if n else 0
    acc_m = sum(1 for b, m in paired if m['correct_24h']) / n if n else 0
    delta = acc_m - acc_b
    b_only = sum(1 for b, m in paired if b['correct_24h'] and not m['correct_24h'])
    m_only = sum(1 for b, m in paired if not b['correct_24h'] and m['correct_24h'])
    if b_only + m_only > 0:
        p = stats.binomtest(min(b_only, m_only), b_only + m_only, 0.5).pvalue
    else:
        p = 1.0

    strata = {}
    for b, m in paired:
        s = b.get('stratum', '?')
        strata.setdefault(s, {'b': [], 'm': []})
        strata[s]['b'].append(b['correct_24h'])
        strata[s]['m'].append(m['correct_24h'])

    if delta > 0.03 and p < 0.10:
        verdict = "BTC_ADOPTS_MTF: market structure adds edge on BTC"
    else:
        verdict = "BTC_STAYS_1H: no proven MTF gain"

    md = ["# Phase 1-B BTC MTF Expansion Exam",
          "",
          f"- **Date**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
          f"- **Design**: paired, {n} fresh BTC points (zero overlap with 19 old ts), v1 prompt",
          f"- **Strata thresholds**: +/-{UP_TH}% trend, {CHOP_TH}% chop (BTC-adapted)",
          "",
          "| Metric | 1H Baseline | MTF (1H+4H+1D) |",
          "| :--- | :--- | :--- |",
          f"| Paired valid | {n} | {n} |",
          f"| ACC 24H | {acc_b:.1%} | {acc_m:.1%} |",
          f"| Delta | — | **{delta:+.1%}** |",
          f"| McNemar p | — | {p:.4f} (B-only={b_only}, M-only={m_only}) |",
          "",
          "## Per-Stratum",
          "",
          "| Stratum | n | Base | MTF | Delta |",
          "| :--- | :--- | :--- | :--- | :--- |"]
    for s in sorted(strata):
        d = strata[s]
        ab = np.mean(d['b']); am = np.mean(d['m'])
        md.append(f"| {s} | {len(d['b'])} | {ab:.1%} | {am:.1%} | {am-ab:+.1%} |")
    md += ["", "## Verdict (pre-registered)", "", f"**{verdict}**", ""]

    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write("\n".join(md))
    print(f"  Base={acc_b:.1%}  MTF={acc_m:.1%}  delta={delta:+.1%}  p={p:.4f}")
    print(f"  VERDICT: {verdict}")
    print(f"  Report -> {REPORT_PATH}")


if __name__ == '__main__':
    main()
