import sys, os, json, sqlite3
sys.stdout.reconfigure(encoding='utf-8')
DATA_DIR = r'd:/XNLH/data'
DB_ALPHA = os.path.join(DATA_DIR, 'alpha_os.db')

df_rows = sqlite3.connect(DB_ALPHA).execute(
    "SELECT ts, close FROM ohlcv_1h WHERE symbol='BTC' "
    "AND ts >= '2026-07-04' AND ts <= '2026-08-13' ORDER BY ts ASC").fetchall()
print(f"BTC bars in window: {len(df_rows)}")

old_ts = set()
for f in ['phase0r2_results.jsonl', 'phase1_mtf_results.jsonl',
          'phase1_kitchen_sink_RESULTS.jsonl']:
    p = os.path.join(DATA_DIR, f)
    if not os.path.exists(p):
        print(f"(skip missing {f})")
        continue
    cnt = 0
    for line in open(p, encoding='utf-8'):
        try:
            r = json.loads(line)
        except Exception:
            continue
        if r.get('symbol') == 'BTC':
            old_ts.add(r['ts']); cnt += 1
    print(f"{f}: BTC rows={cnt}")
print(f"old BTC unique ts: {len(old_ts)}")

for up_th, chop_th in [(2.5, 1.2), (1.5, 0.6), (1.2, 0.5), (1.0, 0.4)]:
    up = down = chop = up_new = down_new = chop_new = 0
    for i in range(240, len(df_rows) - 24, 2):
        ts = df_rows[i][0]
        r24 = (df_rows[i + 24][1] / df_rows[i][1] - 1.0) * 100
        is_new = ts not in old_ts
        if r24 >= up_th:
            up += 1; up_new += is_new
        elif r24 <= -up_th:
            down += 1; down_new += is_new
        elif abs(r24) <= chop_th:
            chop += 1; chop_new += is_new
    print(f"th=({up_th},{chop_th}): total up={up}({up_new} new) down={down}({down_new} new) chop={chop}({chop_new} new)")
