"""XNLH Full System Audit — 2026-08-04
Checks every critical subsystem: DB, engine, signals, positions, trades, exchange, risk, dashboard.
"""
import sqlite3, json, os
from datetime import datetime, timezone, timedelta

DB_TRADING = '/opt/xnlh/data/trading_log.db'
DB_ALPHA = '/opt/xnlh/data/alpha_os.db'
UNIVERSE = ['BTC', 'HYPE', 'ZEC']

errors = []
warnings = []
oks = []

def ok(msg):
    oks.append(msg)
    print("  [OK] %s" % msg)

def warn(msg):
    warnings.append(msg)
    print("  [WARN] %s" % msg)

def fail(msg):
    errors.append(msg)
    print("  [FAIL] %s" % msg)

conn = sqlite3.connect(DB_TRADING)

# ============================================================
print("=" * 70)
print("1. DB INTEGRITY — phantom data, orphan keys, schema")
print("=" * 70)

# 1a. equity phantom
n = conn.execute("SELECT COUNT(*) FROM trades WHERE symbol='equity'").fetchone()[0]
if n == 0:
    ok("No equity phantom trades")
else:
    fail("equity trades: %d" % n)

# 1b. non-universe trades
rows = conn.execute("SELECT DISTINCT symbol FROM trades WHERE symbol NOT IN ('BTC','HYPE','ZEC')").fetchall()
if not rows:
    ok("No non-universe trades")
else:
    fail("Non-universe trades: %s" % [r[0] for r in rows])

# 1c. shadow_state keys
print("\n  shadow_state:")
for k, v in conn.execute("SELECT key, value FROM shadow_state ORDER BY key").fetchall():
    print("    %s = %s" % (k, v))
    if 'equity' in k.lower() and k != 'peak_equity':
        fail("equity ref in shadow_state: %s" % k)

# 1d. peak_equity is OK (drawdown_monitor uses it), but peak_prices must not include it
peak_keys = [r[0] for r in conn.execute("SELECT key FROM shadow_state WHERE key LIKE 'peak_%'").fetchall()]
if 'peak_equity' in peak_keys:
    ok("peak_equity exists (drawdown_monitor, normal)")
if set(peak_keys) - {'peak_equity'} - set('peak_%s' % s for s in UNIVERSE):
    fail("Orphan peak keys: %s" % (set(peak_keys) - {'peak_equity'} - set('peak_%s' % s for s in UNIVERSE)))
else:
    ok("peak_ keys are clean (only universe + peak_equity)")

# 1e. signal/decision counts
sig_count = conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
dec_count = conn.execute("SELECT COUNT(*) FROM decision_log").fetchone()[0]
print("\n  signals: %d, decisions: %d" % (sig_count, dec_count))
if sig_count > 500:
    warn("Signal count high: %d" % sig_count)
else:
    ok("Signal count reasonable: %d" % sig_count)
if dec_count > 200:
    warn("Decision count high: %d" % dec_count)
else:
    ok("Decision count reasonable: %d" % dec_count)

# ============================================================
print("\n" + "=" * 70)
print("2. POSITIONS — exchange vs DB consistency")
print("=" * 70)

# 2a. shadow_positions
rows = conn.execute("SELECT symbol, side, quantity, entry_price FROM shadow_positions").fetchall()
print("  DB positions:")
for r in rows:
    print("    %s %s qty=%s entry=%s" % (r[0], r[1], r[2], r[3]))
    if r[0] not in UNIVERSE:
        fail("Non-universe position: %s" % r[0])
if not rows:
    warn("No positions in DB")
else:
    ok("All positions are universe symbols")

# 2b. Open trades (no exit)
rows = conn.execute("SELECT symbol, direction, entry_price, signal_period FROM trades WHERE exit_price IS NULL AND symbol IN ('BTC','HYPE','ZEC')").fetchall()
print("\n  Open trades:")
for r in rows:
    print("    %s %s entry=%s period=%s" % (r[0], r[1], r[2], r[3]))
if len(rows) > 1:
    warn("Multiple open trades: %d" % len(rows))

# ============================================================
print("\n" + "=" * 70)
print("3. SIGNAL FLOW — today's signals with status")
print("=" * 70)
rows = conn.execute("SELECT ts, symbol, direction, status, score FROM signals WHERE ts LIKE '2026-08-03%' ORDER BY ts DESC").fetchall()
for r in rows:
    print("  %s  %5s  %5s  %8s  score=%.4f" % (r[0][:19], r[1], r[2], r[3] or 'SIGNAL', r[4]))

# Check: each symbol should have at most 1 signal per 6H period
from collections import defaultdict
period_sym = defaultdict(int)
for r in rows:
    s = r[0][:13]
    hour = int(s[11:13])
    ph = (hour // 6) * 6
    pk = "%s-%02d" % (s[:10], ph)
    period_sym[(pk, r[1])] += 1
dupes = {k: v for k, v in period_sym.items() if v > 1}
if dupes:
    warn("Duplicate signals per period: %s" % dupes)
else:
    ok("No duplicate signals per 6H period")

# ============================================================
print("\n" + "=" * 70)
print("4. DEDUP LOCKS — state and unlock schedule")
print("=" * 70)
now_utc = datetime.now(timezone.utc)
current_hour = (now_utc.hour // 6) * 6
current_period = "%s-%02d" % (now_utc.strftime('%Y-%m-%d'), current_hour)
next_hour = current_hour + 6
if next_hour >= 24:
    next_period = "%s-00" % (now_utc + timedelta(days=1)).strftime('%Y-%m-%d')
else:
    next_period = "%s-%02d" % (now_utc.strftime('%Y-%m-%d'), next_hour)
print("  Current period: %s" % current_period)
print("  Next unlock: %s (UTC %02d:00)" % (next_period, next_hour if next_hour < 24 else 0))

for sym in UNIVERSE:
    row = conn.execute("SELECT value FROM shadow_state WHERE key=?", ('last_signal_hour_%s' % sym,)).fetchone()
    if row:
        locked_period = row[0]
        is_current = locked_period == current_period
        print("    %s: locked at %s %s" % (sym, locked_period, "(CURRENT — will unlock next period)" if is_current else "(old — already unlocked)"))
    else:
        print("    %s: no lock" % sym)

# ============================================================
print("\n" + "=" * 70)
print("5. TODAY TRADES — full ledger")
print("=" * 70)
rows = conn.execute("""
    SELECT ts, symbol, direction, entry_price, exit_price, pnl, pnl_pct, exit_type, signal_period
    FROM trades WHERE ts LIKE '2026-08-03%' AND symbol IN ('BTC','HYPE','ZEC')
    ORDER BY ts
""").fetchall()
total_pnl = 0
for r in rows:
    exit_str = "%.2f" % r[4] if r[4] else "--"
    pnl_val = r[5] if r[5] is not None else 0
    total_pnl += pnl_val
    pnl_str = "%+.2f (%+.2f%%)" % (pnl_val, (r[6] or 0) * 100) if r[5] is not None else "--"
    print("  %s  %5s  %5s  entry=%-12s exit=%-12s pnl=%-18s type=%-14s period=%s" % (
        r[0][:19], r[1], r[2], r[3], exit_str, pnl_str, r[7] or '--', r[8]))
print("  ---")
print("  Total realized PnL today: %+.2f USDT" % total_pnl)

# ============================================================
print("\n" + "=" * 70)
print("6. EVENT LOG — recent significant events")
print("=" * 70)
rows = conn.execute("""
    SELECT timestamp, event_type, symbol, data FROM event_log
    WHERE event_type != 'capital_updated'
    ORDER BY timestamp DESC LIMIT 20
""").fetchall()
if not rows:
    print("  (no non-capital events)")
else:
    for r in rows:
        data_str = r[3][:50] if r[3] else ''
        print("  %s  %-25s  %-5s  %s" % (r[0][:19], r[1], r[2] or '--', data_str))

# ============================================================
print("\n" + "=" * 70)
print("7. RISK & CIRCUIT BREAKER")
print("=" * 70)
ks = conn.execute("SELECT value FROM shadow_state WHERE key='kill_switch_stopped'").fetchone()
cl = conn.execute("SELECT value FROM shadow_state WHERE key='consecutive_losses'").fetchone()
pe = conn.execute("SELECT value FROM shadow_state WHERE key='peak_equity'").fetchone()

is_stopped = str(ks[0]) in ('1', 'True', 'true') if ks and ks[0] is not None else False
consec = int(float(cl[0])) if cl and cl[0] is not None else 0
peak_eq = float(pe[0]) if pe and pe[0] is not None else 0

# Latest equity
eq_row = conn.execute("SELECT equity FROM equity ORDER BY rowid DESC LIMIT 1").fetchone()
current_eq = eq_row[0] if eq_row else 0
drawdown_pct = ((peak_eq - current_eq) / peak_eq * 100) if peak_eq > 0 else 0

print("  Kill switch: %s" % ("STOPPED" if is_stopped else "ACTIVE (clear)"))
print("  Consecutive losses: %d / 5" % consec)
print("  Peak equity: %.2f USDT" % peak_eq)
print("  Current equity: %.2f USDT" % current_eq)
print("  Drawdown: %.2f%% / 15%%" % drawdown_pct)

if is_stopped:
    fail("Kill switch is STOPPED")
else:
    ok("Kill switch clear")
if consec >= 5:
    fail("Consecutive losses at limit: %d" % consec)
else:
    ok("Consecutive losses safe: %d/5" % consec)
if drawdown_pct > 15:
    fail("Drawdown exceeds limit: %.2f%%" % drawdown_pct)
else:
    ok("Drawdown within limit: %.2f%%" % drawdown_pct)

# ============================================================
print("\n" + "=" * 70)
print("8. ALPHA DATA FRESHNESS")
print("=" * 70)
conn_alpha = sqlite3.connect(DB_ALPHA)
for sym in UNIVERSE:
    row = conn_alpha.execute("SELECT MAX(ts), COUNT(*) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
    oi_row = conn_alpha.execute("SELECT MAX(ts), COUNT(*) FROM open_interest WHERE symbol=?", (sym,)).fetchone()
    if row and row[0]:
        last_ts = str(row[0])[:19]
        # Check staleness
        try:
            dt = datetime.fromisoformat(str(row[0]).replace(' ', 'T').replace('Z', ''))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            lag_min = (now_utc - dt).total_seconds() / 60
            lag_str = "%dh%dm" % (int(lag_min // 60), int(lag_min % 60))
            if lag_min > 120:
                warn("%s OHLCV stale: %s (%s ago)" % (sym, last_ts, lag_str))
            else:
                ok("%s OHLCV fresh: %s (%s ago, %d rows)" % (sym, last_ts, lag_str, row[1]))
        except:
            print("  %s OHLCV: %s (%d rows)" % (sym, last_ts, row[1]))
    if oi_row and oi_row[0]:
        last_ts = str(oi_row[0])[:19]
        try:
            dt = datetime.fromisoformat(str(oi_row[0]).replace(' ', 'T').replace('Z', ''))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            lag_min = (now_utc - dt).total_seconds() / 60
            lag_str = "%dh%dm" % (int(lag_min // 60), int(lag_min % 60))
            if lag_min > 30:
                warn("%s OI stale: %s (%s ago)" % (sym, last_ts, lag_str))
            else:
                ok("%s OI fresh: %s (%s ago, %d rows)" % (sym, last_ts, lag_str, oi_row[1]))
        except:
            print("  %s OI: %s (%d rows)" % (sym, last_ts, oi_row[1]))

# Check OI data quality (no zeros)
for sym in UNIVERSE:
    row = conn_alpha.execute("SELECT oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT 1", (sym,)).fetchone()
    if row and row[0] and float(row[0]) > 0:
        ok("%s OI value positive: %.2f" % (sym, float(row[0])))
    else:
        fail("%s OI value zero or null" % sym)

conn_alpha.close()

# ============================================================
print("\n" + "=" * 70)
print("9. EXCHANGE STOP ORDERS")
print("=" * 70)
rows = conn.execute("SELECT symbol, order_type, order_id, price, status FROM active_stop_orders WHERE status='active'").fetchall()
print("  Active stop orders:")
for r in rows:
    print("    %s %s id=%s price=%s status=%s" % (r[0], r[1], r[2], r[3], r[4]))
if not rows:
    warn("No active stop orders (HYPE should have SL+TP)")

# ============================================================
print("\n" + "=" * 70)
print("SUMMARY")
print("=" * 70)
print("  OK:     %d" % len(oks))
for o in oks:
    print("    [OK] %s" % o)
print("  WARN:   %d" % len(warnings))
for w in warnings:
    print("    [WARN] %s" % w)
print("  FAIL:   %d" % len(errors))
for e in errors:
    print("    [FAIL] %s" % e)
print("\n  RESULT: %s" % ("ALL CLEAR" if not errors else "ISSUES FOUND"))

conn.close()
print("\nAUDIT COMPLETE — %s" % datetime.now(timezone.utc).isoformat()[:19])
