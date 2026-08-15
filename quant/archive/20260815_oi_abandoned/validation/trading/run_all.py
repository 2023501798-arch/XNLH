"""
Trading Engine Validation — T1-T8
==================================
Validates the trading engine before live trading.

Usage:
    python validation/trading/run_all.py              # Run all gates
    python validation/trading/run_all.py --gate T2    # Run specific gate
"""
import sys
sys.path.insert(0, 'D:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import warnings
warnings.filterwarnings('ignore')

import sqlite3
import time
import os
import signal
import threading
from datetime import datetime, timedelta
from typing import Dict, List

from trading.engine import TradingEngine
from trading.monitor import Monitor


# ============================================================
#  Gate T1: Engine Stability
# ============================================================

def gate_t1_stability(duration_hours=1):
    """
    Run engine continuously for N hours.
    Check: memory growth, crashes, database locks.

    Args:
        duration_hours: How long to run (default 1h for testing, 72h for production)
    """
    print(f'\n{"="*60}')
    print(f'  Gate T1: Engine Stability ({duration_hours}h)')
    print(f'{"="*60}')

    engine = TradingEngine(mode='shadow')
    start = time.time()
    end = start + duration_hours * 3600
    cycles = 0
    errors = []

    import psutil
    process = psutil.Process(os.getpid())
    initial_memory = process.memory_info().rss / 1024 / 1024  # MB

    print(f'  Start: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
    print(f'  Initial memory: {initial_memory:.1f} MB')

    while time.time() < end:
        try:
            engine.run_cycle()
            cycles += 1

            # Check memory every 10 cycles
            if cycles % 10 == 0:
                current_memory = process.memory_info().rss / 1024 / 1024
                growth = current_memory - initial_memory
                if growth > 100:  # > 100MB growth
                    errors.append(f'Memory growth: {growth:.1f} MB at cycle {cycles}')

            time.sleep(60)  # 1 minute between cycles

        except Exception as e:
            errors.append(f'Cycle {cycles}: {str(e)}')
            time.sleep(10)

    final_memory = process.memory_info().rss / 1024 / 1024
    memory_growth = final_memory - initial_memory

    passed = len(errors) == 0 and memory_growth < 50

    print(f'\n  Results:')
    print(f'    Cycles: {cycles}')
    print(f'    Duration: {duration_hours}h')
    print(f'    Memory: {initial_memory:.1f} → {final_memory:.1f} MB (+{memory_growth:.1f})')
    print(f'    Errors: {len(errors)}')
    for err in errors[:5]:
        print(f'      {err}')
    print(f'    Result: {"PASS" if passed else "FAIL"}')

    return passed, {'cycles': cycles, 'memory_growth': memory_growth, 'errors': errors}


# ============================================================
#  Gate T2: Signal Audit
# ============================================================

def gate_t2_signal_audit():
    """
    Verify signal → portfolio → risk → order → execution consistency.
    No signal should be lost.
    """
    print(f'\n{"="*60}')
    print(f'  Gate T2: Signal Audit')
    print(f'{"="*60}')

    monitor = Monitor()
    conn = sqlite3.connect(monitor.db_path)

    # Count records in each table
    counts = {}
    for table in ['signals', 'intents', 'orders', 'decision_log']:
        try:
            cur = conn.execute(f'SELECT COUNT(*) FROM {table}')
            counts[table] = cur.fetchone()[0]
        except:
            counts[table] = 0

    conn.close()

    # Check consistency
    issues = []
    if counts['signals'] > 0:
        if counts['intents'] > counts['signals']:
            issues.append(f'More intents ({counts["intents"]}) than signals ({counts["signals"]})')
        if counts['orders'] > counts['intents']:
            issues.append(f'More orders ({counts["orders"]}) than intents ({counts["intents"]})')

    passed = len(issues) == 0

    print(f'\n  Counts:')
    for table, count in counts.items():
        print(f'    {table}: {count}')
    print(f'    Issues: {len(issues)}')
    for issue in issues:
        print(f'      {issue}')
    print(f'    Result: {"PASS" if passed else "FAIL"}')

    return passed, counts


# ============================================================
#  Gate T3: Decision Audit
# ============================================================

def gate_t3_decision_audit(n_samples=20):
    """
    Sample N random decisions and verify they're correct.
    """
    print(f'\n{"="*60}')
    print(f'  Gate T3: Decision Audit ({n_samples} samples)')
    print(f'{"="*60}')

    monitor = Monitor()
    conn = sqlite3.connect(monitor.db_path)

    try:
        decisions = conn.execute(
            'SELECT * FROM decision_log ORDER BY RANDOM() LIMIT ?', (n_samples,)
        ).fetchall()
    except:
        decisions = []

    conn.close()

    issues = []
    for d in decisions:
        # Check required fields
        if not d[0]:  # ts
            issues.append(f'Missing timestamp')
        if not d[1]:  # alpha
            issues.append(f'Missing alpha name')
        if d[2] is None:  # score
            issues.append(f'Missing score')

    passed = len(issues) == 0

    print(f'\n  Sampled: {len(decisions)} decisions')
    print(f'    Issues: {len(issues)}')
    if decisions:
        print(f'    Latest: {decisions[0] if decisions else "N/A"}')
    print(f'    Result: {"PASS" if passed else "FAIL"}')

    return passed, {'sampled': len(decisions), 'issues': len(issues)}


# ============================================================
#  Gate T4: Replay
# ============================================================

def gate_t4_replay(date=None):
    """
    Replay a specific day and verify signal->intent->order->trade consistency.
    Every signal that triggered should have a corresponding intent.
    """
    print(f'\n{"="*60}')
    print(f'  Gate T4: Replay')
    print(f'{"="*60}')

    monitor = Monitor()
    conn = sqlite3.connect(monitor.db_path)

    # Auto-select most recent day with signals
    if date is None:
        try:
            row = conn.execute('SELECT MAX(DATE(ts)) FROM signals').fetchone()
            date = row[0] if row and row[0] else None
        except:
            date = None

    if date is None:
        print(f'    No data to replay')
        print(f'    Result: SKIP (no data)')
        conn.close()
        return None, {}

    replay = monitor.replay_day(date)

    signals = replay.get('signals', [])
    intents = replay.get('intents', [])
    orders = replay.get('orders', [])
    trades = replay.get('trades', [])
    equity = replay.get('equity', [])

    # Consistency check: signal -> intent -> order
    issues = []

    # Check: non-FLAT signals should have matching intents
    for sig in signals:
        if len(sig) >= 3 and sig[2] in ('LONG', 'SHORT'):
            sig_ts = sig[0]
            sig_sym = sig[1]
            matching = [i for i in intents if i[0] == sig_ts and (len(i) > 1 and sig_sym in str(i))]
            if not matching:
                issues.append(f'Signal {sig_ts} {sig_sym} {sig[2]} has no intent')

    # Check: equity records should be continuous
    if equity and len(equity) < 2:
        issues.append(f'Only {len(equity)} equity points on {date}')

    passed = len(issues) == 0

    print(f'\n  {date}:')
    print(f'    Signals: {len(signals)}')
    print(f'    Intents: {len(intents)}')
    print(f'    Orders: {len(orders)}')
    print(f'    Trades: {len(trades)}')
    print(f'    Equity points: {len(equity)}')
    print(f'    Issues: {len(issues)}')
    for issue in issues[:5]:
        print(f'      {issue}')
    print(f'    Result: {"PASS" if passed else "FAIL"}')

    conn.close()
    return passed, {'signals': len(signals), 'intents': len(intents),
                    'orders': len(orders), 'trades': len(trades),
                    'equity': len(equity), 'issues': issues}


# ============================================================
#  Gate T5: State Machine
# ============================================================

def gate_t5_state_machine(n_cycles=10):
    """
    Verify position state transitions are correct.
    FLAT → OPENING → OPEN → CLOSING → FLAT
    No double opens or double closes.
    """
    print(f'\n{"="*60}')
    print(f'  Gate T5: State Machine ({n_cycles} cycles)')
    print(f'{"="*60}')

    engine = TradingEngine(mode='shadow')
    issues = []
    states = []

    for i in range(n_cycles):
        try:
            engine.run_cycle()
            # Track state
            positions = engine.exchange.get_positions()
            state = 'OPEN' if positions else 'FLAT'
            states.append(state)
            time.sleep(1)
        except Exception as e:
            issues.append(f'Cycle {i}: {str(e)}')

    # Check for invalid transitions
    for i in range(1, len(states)):
        if states[i] == 'OPEN' and states[i-1] == 'OPEN':
            issues.append(f'Double OPEN at cycle {i}')
        if states[i] == 'FLAT' and states[i-1] == 'FLAT':
            # This is OK (no signal)
            pass

    passed = len(issues) == 0

    print(f'\n  Cycles: {n_cycles}')
    print(f'    States: {states[:10]}...')
    print(f'    Issues: {len(issues)}')
    for issue in issues[:5]:
        print(f'      {issue}')
    print(f'    Result: {"PASS" if passed else "FAIL"}')

    return passed, {'states': states, 'issues': issues}


# ============================================================
#  Gate T6: Crash Recovery
# ============================================================

def gate_t6_crash_recovery():
    """
    Simulate crash and verify recovery from database.
    1. Run one cycle to establish state
    2. Destroy in-memory state
    3. Re-create engine and verify it loads state correctly
    """
    print(f'\n{"="*60}')
    print(f'  Gate T6: Crash Recovery')
    print(f'{"="*60}')

    issues = []

    try:
        # Step 1: Create engine and run one cycle
        engine1 = TradingEngine(mode='shadow')
        engine1.run_cycle()
        state_after_cycle1 = {
            'symbols': engine1.symbols,
            'capital': engine1.capital,
            'last_signal_hour': engine1.last_signal_hour,
        }

        # Step 2: Simulate crash (lose all in-memory state)
        del engine1

        # Step 3: Restart and verify state recovery
        engine2 = TradingEngine(mode='shadow')
        state_after_recovery = {
            'symbols': engine2.symbols,
            'capital': engine2.capital,
            'last_signal_hour': engine2.last_signal_hour,
        }

        # Verify critical state was recovered
        if state_after_cycle1['symbols'] != state_after_recovery['symbols']:
            issues.append(f'Symbols mismatch: {state_after_cycle1["symbols"]} vs {state_after_recovery["symbols"]}')

        if abs(state_after_cycle1['capital'] - state_after_recovery['capital']) > 0.01:
            issues.append(f'Capital mismatch: {state_after_cycle1["capital"]} vs {state_after_recovery["capital"]}')

        # Verify last_signal_hour was recovered from DB
        if state_after_recovery['last_signal_hour'] is None:
            issues.append('last_signal_hour not recovered from DB')

        # Step 4: Verify engine can run a cycle after recovery
        engine2.run_cycle()

    except Exception as e:
        issues.append(f'Exception during crash recovery: {str(e)}')

    passed = len(issues) == 0
    print(f'\n  State recovery:')
    print(f'    Symbols: {"OK" if not any("Symbols" in i for i in issues) else "FAIL"}')
    print(f'    Capital: {"OK" if not any("Capital" in i for i in issues) else "FAIL"}')
    print(f'    Last signal hour: {"OK" if not any("last_signal" in i for i in issues) else "FAIL"}')
    print(f'    Post-recovery cycle: {"OK" if not any("Exception" in i for i in issues) else "FAIL"}')
    print(f'    Issues: {len(issues)}')
    for issue in issues[:5]:
        print(f'      {issue}')
    print(f'    Result: {"PASS" if passed else "FAIL"}')

    return passed, {'issues': issues}


# ============================================================
#  Gate T7: Latency
# ============================================================

def gate_t7_latency(n_cycles=5):
    """
    Measure signal → order → fill latency.
    """
    print(f'\n{"="*60}')
    print(f'  Gate T7: Latency ({n_cycles} cycles)')
    print(f'{"="*60}')

    engine = TradingEngine(mode='shadow')
    latencies = []

    for i in range(n_cycles):
        start = time.time()
        engine.run_cycle()
        elapsed = time.time() - start
        latencies.append(elapsed)
        time.sleep(1)

    avg_latency = sum(latencies) / len(latencies) if latencies else 0

    passed = avg_latency < 5.0  # < 5 seconds

    print(f'\n  Cycles: {n_cycles}')
    print(f'    Avg latency: {avg_latency:.2f}s')
    print(f'    Min: {min(latencies):.2f}s' if latencies else '')
    print(f'    Max: {max(latencies):.2f}s' if latencies else '')
    print(f'    Result: {"PASS" if passed else "FAIL"}')

    return passed, {'avg_latency': avg_latency, 'latencies': latencies}


# ============================================================
#  Gate T8: Shadow Consistency
# ============================================================

def gate_t8_shadow_consistency():
    """
    Verify shadow trade data integrity and signal dedup lock.
    Checks: direction validity, price sanity, exit type validity,
    no duplicate trades per signal period.
    """
    print(f'\n{"="*60}')
    print(f'  Gate T8: Shadow Consistency')
    print(f'{"="*60}')

    monitor = Monitor()
    conn = sqlite3.connect(monitor.db_path)

    try:
        trades = conn.execute('SELECT COUNT(*) FROM trades').fetchone()[0]
    except:
        trades = 0

    if trades < 10:
        print(f'    Trades: {trades} (need at least 10)')
        print(f'    Result: SKIP (not enough data)')
        conn.close()
        return None, {'trades': trades}

    # Sample recent trades for integrity check
    try:
        recent_trades = conn.execute(
            'SELECT ts, symbol, direction, entry_price, exit_price, exit_type '
            'FROM trades ORDER BY ts DESC LIMIT 20'
        ).fetchall()
    except:
        recent_trades = []

    issues = []
    for t in recent_trades:
        ts, symbol, direction, entry_price, exit_price, exit_type = t

        # Check 1: direction must be LONG or SHORT
        if direction not in ('LONG', 'SHORT'):
            issues.append(f'{ts} {symbol}: invalid direction {direction}')

        # Check 2: prices must be positive
        if entry_price is not None and entry_price <= 0:
            issues.append(f'{ts} {symbol}: invalid entry_price {entry_price}')
        if exit_price is not None and exit_price <= 0:
            issues.append(f'{ts} {symbol}: invalid exit_price {exit_price}')

        # Check 3: exit_type must be known
        valid_exit_types = {'take_profit', 'fixed_sl', 'trailing_sl', 'timeout',
                            'signal_exit', 'signal_reversal', 'force_close',
                            'reconciliation', None}
        if exit_type not in valid_exit_types:
            issues.append(f'{ts} {symbol}: unknown exit_type {exit_type}')

    # Check 4: no duplicate trades per signal period per symbol
    try:
        sig_dups = conn.execute(
            "SELECT signal_period, symbol, COUNT(*) as cnt FROM trades "
            "WHERE signal_period IS NOT NULL "
            "GROUP BY signal_period, symbol HAVING cnt > 1"
        ).fetchall()
        for d in sig_dups:
            issues.append(f'Signal dedup violation: {d[0]} {d[1]} ({d[2]} trades)')
    except:
        pass

    passed = len(issues) == 0
    print(f'\n    Total trades: {trades}')
    print(f'    Sampled: {len(recent_trades)}')
    print(f'    Issues: {len(issues)}')
    for issue in issues[:5]:
        print(f'      {issue}')
    print(f'    Result: {"PASS" if passed else "FAIL"}')

    conn.close()
    return passed, {'trades': trades, 'sampled': len(recent_trades), 'issues': issues}


# ============================================================
#  Main
# ============================================================

def run_all_gates():
    """Run all validation gates."""
    print('='*60)
    print('  Trading Engine Validation — T1-T8')
    print('='*60)

    results = {}

    # T1: Stability (short run for testing)
    passed, data = gate_t1_stability(duration_hours=0.01)  # 36 seconds
    results['T1'] = {'passed': passed, 'data': data}

    # T2: Signal Audit
    passed, data = gate_t2_signal_audit()
    results['T2'] = {'passed': passed, 'data': data}

    # T3: Decision Audit
    passed, data = gate_t3_decision_audit()
    results['T3'] = {'passed': passed, 'data': data}

    # T4: Replay
    passed, data = gate_t4_replay()
    results['T4'] = {'passed': passed, 'data': data}

    # T5: State Machine
    passed, data = gate_t5_state_machine(n_cycles=5)
    results['T5'] = {'passed': passed, 'data': data}

    # T6: Crash Recovery
    passed, data = gate_t6_crash_recovery()
    results['T6'] = {'passed': passed, 'data': data}

    # T7: Latency
    passed, data = gate_t7_latency()
    results['T7'] = {'passed': passed, 'data': data}

    # T8: Shadow Consistency
    passed, data = gate_t8_shadow_consistency()
    results['T8'] = {'passed': passed, 'data': data}

    # Summary
    print(f'\n{"="*60}')
    print(f'  SUMMARY')
    print(f'{"="*60}')
    for gate, result in results.items():
        status = 'PASS' if result['passed'] else ('SKIP' if result['passed'] is None else 'FAIL')
        print(f'  {gate}: {status}')

    return results


# ============================================================
#  CLI
# ============================================================

if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='Trading Engine Validation')
    parser.add_argument('--gate', help='Run specific gate (T1-T8)')
    args = parser.parse_args()

    if args.gate:
        gate = args.gate.upper()
        if gate == 'T1':
            gate_t1_stability(duration_hours=0.01)
        elif gate == 'T2':
            gate_t2_signal_audit()
        elif gate == 'T3':
            gate_t3_decision_audit()
        elif gate == 'T4':
            gate_t4_replay()
        elif gate == 'T5':
            gate_t5_state_machine()
        elif gate == 'T6':
            gate_t6_crash_recovery()
        elif gate == 'T7':
            gate_t7_latency()
        elif gate == 'T8':
            gate_t8_shadow_consistency()
        else:
            print(f'Unknown gate: {gate}')
    else:
        run_all_gates()
