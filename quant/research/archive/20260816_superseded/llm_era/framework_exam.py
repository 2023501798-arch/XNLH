"""
Framework Paradigm Exam — A/B/C variants vs v1 baseline, same points, same pool.
Pre-registered verdict rule:
  any variant pool-level ACC >= 60% AND p < 0.05 -> framework hypothesis HOLDS
  all variants < 55% -> framework hypothesis ABANDONED
Variants:
  BASELINE: forced_choice_v1.md + statistical summary (current paradigm)
  SEQ:      framework_seq_v1.md + raw 30-bar OHLC sequence (price action tape)
  TRI:      framework_tri_v1.md + summary, LONG/SHORT/NO_TRADE (selective)
  COT:      framework_cot_v1.md + summary, structure_read first (two-step)
"""
import sys, os, json, time, random
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(HERE)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import pandas as pd
from scipy import stats

from llm.llm_client import LLMClient
from llm.llm_features import build_market_summary
from research.parallel_exam_engine import (
    load_bars, stratified_sample, fetch_deriv, build_context,
    parse_resp, MAX_WORKERS, DB_SEMI, DB_ALPHA)

DATA_DIR = os.path.join(PROJECT_ROOT, '..', 'data')
VALID_REGIMES = {"TRENDING_BULL", "TRENDING_BEAR", "RANGE_CHOP", "VOLATILITY_EXPANSION"}

SYMBOLS = [
    ("SNDK", DB_SEMI, "2026-07-04", "2026-08-14", 2.5, 1.2, 42),
    ("MU",   DB_SEMI, "2026-07-04", "2026-08-14", 2.5, 1.2, 43),
    ("BTC",  DB_ALPHA, "2026-07-04", "2026-08-13", 1.5, 0.6, 44),
]
N_PER_BUCKET = 12


def build_sequence_context(sym, df_1h):
    c = df_1h['close']
    v = df_1h['volume']
    v_ma = v.rolling(20, min_periods=5).mean()
    v_ratio = (v / v_ma).fillna(1.0)

    def pf(x):
        if x >= 10000:
            return f"{x:.0f}"
        if x >= 100:
            return f"{x:.1f}"
        return f"{x:.2f}"

    bars = []
    for i, (_, r) in enumerate(df_1h.iterrows()):
        ts_short = str(r['ts'])[5:16].replace('T', ' ')
        bars.append(f"{ts_short} O{pf(r['open'])} H{pf(r['high'])} L{pf(r['low'])} "
                    f"C{pf(r['close'])} V{v_ratio.iloc[i]:.1f}x")
    return {
        "symbol": sym,
        "timeframe": "1H",
        "current_price": pf(float(c.iloc[-1])),
        "price_action_tape_last_30_bars": bars,
        "reading_guide": "V = volume ratio vs 20-bar average. Read structure, momentum, rhythm, volume confirmation, key levels.",
    }


def parse_point(resp, allow_no_trade=False):
    parsed = resp.get('parsed_json') or {}
    direction = str(parsed.get('direction', '')).upper()
    allowed = ('LONG', 'SHORT', 'NO_TRADE') if allow_no_trade else ('LONG', 'SHORT')
    if direction not in allowed:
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
    structure = str(parsed.get('structure_read', ''))[:300] if parsed.get('structure_read') else None
    return direction, conf, regime, structure


def run_point(client, prompt_text, prompt_hash, cond_name, sym, pt, df, ctx_mode, allow_no_trade):
    bar_idx = pt['bar_idx']
    t_now = pt['ts']
    df_1h = df.iloc[:bar_idx + 1].tail(30).reset_index(drop=True)
    if ctx_mode == 'seq':
        ctx = build_sequence_context(sym, df_1h)
    else:
        ctx = build_context(sym, df_1h, None, t_now, use_mtf=False)

    user_prompt = (f"Market Snapshot for {sym}:\n```json\n"
                   f"{json.dumps(ctx, indent=1, ensure_ascii=False)}\n```\n"
                   f"Your verdict:")
    t0 = time.time()
    resp = client.call_structured(system_prompt=prompt_text, user_prompt=user_prompt,
                                  prompt_hash=prompt_hash, max_tokens=2048)
    lat = round(time.time() - t0, 2)
    direction, conf, regime, structure = parse_point(resp, allow_no_trade)

    ret24 = pt['ret_24h_pct']
    correct = None
    if direction in ('LONG', 'SHORT') and ret24 != 0.0:
        correct = (ret24 > 0) if direction == 'LONG' else (ret24 < 0)
    return {
        "condition": cond_name, "symbol": sym, "ts": t_now, "stratum": pt['stratum'],
        "direction": direction, "confidence": conf, "regime": regime,
        "structure_read": structure,
        "ret_24h_pct": round(ret24, 3), "correct_24h": correct,
        "latency_s": lat, "cost_usd": resp.get('total_cost_usd', 0.0),
        "model": client.model, "prompt_hash": prompt_hash,
    }


def main():
    random.seed(20260815)
    client = LLMClient(env_prefix="MIMO")

    prompts = {}
    for cond, fname in [("BASELINE", "forced_choice_v1.md"),
                        ("SEQ", "framework_seq_v1.md"),
                        ("TRI", "framework_tri_v1.md"),
                        ("COT", "framework_cot_v1.md")]:
        text, h = client.load_prompt_template(fname)
        prompts[cond] = (text, h)

    points = []
    for sym, db, ws, we, up, chop, seed in SYMBOLS:
        df = load_bars(sym, db, (ws, we))
        pts, avail = stratified_sample(df, N_PER_BUCKET, seed=seed, up_th=up, chop_th=chop)
        for pt in pts:
            pt['symbol'] = sym
            pt['df'] = df
        points.extend(pts)
        print(f"  {sym}: {len(df)} bars, sampled {len(pts)} pts "
              f"(avail {avail}) window {ws}..{we}")

    ctx_mode = {"BASELINE": 'summary', "SEQ": 'seq', "TRI": 'summary', "COT": 'summary'}
    allow_nt = {"BASELINE": False, "SEQ": False, "TRI": True, "COT": False}

    tasks = []
    for cond in prompts:
        for pt in points:
            tasks.append((cond, pt))
    print(f"\n  4 conditions x {len(points)} points = {len(tasks)} calls "
          f"| workers={MAX_WORKERS} | ETA ~{len(tasks)*28/MAX_WORKERS/60:.0f} min")
    print(f"  Pre-registered: any variant >=60% & p<0.05 -> framework HOLDS; "
          f"all <55% -> framework ABANDONED\n")

    results = []
    t_start = time.time()
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futs = {pool.submit(run_point, client, prompts[cond][0], prompts[cond][1],
                            cond, pt['symbol'], pt, pt['df'], ctx_mode[cond], allow_nt[cond]):
                (cond, pt) for cond, pt in tasks}
        done = 0
        for fut in as_completed(futs):
            cond, pt = futs[fut]
            done += 1
            try:
                rec = fut.result()
                results.append(rec)
                mark = 'Y' if rec['correct_24h'] else ('N' if rec['correct_24h'] is False else '-')
                eta = (time.time() - t_start) / done * (len(tasks) - done) / 60
                print(f"  [{done:3d}/{len(tasks)}] [{cond:8s}] {rec['symbol']:5s} "
                      f"{rec['ts'][:16]:16s} => {rec['direction']:12s} conf={rec['confidence']} "
                      f"{mark} ({rec['ret_24h_pct']:+.2f}%) {rec['latency_s']}s ETA:{eta:.0f}m",
                      flush=True)
            except Exception as e:
                print(f"  [{done:3d}/{len(tasks)}] [{cond:8s}] ERROR: {e}", flush=True)

    print(f"\n  Elapsed: {(time.time()-t_start)/60:.1f} min")
    print("\n" + "=" * 96)
    print("  FRAMEWORK EXAM SCORECARD")
    print("=" * 96)
    print(f"  {'Condition':<10} {'n_scored':>8} {'ACC':>7} {'p(>50%)':>8} "
          f"{'NO_TRADE':>8} {'coverage':>8}  per-symbol")
    for cond in prompts:
        recs = [r for r in results if r['condition'] == cond]
        scored = [r for r in recs if r['correct_24h'] is not None]
        nt = sum(1 for r in recs if r['direction'] == 'NO_TRADE')
        pf = sum(1 for r in recs if r['direction'] == 'PARSE_FAILED')
        per_sym = []
        for sym, *_ in SYMBOLS:
            s = [r for r in scored if r['symbol'] == sym]
            if s:
                per_sym.append(f"{sym} {sum(r['correct_24h'] for r in s)}/{len(s)}")
        if scored:
            corr = sum(r['correct_24h'] for r in scored)
            acc = corr / len(scored)
            p = stats.binomtest(corr, len(scored), 0.5, alternative='greater').pvalue
            print(f"  {cond:<10} {len(scored):>8} {acc:>6.1%} {p:>8.4f} "
                  f"{nt:>8} {len(scored)/len(recs):>7.0%}  {' | '.join(per_sym)}  (parse_fail={pf})")
        else:
            print(f"  {cond:<10} 0 — no scored results (parse_fail={pf})")

    print("\n  VERDICT vs pre-registered rule:")
    holds = []
    for cond in prompts:
        if cond == "BASELINE":
            continue
        scored = [r for r in results if r['condition'] == cond and r['correct_24h'] is not None]
        if scored:
            acc = sum(r['correct_24h'] for r in scored) / len(scored)
            p = stats.binomtest(sum(r['correct_24h'] for r in scored), len(scored),
                                0.5, alternative='greater').pvalue
            tag = "HOLDS" if (acc >= 0.60 and p < 0.05) else ("weak" if acc >= 0.55 else "no edge")
            print(f"    {cond:8s}: ACC={acc:.1%} p={p:.4f} -> {tag}")
            if acc >= 0.60 and p < 0.05:
                holds.append(cond)
        else:
            print(f"    {cond:8s}: no scored results")
    print(f"\n  FRAMEWORK HYPOTHESIS: {'HOLDS (' + ', '.join(holds) + ')' if holds else 'REJECTED'}"
          if holds or True else "")

    ts = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')
    out = os.path.join(DATA_DIR, f'framework_exam_{ts}.jsonl')
    with open(out, 'w', encoding='utf-8') as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f"\n  Results saved: {out}")


if __name__ == '__main__':
    main()
