"""
Parallel Exam Engine — runs multiple experiment conditions simultaneously.
Each condition's sample points are pooled and dispatched via ThreadPoolExecutor.
Typical speedup: 84 points × 30s serial = 42min → 8 threads = ~6min.
Multiple conditions run concurrently in the same pool.
"""
import sys, os, json, time, random, sqlite3
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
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
DB_SEMI = os.path.join(DATA_DIR, 'semiconductor_data.db')
DB_ALPHA = os.path.join(DATA_DIR, 'alpha_os.db')
DB_US = os.path.join(DATA_DIR, 'us_stocks.db')

PROMPT_FILE = "forced_choice_v1.md"
VALID_REGIMES = {"TRENDING_BULL", "TRENDING_BEAR", "RANGE_CHOP", "VOLATILITY_EXPANSION"}
DERIV_KEYS = ["nominal_open_interest_usd", "oi_to_market_cap_pct",
              "funding_rate_bps", "funding_rate_90d_percentile"]
BTC_SUPPLY = 19_900_000.0
EXTENDED_BARS = 240
MAX_WORKERS = 8


def load_bars(sym, db_path=None, window=None):
    if db_path is None:
        db_path = DB_SEMI if sym in ('SNDK', 'MU', 'NVDA', 'SOXL') else DB_ALPHA
    conn = sqlite3.connect(db_path)
    w_start, w_end = (window or ('2026-04-11', '2026-08-14'))
    df = pd.read_sql(
        f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
        f"WHERE symbol='{sym}' AND ts >= '{w_start}' AND ts <= '{w_end}' ORDER BY ts ASC",
        conn)
    conn.close()
    return df


def load_bars_daily(sym, db_path=None):
    db_path = db_path or DB_US
    conn = sqlite3.connect(db_path)
    df = pd.read_sql(
        f"SELECT ts, open, high, low, close, volume FROM ohlcv_1d "
        f"WHERE symbol='{sym}' ORDER BY ts ASC", conn)
    conn.close()
    return df


def stratified_sample(df, n_per_bucket, seed, up_th=2.5, chop_th=1.2, step=2, min_history=30, fwd=24):
    buckets = {'TREND_UP': [], 'TREND_DOWN': [], 'RANGE_CHOP': []}
    for i in range(min_history, len(df) - fwd, step):
        entry_p = float(df['close'].iloc[i])
        ret_24h = (float(df['close'].iloc[i + fwd]) / entry_p - 1.0) * 100
        ret_6h = (float(df['close'].iloc[i + 6]) / entry_p - 1.0) * 100 if i + 6 < len(df) else 0.0
        cand = {"bar_idx": i, "ts": str(df['ts'].iloc[i]),
                "ret_6h_pct": ret_6h, "ret_24h_pct": ret_24h}
        if ret_24h >= up_th:
            buckets['TREND_UP'].append(cand)
        elif ret_24h <= -up_th:
            buckets['TREND_DOWN'].append(cand)
        elif abs(ret_24h) <= chop_th:
            buckets['RANGE_CHOP'].append(cand)
    random.seed(seed)
    pts = []
    for s, lst in buckets.items():
        random.shuffle(lst)
        for item in lst[:n_per_bucket]:
            item['stratum'] = s
            pts.append(item)
    random.shuffle(pts)
    return pts, {s: len(l) for s, l in buckets.items()}


def fetch_deriv(sym, t_now):
    if sym in ('SNDK', 'MU', 'NVDA', 'SOXL'):
        return 0.0, 0.0, None
    conn = sqlite3.connect(DB_ALPHA)
    oi_row = conn.execute(
        f"SELECT oi_value FROM open_interest WHERE symbol='{sym}' AND ts <= '{t_now}' "
        f"ORDER BY ts DESC LIMIT 1").fetchone()
    oi = float(oi_row[0]) if oi_row and oi_row[0] is not None else 0.0
    fr_row = conn.execute(
        f"SELECT rate FROM funding_rate WHERE symbol='{sym}' AND ts <= '{t_now}' "
        f"ORDER BY ts DESC LIMIT 1").fetchone()
    fr = float(fr_row[0]) if fr_row and fr_row[0] is not None else 0.0001
    fr_hist = conn.execute(
        f"SELECT rate FROM funding_rate WHERE symbol='{sym}' AND ts <= '{t_now}' "
        f"ORDER BY ts DESC LIMIT 90").fetchall()
    conn.close()
    return oi, fr, [float(r[0]) for r in fr_hist if r[0] is not None]


def build_context(sym, df_1h, df_ext, t_now, use_mtf=False):
    oi, fr, fr_hist = fetch_deriv(sym, t_now)
    mcap = float(df_1h['close'].iloc[-1]) * BTC_SUPPLY if sym == 'BTC' else None
    if use_mtf and df_ext is not None and len(df_ext) >= EXTENDED_BARS:
        ctx = build_mtf_summary(symbol=sym, df_ohlcv_1h=df_1h, df_ohlcv_extended=df_ext,
                                current_oi=oi, funding_rate=fr, funding_history=fr_hist,
                                market_cap_estimate=mcap or 0.0, capital=547.40,
                                timestamp_utc=t_now)
    else:
        ctx = build_market_summary(symbol=sym, df_ohlcv_1h=df_1h,
                                   current_oi=oi, funding_rate=fr, funding_history=fr_hist,
                                   market_cap_estimate=mcap or 0.0, capital=547.40,
                                   timestamp_utc=t_now)
    if sym in ('SNDK', 'MU', 'NVDA', 'SOXL'):
        for k in DERIV_KEYS:
            ctx.pop(k, None)
        ctx["instrument_class"] = "US_STOCK_TOKEN (no perpetual derivatives data)"
    else:
        ctx["instrument_class"] = "CRYPTO_PERP"
    return ctx


def parse_resp(resp):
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
    return direction, conf, regime


def run_single(client, prompt_text, prompt_hash, sym, pt, df, use_mtf):
    bar_idx = pt['bar_idx']
    t_now = pt['ts']
    df_1h = df.iloc[:bar_idx + 1].tail(30).reset_index(drop=True)
    df_ext = df.iloc[:bar_idx + 1].tail(EXTENDED_BARS).reset_index(drop=True) if use_mtf else None
    ctx = build_context(sym, df_1h, df_ext, t_now, use_mtf)
    user_prompt = (f"Blind 1-Hour Market Snapshot for {sym}:\n```json\n"
                   f"{json.dumps(ctx, indent=2, ensure_ascii=False)}\n```\n"
                   f"Deliver your forced-choice verdict:")
    t0 = time.time()
    resp = client.call_structured(system_prompt=prompt_text, user_prompt=user_prompt,
                                  prompt_hash=prompt_hash, max_tokens=4096)
    lat = round(time.time() - t0, 2)
    direction, conf, regime = parse_resp(resp)
    ret24 = pt['ret_24h_pct']
    correct24 = None
    if direction in ('LONG', 'SHORT') and ret24 != 0.0:
        correct24 = (ret24 > 0) if direction == 'LONG' else (ret24 < 0)
    return {
        "symbol": sym, "ts": t_now, "stratum": pt['stratum'],
        "direction": direction, "confidence": conf, "regime": regime,
        "ret_24h_pct": round(ret24, 3), "correct_24h": correct24,
        "latency_s": lat, "cost_usd": resp.get('total_cost_usd', 0.0),
        "model": client.model, "prompt_hash": prompt_hash,
        "use_mtf": use_mtf,
    }


def run_exam(conditions, label="Parallel Exam"):
    """
    conditions: list of dicts with keys:
        name, symbol, df, points, use_mtf, seed
    """
    client = LLMClient(env_prefix="MIMO")
    prompt_text, prompt_hash = client.load_prompt_template(PROMPT_FILE)

    all_tasks = []
    for cond in conditions:
        for pt in cond['points']:
            all_tasks.append((cond, pt))

    print("=" * 100)
    print(f"  {label}")
    print("=" * 100)
    for c in conditions:
        print(f"  [{c['name']}] {c['symbol']} n={len(c['points'])} "
              f"mtf={c['use_mtf']} window={c.get('window','?')}")
    print(f"  Total tasks: {len(all_tasks)} | workers={MAX_WORKERS} | "
          f"model={client.model} | prompt_sha={prompt_hash}")
    print(f"  ETA: ~{len(all_tasks) * 30 / MAX_WORKERS / 60:.0f} min\n")

    results = {}
    t_start = time.time()
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        future_map = {}
        for cond, pt in all_tasks:
            fut = pool.submit(run_single, client, prompt_text, prompt_hash,
                              cond['symbol'], pt, cond['df'], cond['use_mtf'])
            future_map[fut] = (cond['name'], pt)

        done = 0
        for fut in as_completed(future_map):
            cond_name, pt = future_map[fut]
            try:
                rec = fut.result()
                results.setdefault(cond_name, []).append(rec)
                done += 1
                mark = 'Y' if rec['correct_24h'] else ('N' if rec['correct_24h'] is False else '?')
                elapsed = time.time() - t_start
                eta = elapsed / done * (len(all_tasks) - done) / 60
                print(f"  [{done:3d}/{len(all_tasks)}] [{cond_name:20s}] {rec['symbol']:5s} "
                      f"{rec['ts'][:16]} => {rec['direction']:5s} conf={rec['confidence']} "
                      f"24H:{mark} ({rec['ret_24h_pct']:+.2f}%) {rec['latency_s']}s "
                      f"ETA:{eta:.0f}min", flush=True)
            except Exception as e:
                done += 1
                print(f"  [{done:3d}/{len(all_tasks)}] [{cond_name:20s}] ERROR: {e}", flush=True)

    elapsed = time.time() - t_start
    print(f"\n  Total elapsed: {elapsed/60:.1f} min ({len(all_tasks)} calls, "
          f"{MAX_WORKERS} threads, {elapsed/len(all_tasks):.1f}s/call avg)")
    return results


def analyze(results, conditions):
    print("\n" + "=" * 100)
    print("  Scorecard")
    print("=" * 100)
    md_lines = []
    for cond in conditions:
        name = cond['name']
        recs = [r for r in results.get(name, []) if r.get('correct_24h') is not None]
        n = len(recs)
        if n == 0:
            print(f"  {name}: no valid results")
            continue
        correct = sum(r['correct_24h'] for r in recs)
        acc = correct / n
        p_val = stats.binomtest(correct, n, 0.5, alternative='greater').pvalue
        pf = sum(1 for r in recs if r['direction'] == 'PARSE_FAILED')

        by_stratum = {}
        for r in recs:
            s = r['stratum']
            by_stratum.setdefault(s, []).append(r['correct_24h'])

        print(f"\n  [{name}]")
        print(f"    n={n}  ACC={acc:.1%} ({correct}/{n})  p={p_val:.4f}  parse_failed={pf}")
        for s in sorted(by_stratum):
            sl = by_stratum[s]
            sa = sum(sl) / len(sl)
            print(f"    {s:12s}: {sa:.1%} ({sum(sl)}/{len(sl)})")

        md_lines.append(f"| {name} | {n} | {acc:.1%} | {correct}/{n} | {p_val:.4f} | {pf} |")

    print("\n  | Condition | n | ACC | correct | p-value | parse_fail |")
    print("  | :--- | :--- | :--- | :--- | :--- | :--- |")
    for line in md_lines:
        print(f"  {line}")


if __name__ == '__main__':
    # Define all experiment conditions to run in parallel
    conditions = []

    # --- BTC: 1H vs MTF, two time windows ---
    btc_df_full = load_bars('BTC', DB_ALPHA, ('2026-06-01', '2026-08-14'))
    for window_name, ws, we in [("Jun-Jul", '2026-06-01', '2026-07-03'),
                                 ("Jul-Aug", '2026-07-04', '2026-08-13')]:
        btc_df = btc_df_full[(btc_df_full['ts'] >= ws + ' 00:00:00') &
                             (btc_df_full['ts'] <= we + ' 23:59:59')].reset_index(drop=True)
        if len(btc_df) < 60:
            continue
        for use_mtf, tag in [(False, '1H'), (True, 'MTF')]:
            pts, avail = stratified_sample(btc_df, 12, seed=hash(window_name + tag) % 99999,
                                           up_th=1.5, chop_th=0.6)
            if pts:
                conditions.append({
                    "name": f"BTC_{window_name}_{tag}", "symbol": "BTC",
                    "df": btc_df, "points": pts, "use_mtf": use_mtf,
                    "window": f"{ws}..{we}", "seed": hash(window_name + tag) % 99999,
                })

    # --- ETH: 1H vs MTF ---
    eth_df = load_bars('ETH', DB_ALPHA, ('2026-07-04', '2026-08-13'))
    for use_mtf, tag in [(False, '1H'), (True, 'MTF')]:
        pts, _ = stratified_sample(eth_df, 14, seed=20260819, up_th=2.5, chop_th=1.2)
        if pts:
            conditions.append({
                "name": f"ETH_JulAug_{tag}", "symbol": "ETH",
                "df": eth_df, "points": pts, "use_mtf": use_mtf,
                "window": "2026-07-04..2026-08-13", "seed": 20260819,
            })

    # --- SNDK: mature period (Jul-Aug) 1H ---
    sndk_df = load_bars('SNDK', DB_SEMI, ('2026-07-04', '2026-08-14'))
    pts, _ = stratified_sample(sndk_df, 14, seed=20260820, up_th=2.5, chop_th=1.2)
    if pts:
        conditions.append({
            "name": "SNDK_JulAug_1H", "symbol": "SNDK",
            "df": sndk_df, "points": pts, "use_mtf": False,
            "window": "2026-07-04..2026-08-14", "seed": 20260820,
        })

    # --- SNDK: early period (May-Jun) 1H — test with liquid-ish data ---
    sndk_early = load_bars('SNDK', DB_SEMI, ('2026-05-15', '2026-06-30'))
    pts, _ = stratified_sample(sndk_early, 14, seed=20260821, up_th=2.5, chop_th=1.2)
    if pts:
        conditions.append({
            "name": "SNDK_MayJun_1H", "symbol": "SNDK",
            "df": sndk_early, "points": pts, "use_mtf": False,
            "window": "2026-05-15..2026-06-30", "seed": 20260821,
        })

    # --- MU: both periods ---
    for ws, we, tag in [('2026-07-04', '2026-08-14', 'JulAug'),
                         ('2026-05-15', '2026-06-30', 'MayJun')]:
        mu_df = load_bars('MU', DB_SEMI, (ws, we))
        pts, _ = stratified_sample(mu_df, 14, seed=hash(tag) % 99999, up_th=2.5, chop_th=1.2)
        if pts:
            conditions.append({
                "name": f"MU_{tag}_1H", "symbol": "MU",
                "df": mu_df, "points": pts, "use_mtf": False,
                "window": f"{ws}..{we}", "seed": hash(tag) % 99999,
            })

    total_calls = sum(len(c['points']) for c in conditions)
    print(f"\n  {len(conditions)} conditions, {total_calls} total LLM calls")
    print(f"  Estimated time: ~{total_calls * 30 / MAX_WORKERS / 60:.0f} min with {MAX_WORKERS} threads\n")

    results = run_exam(conditions, "Multi-Condition Parallel Exam")
    analyze(results, conditions)

    # Save all results
    ts = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')
    out_path = os.path.join(DATA_DIR, f'parallel_exam_{ts}.jsonl')
    with open(out_path, 'w', encoding='utf-8') as f:
        for cond_name, recs in results.items():
            for r in recs:
                r['condition'] = cond_name
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f"\n  Results saved to {out_path}")
