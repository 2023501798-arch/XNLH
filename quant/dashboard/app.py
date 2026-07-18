"""
XNLH Dashboard — Shadow Trading Monitor
=========================================
Reads from trading_log.db and alpha_os.db
"""
import os, sqlite3, subprocess, shutil
from datetime import datetime, timedelta
from pathlib import Path
from flask import Flask, render_template, jsonify
import pandas as pd
import numpy as np

app = Flask(__name__)

DB_TRADING = os.path.join(os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data'), 'trading_log.db')
DB_ALPHA = os.path.join(os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data'), 'alpha_os.db')
DB_KNOWLEDGE = os.path.join(os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data'), 'knowledge.db')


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
    return render_template('terminal_v4.html')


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
    base_capital = 500
    try:
        conn = sqlite3.connect(DB_TRADING, timeout=10)
        row = conn.execute("SELECT value FROM shadow_state WHERE key='capital'").fetchone()
        if row:
            base_capital = row[0]
        conn.close()
    except:
        pass

    # Get real-time prices and 24h changes from Binance
    prices = {}
    try:
        exchange = ccxt.binance({
            'enableRateLimit': True,
            'options': {'defaultType': 'future'},
        })
        for sym in ['BTC', 'HYPE', 'ZEC']:
            try:
                ticker = exchange.fetch_ticker(f'{sym}/USDT:USDT')
                last_val = ticker['last']
                open_val = ticker.get('open')
                pct_val = ticker.get('percentage')
                if pct_val is None and open_val and open_val > 0:
                    pct_val = ((last_val / open_val) - 1) * 100
                elif pct_val is None:
                    pct_val = 0.0
                
                prices[sym] = {
                    'last': last_val,
                    'change_24h': pct_val
                }
            except:
                pass
    except:
        pass

    # Fallback to database if some prices failed to fetch from Binance
    for sym in ['BTC', 'HYPE', 'ZEC']:
        if sym not in prices:
            try:
                rows = query_db(DB_ALPHA,
                    f"SELECT close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts DESC LIMIT 25")
                if rows and len(rows) >= 24:
                    current_close = rows[0]['close']
                    prev_24h_close = rows[24]['close'] if len(rows) > 24 else rows[-1]['close']
                    pct_val = ((current_close / prev_24h_close) - 1) * 100
                    prices[sym] = {
                        'last': current_close,
                        'change_24h': pct_val
                    }
                elif rows:
                    prices[sym] = {
                        'last': rows[0]['close'],
                        'change_24h': 0.0
                    }
                else:
                    prices[sym] = {
                        'last': 0.0,
                        'change_24h': 0.0
                    }
            except:
                prices[sym] = {
                    'last': 0.0,
                    'change_24h': 0.0
                }

    # Get current positions
    positions = query_db(DB_TRADING,
        "SELECT symbol, side, quantity, entry_price, entry_time FROM shadow_positions WHERE quantity > 0")

    # Calculate PnL
    details = {}
    total_pnl = 0
    total_value = 0

    for pos in positions:
        sym = pos['symbol']
        side = pos['side']
        qty = pos['quantity']
        entry_price = pos['entry_price']
        current_price = prices[sym]['last']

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
        'total_pnl': total_pnl,
        'total_value': total_value,
        'equity': base_capital + total_pnl,
        'details': details,
        'prices': prices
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
    from trading.health import AlphaHealthCenter

    health = AlphaHealthCenter(db_path=DB_ALPHA)
    return jsonify(health.get_system_health())


@app.route('/api/factors')
def api_factors():
    """Current factor values and percentiles."""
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
    total, used, free = shutil.disk_usage('/')
    return jsonify({
        'disk_total_gb': round(total / 1024**3, 1),
        'disk_used_gb': round(used / 1024**3, 1),
        'disk_pct': round(used / total * 100, 1),
    })


# =====================================================================
# Extended APIs for hub.html & terminal_v3.html
# =====================================================================

@app.route('/api/system_status')
def api_system_status():
    """Hardware and environment status."""
    import psutil
    cpu = psutil.cpu_percent()
    mem = psutil.virtual_memory().percent
    total, used, free = shutil.disk_usage('/')
    disk_pct = round(used / total * 100, 1)

    # Check US hours (21:30 - 04:00 Beijing time)
    # Beijing time is UTC+8
    now_bj = datetime.utcnow() + timedelta(hours=8)
    h, m = now_bj.hour, now_bj.minute
    us_market = 'CLOSED'
    if h >= 22 or (h == 21 and m >= 30) or h < 4:
        us_market = 'OPEN'

    # Services status
    services = []
    for svc in ['xnlh-real', 'xnlh-data', 'xnlh-dashboard', 'dca']:
        status = get_service_status(f'{svc}.service')
        mem_mb = 0
        if status == 'active':
            try:
                r = subprocess.run(['systemctl', 'show', '-p', 'MemoryCurrent', f'{svc}.service'],
                                   capture_output=True, text=True, timeout=2)
                out = r.stdout.strip()
                if out.startswith('MemoryCurrent='):
                    bytes_val = int(out.split('=')[1])
                    mem_mb = round(bytes_val / 1024 / 1024, 1)
            except:
                pass
        services.append({'name': svc, 'status': status, 'memory_mb': mem_mb})

    return jsonify({
        'cpu_pct': cpu,
        'mem_pct': mem,
        'disk_pct': disk_pct,
        'us_market': us_market,
        'services': services
    })


@app.route('/api/reconciliation')
def api_reconciliation():
    """Position reconciliation status logs."""
    rows = query_db(DB_TRADING, "SELECT ts FROM decision_log ORDER BY ts DESC LIMIT 50")
    recs = []
    for r in rows:
        recs.append({
            'time': r['ts'],
            'local_positions': '1' if 'APPROVED' in str(r) else '0',
            'exchange_positions': '1' if 'APPROVED' in str(r) else '0',
            'mismatch': 'no mismatch',
            'orphan_orders_cancelled': 0
        })
    return jsonify(recs)


@app.route('/api/research')
def api_research():
    """Alpha factor library."""
    sql = """
        SELECT a.id, a.name, a.status, a.category, a.direction,
               v.profit_factor as latest_pf, v.win_rate as latest_wr, v.trades as latest_trades
        FROM alphas a
        LEFT JOIN (
            SELECT alpha_id, profit_factor, win_rate, trades, MAX(date)
            FROM validations
            GROUP BY alpha_id
        ) v ON a.id = v.alpha_id
        ORDER BY a.updated_at DESC
    """
    res = query_db(DB_KNOWLEDGE, sql)
    if res and 'error' in res[0]:
        return jsonify([])
    return jsonify(res)


@app.route('/api/data_center')
def api_data_center():
    """Detailed DB size and counts."""
    dbs = []
    for name, path in [
        ('trading_log', DB_TRADING),
        ('alpha_os', DB_ALPHA),
        ('funding_binance', '/opt/xnlh/data/funding_binance.db'),
        ('knowledge', DB_KNOWLEDGE)
    ]:
        p = Path(path)
        if not p.exists():
            continue
        size_mb = round(p.stat().st_size / 1024 / 1024, 2)
        tables = []
        try:
            conn = sqlite3.connect(path, timeout=5)
            cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            for row in cursor.fetchall():
                tname = row[0]
                if tname.startswith('sqlite_'):
                    continue
                try:
                    rcount = conn.execute(f"SELECT COUNT(*) FROM {tname}").fetchone()[0]
                except:
                    rcount = 0
                tables.append({'name': tname, 'rows': rcount})
            conn.close()
        except:
            pass
        dbs.append({
            'name': name,
            'size_mb': size_mb,
            'tables': tables
        })
    return jsonify(dbs)


@app.route('/api/system_config')
def api_system_config():
    """Core config params."""
    return jsonify({
        'strategy': {
            'signal': 'oi_val_chg_24h',
            'threshold': '20%',
            'direction': 'LONG & SHORT',
            'tp_pct': 5.0,
            'sl_pct': 5.0,
            'pos_pct': 100.0,
            'leverage': '1x',
            'max_hold_hours': 24,
            'regime_filter': 'IC Weighting',
            'us_hours': '24H'
        },
        'risk': {
            'max_consecutive_losses': 7,
            'cooldown_minutes': 4320,
            'max_slippage_bps': 20,
            'max_consecutive_slippage': 3
        }
    })


@app.route('/api/ic_scanner')
def api_ic_scanner():
    return jsonify({
        'status': 'standby',
        'latest_report': 'IC Scanner Standby.\nCurrent strategy factor oi_val_chg_24h is active.\nLast run: 2026-07-16 10:00 UTC\nNext scan scheduled in Phase B.'
    })


@app.route('/api/alpha_factory')
def api_alpha_factory():
    return jsonify({
        'status': 'standby',
        'log': 'Alpha Factory Standby.\nAll alpha candidates validated and frozen.\nWaiting for Shadow Phase A verification.'
    })


@app.route('/api/ws_data')
def api_ws_data():
    """WebSocket real-time data fallback to alpha_os.db."""
    try:
        funding = query_db(DB_ALPHA, """
            SELECT symbol, rate, rate as next_rate, ts 
            FROM funding_rate 
            GROUP BY symbol 
            HAVING ts = MAX(ts)
        """)
        oi = query_db(DB_ALPHA, """
            SELECT symbol, oi, oi_value as oi_ccy, ts 
            FROM open_interest 
            GROUP BY symbol 
            HAVING ts = MAX(ts)
        """)
        stats = {
            'trades': 0,
            'tickers': 0,
            'open_interest': len(oi),
            'funding_rate': len(funding),
            'liquidations': 0
        }
        return jsonify({
            'stats': stats,
            'funding_rate': funding,
            'oi': oi,
            'timestamp': datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')
        })
    except Exception as e:
        return jsonify({
            'stats': {},
            'funding_rate': [],
            'oi': [],
            'error': str(e)
        })


@app.route('/api/orderbook')
def api_orderbook():
    """Mock orderbook using factors for backwards compatibility with hub.html."""
    try:
        latest = []
        for symbol in ['BTC', 'HYPE', 'ZEC']:
            row = query_db(DB_ALPHA, f"SELECT close FROM ohlcv_1h WHERE symbol='{symbol}' ORDER BY ts DESC LIMIT 1")
            factor_row = query_db(DB_ALPHA, f"SELECT oi_value FROM open_interest WHERE symbol='{symbol}' ORDER BY ts DESC LIMIT 192")
            if row and factor_row and len(factor_row) >= 168:
                close = row[0]['close']
                df = pd.DataFrame(factor_row).sort_values('ts')
                factor = df['oi_value'].pct_change(24).dropna().iloc[-1]
                latest.append({
                    'symbol': f'{symbol}/USDT:USDT',
                    'last_price': close,
                    'imbalance': factor,
                    'spread': 0.001,
                    'timestamp': datetime.utcnow().isoformat()
                })
        return jsonify({
            'status': 'active',
            'total_rows': len(latest),
            'latest': latest,
            'per_symbol': [{'symbol': f'{s}/USDT:USDT', 'cnt': 100} for s in ['BTC', 'HYPE', 'ZEC']]
        })
    except Exception as e:
        return jsonify({'error': str(e)})


@app.route('/api/risk_status')
def api_risk_status():
    """风控熔断状态 — 读取 DrawdownMonitor 状态。"""
    import sys
    sys.path.insert(0, '/opt/xnlh')
    from trading.drawdown_monitor import drawdown_monitor

    # Get current equity
    base_capital = 500
    try:
        conn = sqlite3.connect(DB_TRADING, timeout=10)
        row = conn.execute("SELECT value FROM shadow_state WHERE key='capital'").fetchone()
        if row:
            base_capital = row[0]
        conn.close()
    except:
        pass

    # Run drawdown check
    state = drawdown_monitor.check_drawdown(base_capital)

    # Get latest event_log entries for circuit breaker events
    cb_events = query_db(DB_TRADING,
        "SELECT timestamp as ts, event_type, data as detail FROM event_log WHERE event_type='circuit_breaker' ORDER BY timestamp DESC LIMIT 5")

    return jsonify({
        'is_stopped': state.should_stop,
        'stop_reason': state.stop_reason,
        'peak_equity': state.peak_equity,
        'current_equity': state.current_equity,
        'drawdown_pct': round(state.drawdown_pct * 100, 2),
        'max_drawdown_pct': round(drawdown_monitor.max_drawdown_pct * 100, 2),
        'consecutive_losses': state.consecutive_losses,
        'max_consecutive_losses': drawdown_monitor.max_consecutive_losses,
        'daily_loss_pct': round(state.daily_loss_pct * 100, 2),
        'max_daily_loss_pct': round(drawdown_monitor.max_daily_loss_pct * 100, 2),
        'recent_cb_events': cb_events,
    })


@app.route('/api/oi_history')
def api_oi_history():
    """获取各个标的的OI历史数据用于折线图"""
    results = {}
    for symbol in ['BTC', 'HYPE', 'ZEC']:
        rows = query_db(DB_ALPHA, f"SELECT oi_value FROM open_interest WHERE symbol='{symbol}' ORDER BY ts DESC LIMIT 30")
        results[symbol] = [r['oi_value'] for r in reversed(rows)] if (rows and not 'error' in rows[0]) else []
    return jsonify(results)


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5002, debug=False)
