"""
TRI Selectivity Exam — double sample to adjudicate the NO_TRADE anomaly.
Fresh 216 points (new seeds, no overlap with framework_exam's 108).
Pre-registered verdict:
  retained-sample ACC >= 60% AND p < 0.05 -> selective line SURVIVES
  otherwise -> framework line fully closed
"""
import sys, os, json, time, random
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(HERE)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from scipy import stats
from llm.llm_client import LLMClient
from research.parallel_exam_engine import load_bars, stratified_sample, MAX_WORKERS
from research.framework_exam import SYMBOLS, run_point

DATA_DIR = os.path.join(PROJECT_ROOT, '..', 'data')
N_PER_BUCKET = 24
NEW_SEEDS = {"SNDK": 20260816, "MU": 20260817, "BTC": 20260818}


def main():
    client = LLMClient(env_prefix="MIMO")
    prompt_text, prompt_hash = client.load_prompt_template("framework_tri_v1.md")

    points = []
    for sym, db, ws, we, up, chop, _old in SYMBOLS:
        df = load_bars(sym, db, (ws, we))
        pts, avail = stratified_sample(df, N_PER_BUCKET, seed=NEW_SEEDS[sym],
                                       up_th=up, chop_th=chop)
        for pt in pts:
            pt['symbol'] = sym
            pt['df'] = df
        points.extend(pts)
        print(f"  {sym}: sampled {len(pts)} pts (avail {avail})")

    print(f"\n  TRI double-sample: {len(points)} points | workers={MAX_WORKERS} "
          f"| ETA ~{len(points)*29/MAX_WORKERS/60:.0f} min")
    print(f"  Pre-registered: retained ACC>=60% & p<0.05 -> SURVIVES; else line CLOSED\n")

    results = []
    t_start = time.time()
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futs = {pool.submit(run_point, client, prompt_text, prompt_hash,
                            "TRI2", pt['symbol'], pt, pt['df'], 'summary', True):
                pt for pt in points}
        done = 0
        for fut in as_completed(futs):
            pt = futs[fut]
            done += 1
            try:
                rec = fut.result()
                results.append(rec)
                mark = 'Y' if rec['correct_24h'] else ('N' if rec['correct_24h'] is False else '-')
                eta = (time.time() - t_start) / done * (len(points) - done) / 60
                print(f"  [{done:3d}/{len(points)}] {rec['symbol']:5s} {rec['ts'][:16]:16s} "
                      f"=> {rec['direction']:12s} conf={rec['confidence']} {mark} "
                      f"({rec['ret_24h_pct']:+.2f}%) ETA:{eta:.0f}m", flush=True)
            except Exception as e:
                print(f"  [{done:3d}/{len(points)}] ERROR: {e}", flush=True)

    print(f"\n  Elapsed: {(time.time()-t_start)/60:.1f} min")
    print("\n" + "=" * 90)
    print("  TRI DOUBLE-SAMPLE SCORECARD")
    print("=" * 90)
    recs = results
    retained = [r for r in recs if r['correct_24h'] is not None]
    nt = sum(1 for r in recs if r['direction'] == 'NO_TRADE')
    pf = sum(1 for r in recs if r['direction'] == 'PARSE_FAILED')

    per_sym = []
    for sym, *_ in SYMBOLS:
        s = [r for r in retained if r['symbol'] == sym]
        if s:
            per_sym.append(f"{sym} {sum(r['correct_24h'] for r in s)}/{len(s)}")

    if retained:
        corr = sum(r['correct_24h'] for r in retained)
        acc = corr / len(retained)
        p = stats.binomtest(corr, len(retained), 0.5, alternative='greater').pvalue
        print(f"  total={len(recs)}  retained={len(retained)} (coverage {len(retained)/len(recs):.0%})  "
              f"NO_TRADE={nt}  parse_fail={pf}")
        print(f"  RETAINED ACC = {acc:.1%} ({corr}/{len(retained)})  p={p:.4f}")
        print(f"  per-symbol: {' | '.join(per_sym)}")

        conf_split = {}
        for r in retained:
            c = r['confidence'] or 0
            key = 'conf>=0.7' if c >= 0.7 else 'conf<0.7'
            conf_split.setdefault(key, []).append(r['correct_24h'])
        for k, v in conf_split.items():
            print(f"  {k}: {sum(v)}/{len(v)} = {sum(v)/len(v):.0%}")

        verdict = "SURVIVES" if (acc >= 0.60 and p < 0.05) else "CLOSED"
        print(f"\n  PRE-REGISTERED VERDICT: {verdict}")
        if verdict == "SURVIVES":
            pool_acc = (corr + 12) / (len(retained) + 18)
            print(f"  (combined with round 1: {(corr+12)}/{len(retained)+18} = {pool_acc:.1%})")
    else:
        print("  no retained results")

    ts = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')
    out = os.path.join(DATA_DIR, f'tri_exam_{ts}.jsonl')
    with open(out, 'w', encoding='utf-8') as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f"\n  Results saved: {out}")


if __name__ == '__main__':
    main()
