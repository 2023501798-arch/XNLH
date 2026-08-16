"""
Phase 0-R v2: Forced-Choice Retest on HOT POOL (SNDK + MU, BTC anchor)
======================================================================
FINAL adjudication exam for the direction line, on the real deployment pool.

- Hot pool: SNDK, MU (US stock tokens, semiconductor_data.db, 1h bars only)
- Anchor:   BTC (alpha_os.db, full derivatives: OI / funding / 90d percentile)
- Stock symbols get derivatives keys REMOVED from context (not zeros) and an
  instrument_class marker, so the model knows no perp data exists.
- Same forced-choice prompt (forced_choice_v1.md), same pre-registered lines:
    acc(24H) >= 58%                     -> H2: rebuild entry (Phase 1)
    acc(24H) <= 53% and regime p >= .05 -> H1: close direction line
    acc(24H) <= 53% and regime p <  .05 -> H1+GATE: Gate/Guardian only
    53% < acc < 58%                     -> inconclusive
    n_valid < 80                        -> verdict forbidden
- Seed 20260816, checkpoint phase0r2_results.jsonl (idempotent reruns).
"""
import sys, os, json, time, random, argparse, sqlite3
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
DB_ALPHA = os.path.join(DATA_DIR, 'alpha_os.db')
CHECKPOINT = os.path.join(DATA_DIR, 'phase0r2_results.jsonl')
PILOT_CKPT = os.path.join(DATA_DIR, 'phase0r2_pilot.jsonl')
CSV_OUT = os.path.join(DATA_DIR, 'phase0r2_samples.csv')
REPORT_PATH = os.path.join(DATA_DIR, 'phase0r2_hotpool_REPORT.md')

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
MOVEMENT_REGIMES = {"TRENDING_BULL", "TRENDING_BEAR", "VOLATILITY_EXPANSION"}


def load_bars(sym: str):
    if sym in STOCK_SYMBOLS:
        conn = sqlite3.connect(DB_SEMI)
    else:
        conn = sqlite3.connect(DB_ALPHA)
    df = pd.read_sql(
        f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
        f"WHERE symbol='{sym}' AND ts >= '{WINDOW_START}' AND ts <= '{WINDOW_END}' ORDER BY ts ASC",
        conn)
    conn.close()
    return df


def collect_stratified_points(target_per_bucket: int, seed: int):
    bucket_up, bucket_down, bucket_chop = [], [], []
    availability = {}

    for sym in POOL:
        df = load_bars(sym)
        up = down = chop = 0
        for i in range(30, len(df) - 24, 2):
            t_str = str(df['ts'].iloc[i])
            entry_p = float(df['close'].iloc[i])
            ret_24h = (float(df['close'].iloc[i + 24]) / entry_p - 1.0) * 100
            ret_6h = (float(df['close'].iloc[i + 6]) / entry_p - 1.0) * 100
            cand = {"symbol": sym, "bar_idx": i, "ts": t_str, "entry_price": entry_p,
                    "ret_6h_pct": ret_6h, "ret_24h_pct": ret_24h}
            if ret_24h >= 2.5:
                bucket_up.append(cand); up += 1
            elif ret_24h <= -2.5:
                bucket_down.append(cand); down += 1
            elif abs(ret_24h) <= 1.2:
                bucket_chop.append(cand); chop += 1
        availability[sym] = {"bars": len(df), "up": up, "down": down, "chop": chop}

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
    return combined, availability


def fetch_point_context(sym: str, bar_idx: int, t_now: str):
    df = load_bars(sym)
    df_history = df.iloc[:bar_idx + 1].tail(30).reset_index(drop=True)

    if sym in STOCK_SYMBOLS:
        return df_history, None, None, None, None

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
    market_cap = float(df_history['close'].iloc[-1]) * BTC_SUPPLY
    return df_history, current_oi, funding_rate, funding_history, market_cap


def build_context_for(sym, df_history, oi, fr, fr_hist, mcap, t_now):
    market_context = build_market_summary(
        symbol=sym, df_ohlcv_1h=df_history,
        current_oi=oi if oi is not None else 0.0,
        funding_rate=fr if fr is not None else 0.0,
        funding_history=fr_hist, market_cap_estimate=mcap,
        capital=547.40, timestamp_utc=t_now)
    if sym in STOCK_SYMBOLS:
        for k in DERIV_KEYS:
            market_context.pop(k, None)
        market_context["instrument_class"] = "US_STOCK_TOKEN (no perpetual derivatives data)"
    else:
        market_context["instrument_class"] = "CRYPTO_PERP"
    return market_context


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


def run_experiment(pilot: bool = False, sample_check: bool = False):
    points, availability = collect_stratified_points(N_PER_BUCKET, SEED)

    print("=" * 100)
    print("  Phase 0-R v2 HOT POOL (SNDK + MU + BTC) Forced-Choice Retest")
    print("=" * 100)
    for sym, av in availability.items():
        print(f"  {sym:5s} bars={av['bars']:4d}  candidates up={av['up']:4d} down={av['down']:4d} chop={av['chop']:4d}")
    print(f"  Sampled: {len(points)} "
          f"(UP={sum(1 for p in points if p['stratum']=='TREND_UP')} "
          f"DOWN={sum(1 for p in points if p['stratum']=='TREND_DOWN')} "
          f"CHOP={sum(1 for p in points if p['stratum']=='RANGE_CHOP')}) seed={SEED}")

    if sample_check:
        print("  [sample-check] no API calls made. Exiting.")
        return

    if pilot:
        by_stratum = {}
        for p in points:
            by_stratum.setdefault(p['stratum'], []).append(p)
        points = [p for s in ("TREND_UP", "TREND_DOWN", "RANGE_CHOP") for p in by_stratum.get(s, [])[:2]]

    ckpt_path = PILOT_CKPT if pilot else CHECKPOINT
    done, recs = load_checkpoint(ckpt_path)
    print(f"  Mode={'PILOT n=6' if pilot else 'OFFICIAL'} Done={len(done)}\n")

    client = LLMClient(env_prefix="MIMO")
    prompt_text, prompt_hash = client.load_prompt_template(PROMPT_FILE)
    print(f"  Model={client.model} | Prompt={PROMPT_FILE} sha256:{prompt_hash}\n")

    for idx, item in enumerate(points, 1):
        key = (item['symbol'], item['ts'])
        if key in done:
            continue

        sym, stratum, t_now = item['symbol'], item['stratum'], item['ts']
        df_history, oi, fr, fr_hist, mcap = fetch_point_context(sym, item['bar_idx'], t_now)
        market_context = build_context_for(sym, df_history, oi, fr, fr_hist, mcap, t_now)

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

    if not pilot:
        analyze_and_report(recs)


def analyze_and_report(recs):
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

    regime_p, abs_mv, abs_rg = None, None, None
    mv = valid[valid['regime'].isin(MOVEMENT_REGIMES)]['ret_24h_pct'].abs()
    rg = valid[valid['regime'] == 'RANGE_CHOP']['ret_24h_pct'].abs()
    if len(mv) >= 5 and len(rg) >= 5:
        regime_p = stats.mannwhitneyu(mv, rg, alternative='greater').pvalue
        abs_mv, abs_rg = float(mv.mean()), float(rg.mean())

    cal_hi = cal_lo = None
    if valid['confidence'].notna().sum() >= 10:
        med = valid['confidence'].median()
        hi = valid[valid['confidence'] >= med]
        lo = valid[valid['confidence'] < med]
        if len(hi) >= 5 and len(lo) >= 5:
            cal_hi = float(hi['correct_24h'].mean() * 100)
            cal_lo = float(lo['correct_24h'].mean() * 100)

    per_symbol = valid.groupby('symbol')['correct_24h'].agg(['count', 'sum', 'mean'])
    per_stratum = valid.groupby('stratum')['correct_24h'].agg(['count', 'sum'])

    total_cost = float(df['cost_usd'].sum())
    mean_lat = float(df['latency_s'].mean())

    if n_valid < 80:
        verdict = f"NO VERDICT (n_valid={n_valid} < 80, Constitution Rule 9)"
    elif acc24 >= 58.0:
        verdict = ("H2_CONFIRMED: architecture suppressed commitment. Direction line lives "
                   "-> Phase 1 rebuild on hot pool (SNDK/MU + BTC).")
    elif acc24 <= 53.0:
        if regime_p is not None and regime_p < 0.05:
            verdict = ("H1+GATE: direction absent, regime reading works. LLM = Regime Gate + Guardian; "
                       "direction returns to systematic rules.")
        else:
            verdict = ("H1_CONFIRMED: no directional edge and no regime edge on the real pool. "
                       "Direction line closed; LLM restricted to Guardian/research.")
    else:
        verdict = f"INCONCLUSIVE (53% < acc={acc24:.1f}% < 58%). Expand sample before verdict."

    print("\n" + "=" * 100)
    print("  Phase 0-R v2 HOT POOL Scorecard (Pre-Registered)")
    print("=" * 100)
    print(f"  n_total={n_total}  n_valid={n_valid}  parse_failed={n_parse_fail}")
    print(f"  Direction split: LONG={n_long} SHORT={n_short}")
    print(f"  ACC 24H: {acc24:.1f}% ({k}/{n_valid})  binom p={binom_p:.4f} | ACC 6H: {acc6:.1f}%")
    if regime_p is not None:
        print(f"  Regime |ret24| movement={abs_mv:.2f}% vs range={abs_rg:.2f}%  MWU p={regime_p:.4f}")
    if cal_hi is not None:
        print(f"  Calibration: hi-conf acc={cal_hi:.1f}% vs lo-conf acc={cal_lo:.1f}%")
    print(f"  Cost=${total_cost:.3f}  mean latency={mean_lat:.1f}s")
    print(f"  VERDICT: {verdict}")

    prompt_hash = df['prompt_hash'].iloc[0] if n_total else 'n/a'
    report = f"""# Phase 0-R v2: Forced-Choice Retest on HOT POOL (SNDK + MU + BTC)

- **Date**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}
- **Model**: MiMo-V2.5-Pro (temperature=0)
- **Prompt**: `{PROMPT_FILE}` (SHA256: `{prompt_hash}`)
- **Pool**: SNDK + MU (US stock tokens, semiconductor_data.db, no derivatives) + BTC (alpha_os.db, full derivatives)
- **Window**: {WINDOW_START} ~ {WINDOW_END} | Seed={SEED} | n={n_total}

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

## 2. Per-Symbol Accuracy (24H)

{per_symbol.to_string() if len(per_symbol) else 'n/a'}

## 3. Per-Stratum Accuracy (24H)

{per_stratum.to_string() if len(per_stratum) else 'n/a'}

## 4. Verdict (pre-registered lines, fixed 2026-08-15)

**{verdict}**

---
- Cost: ${total_cost:.3f} | Mean latency: {mean_lat:.1f}s
- Artifacts: `data/phase0r2_samples.csv`, `data/phase0r2_results.jsonl`
- Relation to Phase 0-R v1 (crypto pool HYPE/ZEC/ETH): v1 = baseline reference; v2 = final adjudication.
"""
    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write(report)
    print(f"\n  Report -> {REPORT_PATH}\n  Samples -> {CSV_OUT}")


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--pilot', action='store_true', help='Run 6-point pipeline validation only')
    ap.add_argument('--sample-check', action='store_true', help='Print strata availability, no API calls')
    args = ap.parse_args()
    run_experiment(pilot=args.pilot, sample_check=args.sample_check)
