"""
Signal History — Store and query historical signals
=====================================================
Reads from OB monitor and pump monitor logs.
Stores structured signal data in SQLite for dashboard queries.
"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, json, re
from datetime import datetime
from pathlib import Path

DB_PATH = '/opt/xnlh/data/signal_history.db'
OB_SIGNALS = '/opt/xnlh/data/ob_signals.log'
PUMP_ALERTS = '/opt/xnlh/data/pump_alerts.log'

SCHEMA = """
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    source TEXT NOT NULL,
    symbol TEXT,
    signal_type TEXT,
    value REAL,
    extra TEXT
);
CREATE INDEX IF NOT EXISTS idx_sig_ts ON signals(timestamp);
CREATE INDEX IF NOT EXISTS idx_sig_source ON signals(source);
CREATE INDEX IF NOT EXISTS idx_sig_symbol ON signals(symbol);
"""


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SCHEMA)
    conn.close()


def parse_ob_signals(log_path):
    """Parse OB monitor log into structured signals."""
    signals = []
    try:
        with open(log_path, 'r') as f:
            lines = f.readlines()
    except:
        return signals

    current_ts = None
    for line in lines:
        line = line.strip()
        if line.startswith('[') and 'Scanned' in line:
            # Extract timestamp
            match = re.search(r'\[(.*?)\]', line)
            if match:
                current_ts = match.group(1)
        elif 'SIGNAL:' in line and current_ts:
            # Parse: SIGNAL: BTC IMBALANCE_LONG imb=+0.528 mom=+0.123 price=62761.3
            parts = line.split()
            if len(parts) >= 4:
                symbol = parts[1]
                signal_type = parts[2]
                imb = float(parts[3].split('=')[1]) if '=' in parts[3] else 0
                signals.append({
                    'timestamp': current_ts,
                    'source': 'ob_monitor',
                    'symbol': symbol,
                    'signal_type': signal_type,
                    'value': imb,
                    'extra': line,
                })
    return signals


def parse_pump_alerts(log_path):
    """Parse pump alerts into structured signals."""
    signals = []
    try:
        with open(log_path, 'r') as f:
            lines = f.readlines()
    except:
        return signals

    current_ts = None
    for line in lines:
        line = line.strip()
        if line.startswith('['):
            match = re.search(r'\[(.*?)\]', line)
            if match:
                current_ts = match.group(1)
        elif current_ts and ('NEW' in line or 'UPD' in line or 'OFF' in line):
            parts = line.split()
            if len(parts) >= 3:
                action = parts[0]
                symbol = parts[1]
                ret_val = 0
                if '%' in line:
                    match = re.search(r'\+?(-?[\d.]+)%', line)
                    if match:
                        ret_val = float(match.group(1))
                signals.append({
                    'timestamp': current_ts,
                    'source': 'pump_monitor',
                    'symbol': symbol,
                    'signal_type': action,
                    'value': ret_val,
                    'extra': line,
                })
    return signals


def update_history():
    """Parse logs and insert new signals into DB."""
    init_db()
    conn = sqlite3.connect(DB_PATH)

    # Get latest timestamp in DB
    cur = conn.execute("SELECT MAX(timestamp) FROM signals")
    max_ts = cur.fetchone()[0]
    if max_ts is None:
        max_ts = '2000-01-01'

    # Parse OB signals
    ob_signals = parse_ob_signals(OB_SIGNALS)
    new_ob = [s for s in ob_signals if s['timestamp'] > max_ts]

    # Parse pump signals
    pump_signals = parse_pump_alerts(PUMP_ALERTS)
    new_pump = [s for s in pump_signals if s['timestamp'] > max_ts]

    all_new = new_ob + new_pump

    if all_new:
        conn.executemany(
            "INSERT INTO signals (timestamp, source, symbol, signal_type, value, extra) VALUES (?,?,?,?,?,?)",
            [(s['timestamp'], s['source'], s['symbol'], s['signal_type'], s['value'], s['extra']) for s in all_new]
        )
        conn.commit()

    conn.close()
    return len(all_new)


def query_signals(source=None, symbol=None, limit=100):
    """Query signal history."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    query = "SELECT * FROM signals WHERE 1=1"
    params = []
    if source:
        query += " AND source=?"
        params.append(source)
    if symbol:
        query += " AND symbol=?"
        params.append(symbol)
    query += " ORDER BY timestamp DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_summary():
    """Get signal summary stats."""
    conn = sqlite3.connect(DB_PATH)
    stats = {}
    for source in ['ob_monitor', 'pump_monitor']:
        cur = conn.execute(
            "SELECT COUNT(*), MIN(timestamp), MAX(timestamp) FROM signals WHERE source=?",
            (source,)
        )
        row = cur.fetchone()
        stats[source] = {
            'count': row[0] or 0,
            'first': row[1],
            'last': row[2],
        }
    conn.close()
    return stats


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--update', action='store_true')
    parser.add_argument('--query', nargs='?', const='all')
    parser.add_argument('--source', default=None)
    parser.add_argument('--limit', type=int, default=20)
    args = parser.parse_args()

    if args.update:
        n = update_history()
        print(f'Updated: {n} new signals')
    elif args.query is not None:
        signals = query_signals(source=args.source, limit=args.limit)
        for s in signals:
            print(f'  {s["timestamp"][:19]} {s["source"]:<12} {s["symbol"] or "":<10} {s["signal_type"]:<10} {s["value"]:+.4f}')
    else:
        stats = get_summary()
        for src, info in stats.items():
            print(f'{src}: {info["count"]} signals, {info["first"]} -> {info["last"]}')
