"""
XNLH Dashboard — Shadow Trading Monitor
=========================================
Reads from trading_log.db and alpha_os.db
"""
import os, sqlite3, subprocess
from datetime import datetime
from pathlib import Path
from flask import Flask, render_template, jsonify

app = Flask(__name__)

DB_TRADING = '/opt/xnlh/data/trading_log.db'
DB_ALPHA = '/opt/xnlh/data/alpha_os.db'


def query_db(db_path, sql, params=()):
    try:
        conn = sqlite3.connect(db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, params).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception as e:
        return [{'error': str(e)}]


def get_service_status(name):
    try:
        r = subprocess.run(['systemctl', 'is-active', name],
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip()
    except:
        return 'unknown'


@app.route('/')
def index():
    return render_template('trading.html')


@app.route('/api/overview')
def api_overview():
    services = []
    for svc in ['xnlh-shadow', 'xnlh-data', 'xnlh-dashboard', 'dca']:
        services.append({'name': svc, 'status': get_service_status(f'{svc}.service')})

    dbs = []
    for name, path in [('trading_log', DB_TRADING), ('alpha_os', DB_ALPHA)]:
        p = Path(path)
        dbs.append({'name': name, 'size_mb': round(p.stat().st_size / 1024 / 1024, 1) if p.exists() else 0})

    equity = query_db(DB_TRADING, 'SELECT * FROM equity ORDER BY ts DESC LIMIT 1')
    positions = query_db(DB_TRADING, 'SELECT COUNT(*) as cnt FROM shadow_positions')

    return jsonify({
        'services': services,
        'databases': dbs,
        'equity': equity[0] if equity else None,
        'open_positions': positions[0]['cnt'] if positions else 0,
        'timestamp': datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC'),
    })


@app.route('/api/signals')
def api_signals():
    return jsonify(query_db(DB_TRADING, 'SELECT * FROM signals ORDER BY ts DESC LIMIT 100'))


@app.route('/api/orders')
def api_orders():
    return jsonify(query_db(DB_TRADING, 'SELECT * FROM orders ORDER BY ts DESC LIMIT 100'))


@app.route('/api/trades')
def api_trades():
    return jsonify(query_db(DB_TRADING, 'SELECT * FROM trades ORDER BY ts DESC LIMIT 100'))


@app.route('/api/equity')
def api_equity():
    return jsonify(query_db(DB_TRADING, 'SELECT * FROM equity ORDER BY ts ASC'))


@app.route('/api/decisions')
def api_decisions():
    return jsonify(query_db(DB_TRADING, 'SELECT * FROM decision_log ORDER BY ts DESC LIMIT 100'))


@app.route('/api/positions')
def api_positions():
    return jsonify(query_db(DB_TRADING, 'SELECT * FROM shadow_positions'))


@app.route('/api/intents')
def api_intents():
    return jsonify(query_db(DB_TRADING, 'SELECT * FROM intents ORDER BY ts DESC LIMIT 100'))


@app.route('/api/data_status')
def api_data_status():
    oi = query_db(DB_ALPHA, 'SELECT symbol, COUNT(*) as cnt, MAX(ts) as last_ts FROM open_interest GROUP BY symbol')
    ohlcv = query_db(DB_ALPHA, 'SELECT symbol, COUNT(*) as cnt, MAX(ts) as last_ts FROM ohlcv_1h GROUP BY symbol')
    return jsonify({'open_interest': oi, 'ohlcv_1h': ohlcv})


@app.route('/api/position_monitor')
def api_position_monitor():
    """实时仓位监控 - 浮动盈亏 (使用实时价格)。"""
    import ccxt

    # Get base capital from shadow_state
    base_capital =500
    try:
        conn = sqlite3.connect(DB_TRADING, timeout=10)
        row = conn.execute("SELECT value FROM shadow_state WHERE key='capital'").fetchone()
        if row:
            base_capital = row[0]
        conn.close()
    except:
        pass

    # Get current positions
    positions = query_db(DB_TRADING,
        "SELECT symbol, side, quantity, entry_price, entry_time FROM shadow_positions WHERE quantity > 0")

    if not positions:
        return jsonify({'position_count': 0, 'total_pnl': 0, 'total_value': base_capital, 'base_capital': base_capital, 'details': {}})

    # Get real-time prices from Binance
    prices = {}
    try:
        exchange = ccxt.binance({
            'enableRateLimit': True,
            'options': {'defaultType': 'future'},
        })
        for sym in ['BTC', 'HYPE', 'ZEC']:
            try:
                ticker = exchange.fetch_ticker(f'{sym}/USDT:USDT')
                prices[sym] = ticker['last']
            except:
                pass
    except:
        # Fallback to database prices
        for sym in ['BTC', 'HYPE', 'ZEC']:
            rows = query_db(DB_ALPHA,
                f"SELECT close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts DESC LIMIT 1")
            if rows and 'close' in rows[0]:
                prices[sym] = rows[0]['close']

    # Calculate PnL
    details = {}
    total_pnl = 0
    total_value = 0

    for pos in positions:
        sym = pos['symbol']
        side = pos['side']
        qty = pos['quantity']
        entry_price = pos['entry_price']
        current_price = prices.get(sym, 0)

        if current_price == 0:
            continue

        if side == 'long':
            pnl = (current_price - entry_price) * qty
            pnl_pct = (current_price / entry_price - 1) * 100
        else:
            pnl = (entry_price - current_price) * qty
            pnl_pct = (1 - current_price / entry_price) * 100

        entry_value = entry_price * qty
        current_value = current_price * qty

        details[sym] = {
            'side': side,
            'quantity': qty,
            'entry_price': entry_price,
            'current_price': current_price,
            'entry_value': round(entry_value, 2),
            'current_value': round(current_value, 2),
            'pnl': round(pnl, 2),
            'pnl_pct': round(pnl_pct, 2),
            'entry_time': pos.get('entry_time', ''),
        }

        total_pnl += pnl
        total_value += current_value

    return jsonify({
        'position_count': len(positions),
        'base_capital': base_capital,
        'total_pnl': round(total_pnl, 2),
        'total_value': round(total_value, 2),
        'equity': round(base_capital + total_pnl, 2),
        'details': details,
    })


@app.route('/api/order_execution')
def api_order_execution():
    """订单执行监控 - 挂单状态。"""
    rows = query_db(DB_TRADING,
        "SELECT ts, order_id, symbol, direction, order_type, quantity, filled_price, status FROM orders ORDER BY ts DESC LIMIT 20")

    if not rows:
        return jsonify({'order_count': 0, 'pending': 0, 'rejected': 0, 'filled': 0, 'details': []})

    pending = sum(1 for r in rows if r.get('status') == 'pending')
    rejected = sum(1 for r in rows if r.get('status') == 'rejected')
    filled = sum(1 for r in rows if r.get('status') == 'filled')

    return jsonify({
        'order_count': len(rows),
        'pending': pending,
        'rejected': rejected,
        'filled': filled,
        'details': rows,
    })


@app.route('/api/health')
def api_health():
    """系统健康状态。"""
    import sys
    sys.path.insert(0, '/opt/xnlh')
    from trading.monitors import AlphaHealthCenter

    health = AlphaHealthCenter()
    return jsonify(health.get_system_health())


@app.route('/api/factors')
def api_factors():
    """Current factor values and percentiles."""
    import pandas as pd
    import numpy as np
    results = []
    for symbol in ['BTC', 'HYPE', 'ZEC']:
        rows = query_db(DB_ALPHA,
            f"SELECT ts, oi_value FROM open_interest WHERE symbol='{symbol}' ORDER BY ts DESC LIMIT 192")
        if len(rows) < 192:
            results.append({'symbol': symbol, 'factor': 0, 'percentile': 50, 'signal': 'FLAT'})
            continue
        df = pd.DataFrame(rows).sort_values('ts')
        factor = df['oi_value'].pct_change(24).dropna()
        if len(factor) < 168:
            results.append({'symbol': symbol, 'factor': 0, 'percentile': 50, 'signal': 'FLAT'})
            continue
        current = factor.iloc[-1]
        window = factor.iloc[-168:]
        pct = float((window < current).mean())
        p_high = float(np.percentile(window, 80))
        p_low = float(np.percentile(window, 20))
        if current >= p_high:
            signal = 'LONG'
        elif current <= p_low:
            signal = 'SHORT'
        else:
            signal = 'FLAT'
        results.append({
            'symbol': symbol,
            'factor': round(current, 6),
            'percentile': round(pct * 100, 1),
            'p_high': round(p_high, 6),
            'p_low': round(p_low, 6),
            'signal': signal,
        })
    return jsonify(results)


@app.route('/api/system')
def api_system():
    import shutil
    total, used, free = shutil.disk_usage('/')
    return jsonify({
        'disk_total_gb': round(total / 1024**3, 1),
        'disk_used_gb': round(used / 1024**3, 1),
        'disk_pct': round(used / total * 100, 1),
    })


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5002, debug=False)
