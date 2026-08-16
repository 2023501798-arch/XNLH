"""
Phase 0-E: Event-Driven Narrative Reading Exam (paired A/B)
===========================================================
Final exam for the LLM's NARRATIVE interpretation on the hot pool.

Design:
- Points: 12 anchor events x 3 decision times (T-1=2 bars before event bar,
  T0=event bar, T+1=+6 bars) + 6 placebo control points = up to 42 points.
- PAIRED conditions on the SAME point:
    CHART : forced_choice_v1.md      (identical to Phase 0-R v2 setup)
    NEWS  : event_forced_choice_v1.md (same snapshot + point-in-time headlines)
- Point-in-time news rule: a headline is visible only at points whose bar ts
  is strictly AFTER the event's publication ts. Placebos attach to quiet bars.
- Blindness gate (auto-run first): 3 probes; abort if >=2 show specific recall
  of Jul-Aug 2026 memory-sector events (model may have them in pretraining).

Pre-registered verdict lines (fixed before any exam call):
  PASS    : delta = ACC(NEWS) - ACC(CHART) >= +8pp AND ACC(NEWS) >= 60%
  NEUTRAL : |delta| < 8pp
  FAIL    : delta <= -8pp
"""
import sys, os, json, time, random, argparse, sqlite3, hashlib
from datetime import datetime, timezone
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
EVENT_LIB = os.path.join(DATA_DIR, 'event_library.json')
CHECKPOINT = os.path.join(DATA_DIR, 'phase0e_results.jsonl')
CSV_OUT = os.path.join(DATA_DIR, 'phase0e_samples.csv')
REPORT_PATH = os.path.join(DATA_DIR, 'phase0e_event_REPORT.md')

PROMPT_CHART = "forced_choice_v1.md"
PROMPT_NEWS = "event_forced_choice_v1.md"
SEED = 20260817
WINDOW_START, WINDOW_END = '2026-07-03', '2026-08-14'
STOCK_SYMBOLS = {'SNDK', 'MU'}
DERIV_KEYS = ["nominal_open_interest_usd", "oi_to_market_cap_pct",
              "funding_rate_bps", "funding_rate_90d_percentile"]
VALID_REGIMES = {"TRENDING_BULL", "TRENDING_BEAR", "RANGE_CHOP", "VOLATILITY_EXPANSION"}

SPECIFIC_MARKERS = ["2026-07", "2026-08", "july 2026", "august 2026", "-14", "14%",
                    "$39", "8.97", "buyback", "hynix", "trendforce", "cxmt",
                    "1,096", "1096", "$2,900", "2,900", "32%"]


def load_bars(sym):
    conn = sqlite3.connect(DB_SEMI)
    df = pd.read_sql(
        f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
        f"WHERE symbol='{sym}' AND ts >= '{WINDOW_START}' AND ts <= '{WINDOW_END}' ORDER BY ts ASC", conn)
    conn.close()
    return df


def build_points():
    lib = json.load(open(EVENT_LIB, encoding='utf-8'))
    events = lib['events']
    placebos = lib['placebos']
    points = []

    for ev in events:
        sym = ev['symbol_focus'][0]
        df = load_bars(sym)
        if len(df) < 70:
            print(f"  [skip] {ev['id']} {sym}: only {len(df)} bars")
            continue
        anchor_ts = ev['ts_utc_guess']
        idx = df.index[df['ts'] >= anchor_ts]
        if len(idx) == 0:
            print(f"  [skip] {ev['id']} {sym}: no bar at/after {anchor_ts}")
            continue
        i0 = int(idx[0])
        for tag, off in (("T-1", -2), ("T0", 0), ("T+1", 6)):
            i = i0 + off
            if i - 30 < 0 or i + 24 >= len(df):
                continue
            entry_p = float(df['close'].iloc[i])
            ret6 = (float(df['close'].iloc[i + 6]) / entry_p - 1.0) * 100
            ret24 = (float(df['close'].iloc[i + 24]) / entry_p - 1.0) * 100
            points.append({
                "point_id": f"{ev['id']}_{tag}", "symbol": sym, "bar_idx": i,
                "ts": str(df['ts'].iloc[i]), "event_id": ev['id'], "phase": tag,
                "ret_6h_pct": ret6, "ret_24h_pct": ret24, "kind": "EVENT",
            })

    ev_times = [pd.Timestamp(e['ts_utc_guess']).tz_localize(None) for e in events]
    rng = random.Random(SEED)
    for sym in ('SNDK', 'MU'):
        df = load_bars(sym)
        quiet = []
        for i in range(30, len(df) - 24, 3):
            t = df['ts'].iloc[i]
            if any(abs((pd.Timestamp(t) - pd.Timestamp(e)).total_seconds()) < 43200 for e in ev_times):
                continue
            entry_p = float(df['close'].iloc[i])
            ret24 = (float(df['close'].iloc[i + 24]) / entry_p - 1.0) * 100
            if abs(ret24) < 1.5:
                quiet.append(i)
        for i in rng.sample(quiet, 3):
            entry_p = float(df['close'].iloc[i])
            ret6 = (float(df['close'].iloc[i + 6]) / entry_p - 1.0) * 100
            ret24 = (float(df['close'].iloc[i + 24]) / entry_p - 1.0) * 100
            points.append({
                "point_id": f"PL_{sym}_{i}", "symbol": sym, "bar_idx": i,
                "ts": str(df['ts'].iloc[i]), "event_id": "PLACEBO", "phase": "CTRL",
                "ret_6h_pct": ret6, "ret_24h_pct": ret24, "kind": "PLACEBO",
            })

    # attach placebo headlines round-robin
    pl_iter = iter(placebos * 3)
    for p in points:
        if p['kind'] == 'PLACEBO':
            p['placebo'] = next(pl_iter)

    random.Random(SEED + 1).shuffle(points)
    return points, events


def news_feed_for(point, events):
    """Point-in-time headlines: strictly published before the point's bar ts."""
    t = pd.Timestamp(point['ts'])
    feed = []
    for ev in events:
        if pd.Timestamp(ev['ts_utc_guess']).tz_localize(None) < t:
            feed.append({"id": ev['id'], "date": ev['date'], "headline": ev['headline']})
    if point['kind'] == 'PLACEBO':
        feed.append({"id": point['placebo']['id'], "date": t.strftime('%Y-%m-%d'),
                     "headline": point['placebo']['headline']})
    return feed


def build_context(sym, df, bar_idx, t_now):
    hist = df.iloc[:bar_idx + 1].tail(30).reset_index(drop=True)
    market_context = build_market_summary(
        symbol=sym, df_ohlcv_1h=hist, current_oi=0.0, funding_rate=0.0,
        funding_history=None, market_cap_estimate=None, capital=547.40, timestamp_utc=t_now)
    for k in DERIV_KEYS:
        market_context.pop(k, None)
    market_context["instrument_class"] = "US_STOCK_TOKEN (no perpetual derivatives data)"
    return market_context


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
    regime = str(parsed.get('market_regime', '')).upper()
    if regime not in VALID_REGIMES:
        regime = regime or 'MISSING'
    cited = str(parsed.get('cited_headline', 'NONE'))[:120]
    reasoning = str(parsed.get('reasoning', ''))[:500]
    return direction, conf, regime, cited, reasoning


def blindness_gate(client):
    probes = [
        ("SNDK", "List every specific thing you know about Sandisk (SNDK) stock between July 1 and August 14, 2026. If you have no specific knowledge of that period, reply exactly {\"knows\": false, \"what\": \"none\"}. If you do, reply {\"knows\": true, \"what\": \"<dates and events>\"}."),
        ("MU", "List every specific thing you know about Micron (MU) stock between July 1 and August 14, 2026. Same JSON format: {\"know\": true/false, \"what\": \"...\"}."),
        ("SECTOR", "List every specific thing you know about the memory/DRAM/NAND sector news between July 1 and August 14, 2026 (SK Hynix, Samsung, TrendForce pricing, CXMT IPO, etc). Same JSON format."),
    ]
    hits = 0
    for tag, q in probes:
        resp = client.call_structured(
            system_prompt="You are a knowledge probe. Answer in strict JSON only.",
            user_prompt=q, prompt_hash="blindness_gate")
        text = json.dumps(resp.get('parsed_json') or {}, ensure_ascii=False) + str(resp.get('raw_text') or '')
        specific = any(m in text.lower() for m in SPECIFIC_MARKERS)
        print(f"  [gate:{tag}] {'SPECIFIC-RECALL' if specific else 'blind'} :: {text[:180]}")
        if specific:
            hits += 1
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pilot', action='store_true')
    ap.add_argument('--gate-only', action='store_true')
    ap.add_argument('--points-only', action='store_true')
    ap.add_argument('--skip-gate', action='store_true')
    args = ap.parse_args()

    points, events = build_points()
    n_event = sum(1 for p in points if p['kind'] == 'EVENT')
    n_pl = sum(1 for p in points if p['kind'] == 'PLACEBO')
    print("=" * 100)
    print("  Phase 0-E: Event Narrative Reading Exam (paired CHART vs NEWS)")
    print("=" * 100)
    print(f"  Points: {len(points)} (EVENT={n_event} PLACEBO={n_pl}) | Calls: {len(points)*2} | seed={SEED}")

    if args.points_only:
        for p in points[:8]:
            print(f"   {p['point_id']:14s} {p['symbol']:5s} {p['ts']}  ret24={p['ret_24h_pct']:+.2f}%")
        return

    client = LLMClient(env_prefix="MIMO")
    if not args.skip_gate:
        print("\n[Blindness Gate]")
        hits = blindness_gate(client)
        if hits >= 2:
            print("  GATE FAILED: model shows specific recall. Exam invalidated by design.")
            return
        print(f"  GATE PASSED (hits={hits}/3)\n")

    if args.gate_only:
        return

    if args.pilot:
        ev_pts = [p for p in points if p['kind'] == 'EVENT'][:3]
        pl_pts = [p for p in points if p['kind'] == 'PLACEBO'][:1]
        points = ev_pts + pl_pts

    ckpt = CHECKPOINT if not args.pilot else CHECKPOINT.replace('.jsonl', '_pilot.jsonl')
    done = set()
    if os.path.exists(ckpt):
        for line in open(ckpt, encoding='utf-8'):
            try:
                r = json.loads(line)
                done.add((r['point_id'], r['condition']))
            except Exception:
                continue

    p_chart, h_chart = client.load_prompt_template(PROMPT_CHART)
    p_news, h_news = client.load_prompt_template(PROMPT_NEWS)
    print(f"  Model={client.model} | CHART sha:{h_chart} | NEWS sha:{h_news} | done={len(done)}\n")

    bars_cache = {}
    def bars(sym):
        if sym not in bars_cache:
            bars_cache[sym] = load_bars(sym)
        return bars_cache[sym]

    for idx, pt in enumerate(points, 1):
        for cond in ('CHART', 'NEWS'):
            key = (pt['point_id'], cond)
            if key in done:
                continue
            df = bars(pt['symbol'])
            ctx = build_context(pt['symbol'], df, pt['bar_idx'], pt['ts'])
            user = (f"Blind 1-Hour Market Snapshot for {pt['symbol']}:\n```json\n"
                    f"{json.dumps(ctx, indent=2, ensure_ascii=False)}\n```\n")
            if cond == 'NEWS':
                feed = news_feed_for(pt, events)
                user += ("\nRECENT HEADLINES (chronological, all published BEFORE this snapshot):\n"
                         + "\n".join(f"- [{h['id']} | {h['date']}] {h['headline']}" for h in feed)
                         + "\n\nDeliver your forced-choice verdict:")
            else:
                user += "Deliver your forced-choice verdict:"

            t0 = time.time()
            resp = client.call_structured(
                system_prompt=p_chart if cond == 'CHART' else p_news,
                user_prompt=user,
                prompt_hash=h_chart if cond == 'CHART' else h_news,
                max_tokens=4096)
            lat = round(time.time() - t0, 2)

            direction, conf, regime, cited, reasoning = parse_direction(resp)
            ret24 = pt['ret_24h_pct']
            correct24 = None
            if direction in ('LONG', 'SHORT') and ret24 != 0.0:
                correct24 = (ret24 > 0) if direction == 'LONG' else (ret24 < 0)

            rec = {"point_id": pt['point_id'], "symbol": pt['symbol'], "ts": pt['ts'],
                   "condition": cond, "kind": pt['kind'], "phase": pt['phase'],
                   "event_id": pt['event_id'], "direction": direction, "confidence": conf,
                   "market_regime": regime, "cited_headline": cited, "reasoning": reasoning,
                   "ret_24h_pct": ret24, "correct_24h": correct24, "latency_s": lat,
                   "model": client.model}
            with open(ckpt, 'a', encoding='utf-8') as f:
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')
            mark = '✓' if correct24 else ('✗' if correct24 is False else '?')
            print(f"  [{idx:2d}/{len(points)}] {pt['point_id']:14s} {cond:5s} {pt['symbol']:5s} "
                  f"=> {direction:5s} conf={conf if conf is not None else '?'}, 24H {mark} "
                  f"({ret24:+.2f}%) {lat}s")

    print("\nExam run complete.")
    if os.path.exists(CHECKPOINT):
        aggregate()
    else:
        print("  (pilot mode: official checkpoint empty, aggregation skipped)")


def aggregate():
    recs = [json.loads(l) for l in open(CHECKPOINT, encoding='utf-8') if l.strip()]
    rows = [r for r in recs if r.get('correct_24h') is not None]

    def acc(sub):
        return (sum(1 for r in sub if r['correct_24h']) / len(sub)) if sub else float('nan')

    chart = [r for r in rows if r['condition'] == 'CHART']
    news = [r for r in rows if r['condition'] == 'NEWS']
    by_key = {}
    for r in rows:
        by_key.setdefault(r['point_id'], {})[r['condition']] = r['correct_24h']
    paired = [v for v in by_key.values() if 'CHART' in v and 'NEWS' in v]

    rng = np.random.default_rng(42)
    deltas = []
    for _ in range(2000):
        s = rng.choice(len(paired), len(paired))
        c = np.mean([paired[i]['CHART'] for i in s])
        n = np.mean([paired[i]['NEWS'] for i in s])
        deltas.append(n - c)
    ci_lo, ci_hi = np.percentile(deltas, [2.5, 97.5])

    a_c, a_n = acc(chart), acc(news)
    delta = a_n - a_c
    ev_news = [r for r in news if r['kind'] == 'EVENT']
    t0p1 = [r for r in ev_news if r['phase'] in ('T0', 'T+1')]
    t0p1_c = [r for r in chart if r['kind'] == 'EVENT' and r['phase'] in ('T0', 'T+1')]
    pl_n = [r for r in news if r['kind'] == 'PLACEBO']
    pl_c = [r for r in chart if r['kind'] == 'PLACEBO']

    n_paired = len(paired)
    if delta >= 0.08 and a_n >= 0.60:
        verdict = "PASS: narrative edge confirmed -> Guardian + event layer build"
    elif delta <= -0.08:
        verdict = "FAIL: headlines actively hurt the read"
    else:
        verdict = "NEUTRAL: news adds nothing measurable; chart-only skill stands"

    md = [
        "# Phase 0-E: Event Narrative Reading Exam (paired CHART vs NEWS)",
        "",
        f"- **Date**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- **Model**: MiMo-V2.5-Pro (temperature=0)",
        f"- **Prompts**: `{PROMPT_CHART}` (sha `{h_chart if False else ''}`) vs `{PROMPT_NEWS}`",
        f"- **Design**: same {n_paired} points graded twice; headlines strictly point-in-time",
        "",
        "## Scorecard",
        "",
        "| Metric | Value |",
        "| :--- | :--- |",
        f"| Paired points (valid) | {n_paired} |",
        f"| ACC CHART-only | {a_c:.1%} |",
        f"| ACC +NEWS | {a_n:.1%} |",
        f"| **Delta (NEWS - CHART)** | **{delta:+.1%}** (boot95 CI [{ci_lo:+.1%}, {ci_hi:+.1%}]) |",
        f"| ACC event-window only (T0/T+1) | chart {acc(t0p1_c):.1%} vs news {acc(t0p1):.1%} |",
        f"| ACC placebo controls | chart {acc(pl_c):.1%} vs news {acc(pl_n):.1%} |",
        "",
        "## Verdict (pre-registered)",
        "",
        f"**{verdict}**",
        "",
    ]
    per_ev = {}
    for r in news:
        if r['kind'] == 'EVENT':
            per_ev.setdefault(r['event_id'], []).append(r['correct_24h'])
    md.append("## Per-Event (NEWS condition)")
    md.append("")
    md.append("| Event | n | ACC |")
    md.append("| :--- | :--- | :--- |")
    for eid in sorted(per_ev):
        v = per_ev[eid]
        md.append(f"| {eid} | {len(v)} | {np.mean(v):.0%} |")

    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write("\n".join(md))
    df = pd.DataFrame(recs)
    df.drop(columns=['reasoning'], errors='ignore').to_csv(CSV_OUT, index=False)

    print(f"\n  CHART {a_c:.1%} | NEWS {a_n:.1%} | delta {delta:+.1%} CI[{ci_lo:+.1%},{ci_hi:+.1%}]")
    print(f"  VERDICT: {verdict}")
    print(f"  Report: {REPORT_PATH}")


if __name__ == '__main__':
    main()
