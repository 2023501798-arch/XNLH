"""
Phase 0-R: Forced-Choice Direction Retest (Pre-Registered Adjudication)
=======================================================================
Purpose: Distinguish H1 (model cannot read direction) from H2 (previous
architecture suppressed commitment) after the Phase 0 elimination verdict.

Design:
- Single arm: MiMo-V2.5-Pro, prompt forced_choice_v1.md (no HOLD/FLAT escape).
- Fresh sample: seed 20260815, 28x3 strata, physically excludes ALL points of
  the seed-100 official set (reproduced with ts_cap for determinism) and the
  ETH poison window (07-12 05:00 ~ 08-03 00:00).
- Single call, dual output: direction (LONG/SHORT) + regime classification.
- Checkpointed JSONL per call; idempotent reruns skip done points.

Pre-registered verdict lines (fixed 2026-08-15, BEFORE any run):
- Direction acc(24H) >= 58%                     -> H2: architecture was the bottleneck -> Phase 1 rebuild
- Direction acc(24H) <= 53% AND regime p >= 0.05 -> H1: direction perception absent -> close direction line
- Direction acc(24H) <= 53% AND regime p < 0.05  -> H1+GATE: LLM repositioned as Regime Gate + Guardian
- 53% < acc < 58%                                -> inconclusive -> expand n before verdict
- n_valid < 80                                   -> verdict forbidden (Constitution Rule 9)
"""
import sys, os, json, time, random, argparse
from datetime import datetime, timezone
import pandas as pd
from scipy import stats

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from llm.llm_client import LLMClient
from llm.llm_features import build_market_summary

DB_ALPHA_OS = os.path.join(PROJECT_ROOT, '..', 'data', 'alpha_os.db')
DATA_DIR = os.path.join(PROJECT_ROOT, '..', 'data')
CHECKPOINT = os.path.join(DATA_DIR, 'phase0r_results.jsonl')
PILOT_CKPT = os.path.join(DATA_DIR, 'phase0r_pilot.jsonl')
CSV_OUT = os.path.join(DATA_DIR, 'phase0r_samples.csv')
REPORT_PATH = os.path.join(DATA_DIR, 'phase0r_forced_choice_REPORT.md')

PROMPT_FILE = "forced_choice_v1.md"
OLD_SEED = 100
NEW_SEED = 20260815
N_PER_BUCKET = 28
# Cap used only to reproduce the old official selection deterministically
OLD_RUN_TS_CAP = '2026-08-14 15:00'

CIRCULATING_SUPPLIES = {"ETH": 120400000.0, "ZEC": 16300000.0, "HYPE": 333333333.0}

VALID_REGIMES = {"TRENDING_BULL", "TRENDING_BEAR", "RANGE_CHOP", "VOLATILITY_EXPANSION"}
MOVEMENT_REGIMES = {"TRENDING_BULL", "TRENDING_BEAR", "VOLATILITY_EXPANSION"}


def is_eth_poisoned_window(ts_str: str) -> bool:
    return "2026-07-12T05:00:00" <= ts_str < "2026-08-03T00:00:00"


def collect_stratified_points(conn, target_per_bucket: int, seed: int,
                              ts_cap: str = None, exclude_keys: frozenset = frozenset()):
    symbols = ['HYPE', 'ZEC', 'ETH']
    bucket_up, bucket_down, bucket_chop = [], [], []

    for sym in symbols:
        q = f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '2026-07-01'"
        if ts_cap:
            q += f" AND ts <= '{ts_cap}'"
        q += " ORDER BY ts ASC"
        df = pd.read_sql(q, conn)
        if len(df) < 60:
            continue

        for i in range(30, len(df) - 24, 2):
            t_str = str(df['ts'].iloc[i])
            if sym == 'ETH' and is_eth_poisoned_window(t_str):
                continue
            if (sym, t_str) in exclude_keys:
                continue

            entry_p = float(df['close'].iloc[i])
            ret_24h = (float(df['close'].iloc[i + 24]) / entry_p - 1.0) * 100
            ret_6h = (float(df['close'].iloc[i + 6]) / entry_p - 1.0) * 100
            cand = {"symbol": sym, "bar_idx": i, "ts": t_str, "entry_price": entry_p,
                    "ret_6h_pct": ret_6h, "ret_24h_pct": ret_24h}

            if ret_24h >= 2.5:
                bucket_up.append(cand)
            elif ret_24h <= -2.5:
                bucket_down.append(cand)
            elif abs(ret_24h) <= 1.2:
                bucket_chop.append(cand)

    random.seed(seed)
    random.shuffle(bucket_up)
    random.shuffle(bucket_down)
    random.shuffle(bucket_chop)

    selected_up = bucket_up[:target_per_bucket]
    selected_down = bucket_down[:target_per_bucket]
    selected_chop = bucket_chop[:target_per_bucket]

    for item in selected_up:
        item["stratum"] = "TREND_UP"
    for item in selected_down:
        item["stratum"] = "TREND_DOWN"
    for item in selected_chop:
        item["stratum"] = "RANGE_CHOP"

    combined = selected_up + selected_down + selected_chop
    random.shuffle(combined)
    return combined


def fetch_point_context(conn, sym: str, bar_idx: int, t_now: str):
    df_sym = pd.read_sql(
        f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '2026-07-01' ORDER BY ts ASC",
        conn)
    df_history = df_sym.iloc[:bar_idx + 1].tail(30).reset_index(drop=True)

    oi_row = conn.execute(
        f"SELECT oi_value FROM open_interest WHERE symbol='{sym}' AND ts <= '{t_now}' ORDER BY ts DESC LIMIT 1").fetchone()
    current_oi = float(oi_row[0]) if oi_row and oi_row[0] is not None else 1000000.0

    fr_row = conn.execute(
        f"SELECT rate FROM funding_rate WHERE symbol='{sym}' AND ts <= '{t_now}' ORDER BY ts DESC LIMIT 1").fetchone()
    funding_rate = float(fr_row[0]) if fr_row and fr_row[0] is not None else 0.0001

    fr_hist = conn.execute(
        f"SELECT rate FROM funding_rate WHERE symbol='{sym}' AND ts <= '{t_now}' ORDER BY ts DESC LIMIT 90").fetchall()
    funding_history = [float(r[0]) for r in fr_hist if r[0] is not None]

    market_cap = float(df_history['close'].iloc[-1]) * CIRCULATING_SUPPLIES.get(sym, 100000000.0)
    return df_history, current_oi, funding_rate, funding_history, market_cap


def load_checkpoint(path):
    done, recs = set(), []
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                    recs.append(r)
                    done.add((r['symbol'], r['ts']))
                except Exception:
                    continue
    return done, recs


def append_result(path, rec):
    with open(path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')


def run_experiment(pilot: bool = False):
    import sqlite3
    conn = sqlite3.connect(DB_ALPHA_OS)

    old_keys = {(p['symbol'], p['ts']) for p in collect_stratified_points(
        conn, N_PER_BUCKET, seed=OLD_SEED, ts_cap=OLD_RUN_TS_CAP)}
    points = collect_stratified_points(conn, N_PER_BUCKET, seed=NEW_SEED, exclude_keys=old_keys)

    if pilot:
        by_stratum = {}
        for p in points:
            by_stratum.setdefault(p['stratum'], []).append(p)
        points = [p for s in ("TREND_UP", "TREND_DOWN", "RANGE_CHOP") for p in by_stratum.get(s, [])[:2]]

    overlap = sum(1 for p in points if (p['symbol'], p['ts']) in old_keys)
    ckpt_path = PILOT_CKPT if pilot else CHECKPOINT
    done, recs = load_checkpoint(ckpt_path)

    print("=" * 100)
    mode = "PILOT (n=6, pipeline validation only)" if pilot else "OFFICIAL (n>=80, pre-registered)"
    print(f"  Phase 0-R Forced-Choice Retest [{mode}]")
    print(f"  Seed={NEW_SEED} | Excluded old seed-{OLD_SEED} points={len(old_keys)} | Overlap={overlap}")
    print(f"  Strata: UP={sum(1 for p in points if p['stratum']=='TREND_UP')} "
          f"DOWN={sum(1 for p in points if p['stratum']=='TREND_DOWN')} "
          f"CHOP={sum(1 for p in points if p['stratum']=='RANGE_CHOP')} | Done={len(done)}")
    print("=" * 100)

    client = LLMClient(env_prefix="MIMO")
    prompt_text, prompt_hash = client.load_prompt_template(PROMPT_FILE)
    print(f"  Model={client.model} | Prompt={PROMPT_FILE} sha256:{prompt_hash}")

    for idx, item in enumerate(points, 1):
        key = (item['symbol'], item['ts'])
        if key in done:
            continue

        sym, stratum, t_now = item['symbol'], item['stratum'], item['ts']
        df_history, oi, fr, fr_hist, mcap = fetch_point_context(conn, sym, item['bar_idx'], t_now)

        market_context = build_market_summary(
            symbol=sym, df_ohlcv_1h=df_history, current_oi=oi, funding_rate=fr,
            funding_history=fr_hist, market_cap_estimate=mcap, capital=547.40,
            timestamp_utc=t_now)
        user_prompt = (f"Blind 1-Hour Market Snapshot for {sym}:\n```json\n"
                       f"{json.dumps(market_context, indent=2, ensure_ascii=False)}\n```\n"
                       f"Deliver your forced-choice verdict:")

        start_t = time.time()
        resp = client.call_structured(system_prompt=prompt_text, user_prompt=user_prompt,
                                      prompt_hash=prompt_hash)
        lat = round(time.time() - start_t, 2)

        parsed = resp.get('parsed_json') or {}
        direction = str(parsed.get('direction', '')).upper()
        if direction not in ('LONG', 'SHORT'):
            direction = 'PARSE_FAILED'
        confidence = parsed.get('confidence')
        try:
            confidence = float(confidence)
            if confidence > 1.5:
                confidence = confidence / 100.0
        except (TypeError, ValueError):
            confidence = None
        regime = str(parsed.get('market_regime', '')).upper()
        if regime not in VALID_REGIMES:
            regime = regime if regime else 'MISSING'

        ret6, ret24 = item['ret_6h_pct'], item['ret_24h_pct']
        if direction in ('LONG', 'SHORT') and ret24 != 0.0:
            correct6 = (ret6 > 0) if direction == 'LONG' else (ret6 < 0)
            correct24 = (ret24 > 0) if direction == 'LONG' else (ret24 < 0)
        else:
            correct6 = correct24 = None

        rec = {"symbol": sym, "ts": t_now, "stratum": stratum, "direction": direction,
               "confidence": confidence, "regime": regime,
               "ret_6h_pct": round(ret6, 3), "ret_24h_pct": round(ret24, 3),
               "correct_6h": correct6, "correct_24h": correct24,
               "reasoning": str(parsed.get('reasoning', ''))[:200],
               "latency_s": lat, "cost_usd": resp.get('total_cost_usd', 0.0),
               "model": resp.get('model_version', client.model), "prompt_hash": prompt_hash,
               "error": resp.get('error')}
        append_result(ckpt_path, rec)
        recs.append(rec)

        mark = '?' if correct24 is None else ('Y' if correct24 else 'N')
        print(f"[{idx:02d}/{len(points)}] [{stratum:10s}] {sym:4s} @ {t_now[5:16]} "
              f"=> {direction:6s} conf={confidence if confidence is not None else 'NA'} "
              f"regime={regime:20s} 24H:{mark} ({ret24:+.2f}%) {lat}s")

    conn.close()

    if not pilot:
        analyze_and_report(recs, n_excluded=len(old_keys))


def analyze_and_report(recs, n_excluded: int = 0):
    df = pd.DataFrame(recs)
    df.to_csv(CSV_OUT, index=False, encoding='utf-8-sig')

    n_total = len(df)
    valid = df[(df['direction'].isin(['LONG', 'SHORT'])) & (df['correct_24h'].notna())]
    n_valid = len(valid)
    n_parse_fail = int((df['direction'] == 'PARSE_FAILED').sum())

    k = int(valid['correct_24h'].sum())
    acc24 = k / n_valid * 100 if n_valid else 0.0
    k6 = int(valid['correct_6h'].sum())
    acc6 = k6 / n_valid * 100 if n_valid else 0.0
    binom_p = stats.binomtest(k, n_valid, 0.5, alternative='greater').pvalue if n_valid else 1.0

    n_long = int((valid['direction'] == 'LONG').sum())
    n_short = n_valid - n_long

    # Regime discrimination: |ret24h| of movement-labeled vs range-labeled
    regime_p, abs_move_move, abs_move_range = None, None, None
    mv = valid[valid['regime'].isin(MOVEMENT_REGIMES)]['ret_24h_pct'].abs()
    rg = valid[valid['regime'] == 'RANGE_CHOP']['ret_24h_pct'].abs()
    if len(mv) >= 5 and len(rg) >= 5:
        regime_p = stats.mannwhitneyu(mv, rg, alternative='greater').pvalue
        abs_move_move, abs_move_range = float(mv.mean()), float(rg.mean())

    # Confidence calibration
    cal_hi = cal_lo = None
    if valid['confidence'].notna().sum() >= 10:
        med = valid['confidence'].median()
        hi = valid[valid['confidence'] >= med]
        lo = valid[valid['confidence'] < med]
        if len(hi) >= 5 and len(lo) >= 5:
            cal_hi = float(hi['correct_24h'].mean() * 100)
            cal_lo = float(lo['correct_24h'].mean() * 100)

    # Per-stratum
    per_stratum = valid.groupby('stratum')['correct_24h'].agg(['count', 'sum'])
    conf_matrix = pd.crosstab(valid['regime'], valid['stratum'])

    total_cost = float(df['cost_usd'].sum())
    mean_lat = float(df['latency_s'].mean())

    if n_valid < 80:
        verdict = f"NO VERDICT (n_valid={n_valid} < 80, Constitution Rule 9)"
    elif acc24 >= 58.0:
        verdict = ("H2_CONFIRMED: previous architecture suppressed commitment. "
                   "Direction line lives -> Phase 1 rebuild (LLM direction + rule trigger).")
    elif acc24 <= 53.0:
        if regime_p is not None and regime_p < 0.05:
            verdict = ("H1+GATE: direction perception absent, but regime reading works. "
                       "Reposition LLM as Regime Gate + Guardian; direction returns to systematic rules.")
        else:
            verdict = ("H1_CONFIRMED: direction perception absent with no regime edge. "
                       "Direction line closed permanently; LLM restricted to Guardian/research.")
    else:
        verdict = f"INCONCLUSIVE (53% < acc={acc24:.1f}% < 58%). Expand sample before verdict."

    print("\n" + "=" * 100)
    print("  Phase 0-R Scorecard (Pre-Registered)")
    print("=" * 100)
    print(f"  n_total={n_total}  n_valid={n_valid}  parse_failed={n_parse_fail}")
    print(f"  Direction split: LONG={n_long} SHORT={n_short}")
    print(f"  ACC 24H: {acc24:.1f}% ({k}/{n_valid})  binom p={binom_p:.4f} | ACC 6H: {acc6:.1f}%")
    if regime_p is not None:
        print(f"  Regime |ret24| movement={abs_move_move:.2f}% vs range={abs_move_range:.2f}%  MWU p={regime_p:.4f}")
    if cal_hi is not None:
        print(f"  Calibration: hi-conf acc={cal_hi:.1f}% vs lo-conf acc={cal_lo:.1f}%")
    print(f"  Cost=${total_cost:.3f}  mean latency={mean_lat:.1f}s")
    print(f"  VERDICT: {verdict}")

    report = f"""# Phase 0-R: Forced-Choice Direction Retest (Pre-Registered)

- **Date**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}
- **Model**: MiMo-V2.5-Pro (temperature=0)
- **Prompt**: `{PROMPT_FILE}` (SHA256: `{df['prompt_hash'].iloc[0] if n_total else 'n/a'}`)
- **Sample**: seed={NEW_SEED}, 28x3 strata, excludes seed-{OLD_SEED} official set ({n_excluded} pts) and ETH poison window
- **Design**: HOLD/FLAT forbidden; direction forced LONG/SHORT; single call carries regime classification

## 1. Scorecard

| Metric | Value | Pre-registered line | Status |
| :--- | :--- | :--- | :--- |
| n_valid | {n_valid} | >= 80 | {'OK' if n_valid >= 80 else 'FORBIDDEN'} |
| Parse failure | {n_parse_fail}/{n_total} | - | - |
| Direction split (L/S) | {n_long}/{n_short} | - | - |
| **ACC 24H** | **{acc24:.1f}%** ({k}/{n_valid}) | >=58 H2 / <=53 H1 | see verdict |
| Binomial p (one-tail) | {binom_p:.4f} | - | - |
| ACC 6H | {acc6:.1f}% | secondary | - |
| Regime discrimination | {'p=%.4f' % regime_p if regime_p is not None else 'n/a'} | p<0.05 => Gate value | - |
| Calibration hi/lo conf | {f'{cal_hi:.1f}% / {cal_lo:.1f}%' if cal_hi is not None else 'n/a'} | hi>lo preferred | - |

## 2. Per-Stratum Accuracy (24H)

{per_stratum.to_string() if len(per_stratum) else 'n/a'}

## 3. Regime x True-Stratum Confusion

{conf_matrix.to_string() if not conf_matrix.empty else 'n/a'}

## 4. Verdict (pre-registered lines, fixed 2026-08-15)

**{verdict}**

---
- Cost: ${total_cost:.3f} | Mean latency: {mean_lat:.1f}s
- Artifacts: `data/phase0r_samples.csv` (self-contained per-sample records), `data/phase0r_results.jsonl` (checkpoint)
"""
    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write(report)
    print(f"\n  Report -> {REPORT_PATH}\n  Samples -> {CSV_OUT}")


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--pilot', action='store_true', help='Run 6-point pipeline validation only')
    args = ap.parse_args()
    run_experiment(pilot=args.pilot)
