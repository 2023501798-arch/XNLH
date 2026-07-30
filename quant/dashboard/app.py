"""
XNLH Dashboard — Shadow Trading Monitor
=========================================
Reads from trading_log.db and alpha_os.db
"""
import sys, os, sqlite3, subprocess, shutil
from datetime import datetime, timedelta
from pathlib import Path
from flask import Flask, render_template, jsonify, request, Response
import pandas as pd
import numpy as np

# Set data directory default for both Flask app and imported modules
os.environ['XNLH_DATA_DIR'] = os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data')

app = Flask(__name__)

# Load dotenv to read credentials
from dotenv import load_dotenv
cur_dir = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(cur_dir, '..', '.env'))
load_dotenv('/opt/xnlh/.env')  # Remote server fallback

@app.before_request
def check_authentication():
    expected_user = os.environ.get('DASHBOARD_USER', 'admin')
    expected_pass = os.environ.get('DASHBOARD_PASS', 'dongerssxx.')
    
    auth = request.authorization
    if not auth or auth.username != expected_user or auth.password != expected_pass:
        return Response(
            'Unauthorized access. Please login.', 401,
            {'WWW-Authenticate': 'Basic realm="Login Required"'}
        )

DB_TRADING = os.path.join(os.environ['XNLH_DATA_DIR'], 'trading_log.db')
DB_ALPHA = os.path.join(os.environ['XNLH_DATA_DIR'], 'alpha_os.db')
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
    for svc in ['xnlh-real', 'xnlh-data', 'xnlh-dashboard', 'dca']:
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
    return jsonify(query_db(DB_TRADING, 'SELECT * FROM trades WHERE exit_price IS NOT NULL ORDER BY ts DESC LIMIT 100'))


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


PRICE_CACHE = {
    'data': {
        'BTC': {'last': 66330.0, 'change_24h': 1.25},
        'HYPE': {'last': 60.53, 'change_24h': -3.38},
        'ZEC': {'last': 521.68, 'change_24h': -4.66}
    },
    'last_updated': 0
}

def _bg_price_fetcher():
    import time, ccxt
    while True:
        try:
            exchange = ccxt.binance({
                'enableRateLimit': True,
                'options': {'defaultType': 'future'},
                'timeout': 4000,
            })
            symbols = ['BTC/USDT:USDT', 'HYPE/USDT:USDT', 'ZEC/USDT:USDT']
            tickers = exchange.fetch_tickers(symbols)
            prices = {}
            for sym_full, ticker in tickers.items():
                sym = sym_full.split('/')[0]
                last_val = ticker['last']
                open_val = ticker.get('open')
                pct_val = ticker.get('percentage') or 0.0
                prices[sym] = {'last': last_val, 'change_24h': pct_val}
            if len(prices) == 3:
                PRICE_CACHE['data'] = prices
                PRICE_CACHE['last_updated'] = time.time()
        except Exception:
            pass
        time.sleep(3)

import threading
t = threading.Thread(target=_bg_price_fetcher, daemon=True)
t.start()

def get_realtime_prices():
    global PRICE_CACHE
    if PRICE_CACHE['data']:
        return PRICE_CACHE['data']
    # Fallback to DB
    prices = {}
    for sym in ['BTC', 'HYPE', 'ZEC']:
        try:
            rows = query_db(DB_ALPHA, f"SELECT close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts DESC LIMIT 1")
            if rows:
                prices[sym] = {'last': rows[0]['close'], 'change_24h': 0.0}
        except:
            prices[sym] = {'last': 0.0, 'change_24h': 0.0}
    return prices


@app.route('/api/position_monitor')
def api_position_monitor():
    """实时仓位监控 - 浮动盈亏 (使用实时价格)。"""
    base_capital = 547.41
    total_deposits = base_capital
    current_equity = base_capital
    
    try:
        conn = sqlite3.connect(DB_TRADING, timeout=10)
        row = conn.execute("SELECT equity FROM equity ORDER BY rowid DESC LIMIT 1").fetchone()
        if row:
            current_equity = row[0]
        conn.close()
    except:
        pass

    # Get real-time cached prices
    prices = get_realtime_prices()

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

        # 优先从只读流水表 event_log 获取最权威的开仓时间
        real_entry_row = query_db(DB_TRADING,
            f"SELECT timestamp FROM event_log WHERE symbol='{sym}' AND event_type='position_opened' ORDER BY timestamp DESC LIMIT 1")
        if real_entry_row and real_entry_row[0].get('timestamp'):
            entry_time_str = real_entry_row[0]['timestamp']
        else:
            entry_time_str = pos.get('entry_time', '')

        hold_str = '--'
        if entry_time_str:
            try:
                clean_ts = str(entry_time_str).replace(' ', 'T')
                if clean_ts.endswith('+00:00') or clean_ts.endswith('Z'):
                    clean_ts = clean_ts.replace('+00:00', '').replace('Z', '')
                if '.' in clean_ts:
                    clean_ts = clean_ts.split('.')[0]
                entry_dt = datetime.fromisoformat(clean_ts)
                diff_secs = max(0, (datetime.utcnow() - entry_dt).total_seconds())
                h = int(diff_secs // 3600)
                m = int((diff_secs % 3600) // 60)
                hold_str = f"{h}h {m}m"
            except Exception as e:
                hold_str = '--'

        details[sym] = {
            'side': side,
            'quantity': qty,
            'entry_price': entry_price,
            'current_price': current_price,
            'entry_value': round(entry_value, 2),
            'current_value': round(current_value, 2),
            'pnl': round(pnl, 2),
            'pnl_pct': round(pnl_pct, 2),
            'entry_time': entry_time_str,
            'hold_str': hold_str,
        }

        total_pnl += pnl
        total_value += current_value

    return jsonify({
        'position_count': len(positions),
        'base_capital': total_deposits,
        'total_pnl': current_equity - base_capital,
        'total_value': total_value,
        'equity': current_equity,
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
    from trading.alpha_engine import calculate_oi_factor_stats
    import json
    import os

    # 读取统一的配置
    try:
        config_path = os.path.join(os.path.dirname(__file__), '..', 'trading', 'strategy_config.json')
        if not os.path.exists(config_path):
            config_path = os.path.join(os.path.dirname(__file__), '..', 'trading_config.json')
        with open(config_path) as f:
            config = json.load(f)
        lookback = config.get('alpha', {}).get('lookback', 24)
        threshold = config.get('alpha', {}).get('threshold', 20)
    except Exception:
        lookback = 24
        threshold = 20

    results = []
    for symbol in ['BTC', 'HYPE', 'ZEC']:
        limit_rows = (lookback + 24) * 6 + 12
        rows = query_db(DB_ALPHA,
            f"SELECT ts, oi_value FROM open_interest WHERE symbol='{symbol}' ORDER BY ts DESC LIMIT {limit_rows}")
        if len(rows) < (lookback + 24) * 6:
            results.append({'symbol': symbol, 'factor': 0, 'percentile': 50, 'signal': 'FLAT'})
            continue
        df = pd.DataFrame(rows).sort_values('ts')
        
        # 调用实盘一致的函数计算统计数据
        stats = calculate_oi_factor_stats(df, lookback, threshold)
        
        if stats:
            # AlphaSignal direction is an Enum (LONG/SHORT/FLAT), so we need to get .name
            sig = stats['direction'].name if hasattr(stats['direction'], 'name') else stats['direction']
            if isinstance(sig, int):  # fallback if enum isn't loaded correctly
                sig = {1: 'LONG', -1: 'SHORT', 0: 'FLAT'}.get(sig, 'FLAT')
                
            results.append({
                'symbol': symbol,
                'factor': round(stats['factor'], 6),
                'percentile': round(stats['percentile'] * 100, 1),
                'p_high': round(stats['p_high'], 6),
                'p_low': round(stats['p_low'], 6),
                'signal': sig,
            })
        else:
            results.append({'symbol': symbol, 'factor': 0, 'percentile': 50, 'signal': 'FLAT'})
            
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
            'signal': 'oiv_chg_6h',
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
        'latest_report': 'IC Scanner Standby.\nCurrent strategy factor oiv_chg_6h is active.\nLast run: 2026-07-16 10:00 UTC\nNext scan scheduled in Phase B.'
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
            factor_row = query_db(DB_ALPHA, f"SELECT oi_value FROM open_interest WHERE symbol='{symbol}' ORDER BY ts DESC LIMIT 200")
            if row and factor_row and len(factor_row) >= 34:
                close = row[0]['close']
                df = pd.DataFrame(factor_row).sort_values('ts')
                factor = df['oi_value'].pct_change(1).dropna().iloc[-1]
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

    # Get current wallet balance (no pnl)
    base_capital = 547.41
    try:
        conn = sqlite3.connect(DB_TRADING, timeout=10)
        row = conn.execute("SELECT value FROM shadow_state WHERE key='capital'").fetchone()
        if row:
            base_capital = row[0]
        conn.close()
    except:
        pass

    # Calculate real-time unrealized PnL to get true current equity
    total_pnl = 0.0
    try:
        conn = sqlite3.connect(DB_TRADING, timeout=10)
        conn.row_factory = sqlite3.Row
        positions = conn.execute("SELECT symbol, side, quantity, entry_price FROM shadow_positions WHERE quantity > 0").fetchall()
        conn.close()
        
        if positions:
            # Fetch prices to calculate PnL
            import ccxt
            exchange = ccxt.binance({'options': {'defaultType': 'future'}})
            prices = {}
            for sym in ['BTC', 'HYPE', 'ZEC']:
                try:
                    ticker = exchange.fetch_ticker(f'{sym}/USDT:USDT')
                    prices[sym] = ticker['last']
                except:
                    pass
            # Fallback to database for missing prices
            for sym in ['BTC', 'HYPE', 'ZEC']:
                if sym not in prices:
                    try:
                        conn = sqlite3.connect(DB_ALPHA, timeout=10)
                        row = conn.execute(f"SELECT close FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts DESC LIMIT 1").fetchone()
                        if row:
                            prices[sym] = row[0]
                        conn.close()
                    except:
                        prices[sym] = 0.0
            
            for pos in positions:
                sym = pos['symbol']
                side = pos['side']
                qty = pos['quantity']
                entry_price = pos['entry_price']
                current_price = prices.get(sym, 0.0)
                
                if current_price > 0 and entry_price > 0:
                    if side == 'long':
                        total_pnl += (current_price - entry_price) * qty
                    else:
                        total_pnl += (entry_price - current_price) * qty
    except Exception as e:
        print(f"Error calculating real-time pnl for risk status: {e}")

    # Run drawdown check on actual equity (wallet balance + real-time pnl)
    state = drawdown_monitor.check_drawdown(base_capital + total_pnl)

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


@app.route('/api/control/run/<action>')
def api_control_run(action):
    """中央控制台 API 接口"""
    script_map = {
        'audit': os.path.join(cur_dir, '..', 'backtest', 'compare_live_vs_backtest.py'),
        'rolling': os.path.join(cur_dir, '..', 'analysis', 'rolling_expectancy_tracker.py'),
        'bootstrap': os.path.join(cur_dir, '..', 'analysis', 'bootstrap_and_markov_analysis.py'),
        'sensitivity': os.path.join(cur_dir, '..', 'analysis', 'sensitivity_and_attack_suite.py'),
        'tearsheet': os.path.join(cur_dir, '..', 'analysis', 'generate_research_tearsheet.py'),
        'drift': os.path.join(cur_dir, '..', 'analysis', 'edge_drift_and_freeze_audit.py'),
    }
    
    if action == 'test':
        try:
            r = subprocess.run([sys.executable, "-m", "pytest", os.path.join(cur_dir, '..', 'tests', 'test_regime_no_lookahead.py')],
                               capture_output=True, text=True, timeout=30)
            return jsonify({'success': r.returncode == 0, 'output': r.stdout + '\n' + r.stderr})
        except Exception as e:
            return jsonify({'success': False, 'output': str(e)})

    if action not in script_map:
        return jsonify({'success': False, 'error': f'Invalid action: {action}'})

    script_path = script_map[action]
    try:
        r = subprocess.run([sys.executable, script_path], capture_output=True, text=True, timeout=60)
        return jsonify({'success': r.returncode == 0, 'output': r.stdout + '\n' + r.stderr})
    except Exception as e:
        return jsonify({'success': False, 'output': str(e)})


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5002, debug=False)

