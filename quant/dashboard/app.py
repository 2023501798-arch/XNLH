"""
XNLH Dashboard — Shadow Trading Monitor
=========================================
Reads from trading_log.db and alpha_os.db
"""
import sys, os, sqlite3, subprocess, shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from flask import Flask, render_template, jsonify, request, Response
import pandas as pd
import numpy as np

# Set data directory default for both Flask app and imported modules
os.environ['XNLH_DATA_DIR'] = os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data')
# Add project root to sys.path so trading modules are importable
_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

# Symbol universe from central config (single source of truth)
from trading.strategy_config import UNIVERSE, SYMBOL_CONFIG

app = Flask(__name__)

# Load dotenv to read credentials
from dotenv import load_dotenv
cur_dir = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(cur_dir, '..', '.env'))
load_dotenv('/opt/xnlh/.env')  # Remote server fallback

@app.before_request
def check_authentication():
    # P0-14: 移除硬编码默认密码 — 必须通过环境变量配置凭据
    expected_user = os.environ.get('DASHBOARD_USER')
    expected_pass = os.environ.get('DASHBOARD_PASS')
    
    if not expected_user or not expected_pass:
        return Response(
            'Dashboard credentials not configured. Set DASHBOARD_USER and DASHBOARD_PASS environment variables.', 503,
            {'Content-Type': 'text/plain'}
        )
    
    auth = request.authorization
    if not auth or auth.username != expected_user or auth.password != expected_pass:
        return Response(
            'Unauthorized access. Please login.', 401,
            {'WWW-Authenticate': 'Basic realm="Login Required"'}
        )

DB_TRADING = os.path.join(os.environ['XNLH_DATA_DIR'], 'trading_log.db')
DB_ALPHA = os.path.join(os.environ['XNLH_DATA_DIR'], 'alpha_os.db')
DB_KNOWLEDGE = os.path.join(os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data'), 'knowledge.db')

# 实盘起始资金 — 2026-08-02 正式上线时的账户余额
INITIAL_CAPITAL = 547.4


def query_db(db_path, sql, params=()):
    try:
        conn = sqlite3.connect(db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, params).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception as e:
        return [{'error': str(e)}]


def _normalize_ts_to_utc(ts_str):
    """P0-20: 将各种格式的时间戳统一归一化为 UTC datetime。
    
    处理以下格式:
    - '2026-08-02T08:00:02.708744'       (CST 本地时间，无时区后缀 — 旧引擎写入)
    - '2026-08-02T06:00:00+00:00'        (UTC ISO 带时区 — 新引擎写入)
    - '2026-08-02 07:48:00'              (空格分隔，CST 本地时间)
    - '2026-08-02T12:00:08.953885+00:00' (UTC ISO 带微秒和时区)
    """
    if not ts_str:
        return None
    s = str(ts_str).strip().replace(' ', 'T')
    # Remove trailing 'Z' (treat as UTC)
    if s.endswith('Z'):
        s = s[:-1]
    # Check if timezone info is present
    has_tz = '+' in s[10:] or s.endswith('+00:00')
    try:
        if has_tz:
            dt = datetime.fromisoformat(s)
            return dt.astimezone(timezone.utc)
        else:
            # No timezone — assume CST (UTC+8), convert to UTC
            dt = datetime.fromisoformat(s)
            from datetime import timedelta as _td
            dt = dt.replace(tzinfo=timezone(_td(hours=8)))
            return dt.astimezone(timezone.utc)
    except Exception:
        return None


def _get_signals_deduped():
    """获取去重+归一化的信号列表。
    
    规则:
    1. 所有时间戳归一化为 UTC
    2. 同一 (6H周期, symbol) 只保留最新一条 (不论 direction)
    3. 按归一化时间戳 DESC 排序
    """
    rows = query_db(DB_TRADING, 'SELECT rowid, ts, symbol, direction, score, confidence, reason, alpha_name, status FROM signals ORDER BY rowid DESC LIMIT 500')
    if not rows or 'error' in rows[0]:
        return []
    
    seen = set()
    result = []
    for r in rows:
        dt = _normalize_ts_to_utc(r.get('ts'))
        if dt is None:
            continue
        # Compute 6H period key (UTC)
        period_hour = (dt.hour // 6) * 6
        period_key = f"{dt.strftime('%Y-%m-%d')}-{period_hour:02d}"
        # 每个 symbol 每 6H 只保留一条 (不管是 FLAT 还是 LONG/SHORT)
        dedup_key = (period_key, r['symbol'])
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        # Add normalized fields for frontend
        r['display_ts'] = dt.strftime('%H:%M:%S')
        r['display_date'] = dt.strftime('%m-%d')
        r['utc_ts'] = dt.isoformat()
        # 确保 status 有值
        if not r.get('status'):
            r['status'] = 'SIGNAL'
        result.append(r)
    
    # Sort by utc_ts DESC
    result.sort(key=lambda x: x['utc_ts'], reverse=True)
    return result


def get_service_status(name):
    try:
        r = subprocess.run(['systemctl', 'is-active', name],
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip()
    except:
        return 'unknown'


def _get_base_capital():
    """实盘基础资金 — 固定为 INITIAL_CAPITAL (547.4)。
    这是 2026-08-02 实盘上线时的起始金额，所有 PnL 和回撤都以此为基准。"""
    return INITIAL_CAPITAL


@app.route('/')
def index():
    return render_template('terminal_v5.html')


@app.route('/api/overview')
def api_overview():
    services = []
    for svc in ['xnlh-real', 'xnlh-data', 'xnlh-dashboard', 'oi-monitor.timer', 'dca']:
        services.append({'name': svc, 'status': get_service_status(f'{svc}.service') if svc != 'oi-monitor.timer' else get_service_status(svc)})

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
        'timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
    })


@app.route('/api/signals')
def api_signals():
    # P0-20: Normalize timestamps to UTC + deduplicate same-period signals + sort chronologically
    return jsonify(_get_signals_deduped())


@app.route('/api/orders')
def api_orders():
    return jsonify(query_db(DB_TRADING, 'SELECT * FROM orders ORDER BY ts DESC LIMIT 100'))


@app.route('/api/trades')
def api_trades():
    # P0-21: Filter out reconciliation entries, incomplete trades, and non-universe symbols
    universe_list = ','.join(repr(s) for s in UNIVERSE)
    return jsonify(query_db(DB_TRADING, f"""
        SELECT * FROM trades 
        WHERE exit_price IS NOT NULL 
          AND pnl IS NOT NULL
          AND trade_id NOT LIKE 'RECON_%'
          AND symbol IN ({universe_list})
        ORDER BY rowid DESC LIMIT 100
    """))


@app.route('/api/equity')
def api_equity():
    # P0-22: Use rowid ordering — ts column has mixed timezone formats causing string sort issues
    # V5: Support ?limit=N to reduce payload for dashboard charts
    # V16: Fix chart reversed — SQL subquery ORDER BY rowid ASC references subquery's own rowid
    #      (assigned in DESC order from inner query), not the original table's rowid.
    #      Fix: fetch DESC (newest first), then reverse in Python to get oldest-first for chart.
    limit = request.args.get('limit', 2000, type=int)
    limit = max(1, min(limit, 2000))  # Clamp to safe range
    rows = query_db(DB_TRADING, f'SELECT * FROM equity ORDER BY rowid DESC LIMIT {limit}')
    rows.reverse()  # oldest first → left side of chart
    return jsonify(rows)


@app.route('/api/decisions')
def api_decisions():
    # 只返回有实际下单的决策 (PASS + 有对应 order)
    # 不再每 10s 刷一条 — decision_log 只在实际下单时写入
    return jsonify(query_db(DB_TRADING, 'SELECT * FROM decision_log ORDER BY ts DESC LIMIT 50'))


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
    'data': {},  # P3-3: 移除硬编码假价格，空字典初始化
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
            symbols = [f'{s}/USDT:USDT' for s in UNIVERSE]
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
_price_thread_started = False

def _ensure_price_thread():
    """D-4: 懒加载背景价格线程，不在 import 时启动。"""
    global _price_thread_started
    if not _price_thread_started:
        _price_thread_started = True
        t = threading.Thread(target=_bg_price_fetcher, daemon=True)
        t.start()

def get_realtime_prices():
    global PRICE_CACHE
    _ensure_price_thread()  # D-4: 首次调用时启动背景线程
    if PRICE_CACHE['data']:
        return PRICE_CACHE['data']
    # P3-3: 缓存为空时从数据库获取最新价格，不再用硬编码假价格
    prices = {}
    for sym in UNIVERSE:
        try:
            rows = query_db(DB_ALPHA, "SELECT close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 1", params=(sym,))
            if rows:
                prices[sym] = {'last': rows[0]['close'], 'change_24h': 0.0}
        except:
            prices[sym] = {'last': 0.0, 'change_24h': 0.0}
    return prices


@app.route('/api/position_monitor')
def api_position_monitor():
    """实时仓位监控 - 浮动盈亏 (使用实时价格)。"""
    base_capital = _get_base_capital()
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

    # Query active_stop_orders for TP/SL prices (one query for all symbols)
    stop_orders = query_db(DB_TRADING,
        "SELECT symbol, order_type, price FROM active_stop_orders")
    stop_map = {}
    for so in (stop_orders or []):
        sym = so.get('symbol')
        if not sym:
            continue
        if sym not in stop_map:
            stop_map[sym] = {}
        if so.get('order_type') == 'tp':
            stop_map[sym]['tp_price'] = so.get('price', 0)
        elif so.get('order_type') == 'sl':
            stop_map[sym]['sl_price'] = so.get('price', 0)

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
            "SELECT timestamp FROM event_log WHERE symbol=? AND event_type='position_opened' ORDER BY timestamp DESC LIMIT 1",
            params=(sym,))
        if real_entry_row and real_entry_row[0].get('timestamp'):
            entry_time_str = real_entry_row[0]['timestamp']
        else:
            entry_time_str = pos.get('entry_time', '')

        # P0-26: Use timezone-aware UTC comparison for hold time calculation
        hold_str = '--'
        if entry_time_str:
            entry_dt = _normalize_ts_to_utc(entry_time_str)
            if entry_dt:
                diff_secs = max(0, (datetime.now(timezone.utc) - entry_dt).total_seconds())
                h = int(diff_secs // 3600)
                m = int((diff_secs % 3600) // 60)
                hold_str = f"{h}h {m}m"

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
            'tp_price': stop_map.get(sym, {}).get('tp_price', 0),
            'sl_price': stop_map.get(sym, {}).get('sl_price', 0),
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


@app.route('/api/trade_stats')
def api_trade_stats():
    """聚合交易统计 — 用于 V5 面板 Stats Bar。"""
    try:
        # 全量已平仓交易统计
        universe_list = ','.join(repr(s) for s in UNIVERSE)
        rows = query_db(DB_TRADING, f"""
            SELECT 
                COUNT(*) as total_trades,
                SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as wins,
                SUM(CASE WHEN pnl <= 0 THEN 1 ELSE 0 END) as losses,
                COALESCE(SUM(pnl), 0) as realized_pnl,
                COALESCE(AVG(CASE WHEN pnl > 0 THEN pnl END), 0) as avg_win,
                COALESCE(AVG(CASE WHEN pnl <= 0 THEN pnl END), 0) as avg_loss
            FROM trades 
            WHERE exit_price IS NOT NULL 
              AND pnl IS NOT NULL
              AND trade_id NOT LIKE 'RECON_%'
              AND symbol IN ({universe_list})
        """)
        
        if not rows or 'error' in rows[0]:
            return jsonify({
                'total_trades': 0, 'wins': 0, 'losses': 0,
                'realized_pnl': 0, 'today_pnl': 0,
                'avg_win': 0, 'avg_loss': 0,
                'since_date': '08-02',
            })
        
        r = rows[0]
        total = r.get('total_trades', 0) or 0
        wins = r.get('wins', 0) or 0
        losses = r.get('losses', 0) or 0
        
        # 今日已实现 PnL (UTC 日期)
        today_rows = query_db(DB_TRADING, f"""
            SELECT COALESCE(SUM(pnl), 0) as today_pnl
            FROM trades
            WHERE exit_price IS NOT NULL
              AND pnl IS NOT NULL
              AND trade_id NOT LIKE 'RECON_%'
              AND symbol IN ({universe_list})
              AND DATE(exit_time) = DATE('now')
        """)
        today_pnl = today_rows[0].get('today_pnl', 0) if today_rows and 'error' not in today_rows[0] else 0
        
        return jsonify({
            'total_trades': total,
            'wins': wins,
            'losses': losses,
            'realized_pnl': round(r.get('realized_pnl', 0), 2),
            'today_pnl': round(today_pnl, 2),
            'avg_win': round(r.get('avg_win', 0), 2),
            'avg_loss': round(r.get('avg_loss', 0), 2),
            'since_date': '08-02',
        })
    except Exception as e:
        return jsonify({
            'error': str(e),
            'total_trades': 0, 'wins': 0, 'losses': 0,
            'realized_pnl': 0, 'today_pnl': 0,
            'avg_win': 0, 'avg_loss': 0,
            'since_date': '08-02',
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
    """Current factor values and percentiles using the shared build_signal.

    Must mirror alpha_engine.py exactly: same data window, same build_signal
    call, same unclosed-bar removal logic. Otherwise the dashboard shows
    different signals than the live engine.
    """
    import sys
    sys.path.insert(0, '/opt/xnlh')
    from trading.signal_builder import build_signal
    import sqlite3
    import pandas as pd
    from datetime import datetime, timezone

    results = []
    lookback = 24
    threshold = 20

    try:
        conn = sqlite3.connect(DB_ALPHA, timeout=10)
        # Use explicit UTC timestamp — SQLite datetime('now') format may not
        # match the ISO 'T'-separated timestamps stored in the database.
        cutoff = (datetime.now(timezone.utc) - pd.Timedelta(days=15)).isoformat()
        ohlcv_raw = pd.read_sql_query("SELECT * FROM ohlcv_1h WHERE ts >= ?", conn, params=(cutoff,))
        oi_raw = pd.read_sql_query("SELECT * FROM open_interest WHERE ts >= ?", conn, params=(cutoff,))
        conn.close()

        now_utc = datetime.now(timezone.utc)
        current_6h_start = now_utc.replace(hour=(now_utc.hour // 6) * 6, minute=0, second=0, microsecond=0)

        for symbol in UNIVERSE:
            d6 = build_signal(symbol, ohlcv_raw, oi_raw, lookback, threshold)
            if d6 is not None and not d6.empty:
                # Remove unclosed bar — same as alpha_engine._compute_signal
                if len(d6) >= 2 and d6.index[-1] >= current_6h_start:
                    d6 = d6.iloc[:-1]

                if d6.empty:
                    results.append({'symbol': symbol, 'factor': 0, 'percentile': 50, 'p_high': 0, 'p_low': 0, 'signal': 'FLAT'})
                    continue

                latest = d6.iloc[-1]
                sig_val = int(latest['signal'])
                sig_name = 'LONG' if sig_val == 1 else ('SHORT' if sig_val == -1 else 'FLAT')
                factor_val = float(latest['chg'])
                ph_val = float(latest['ph'])
                pl_val = float(latest['pl'])

                # 计算分位数
                window = d6['chg'].iloc[-lookback:]
                percentile = float((window < factor_val).mean()) * 100

                results.append({
                    'symbol': symbol,
                    'factor': round(factor_val, 6),
                    'percentile': round(percentile, 1),
                    'p_high': round(ph_val, 6),
                    'p_low': round(pl_val, 6),
                    'signal': sig_name,
                    'bar': str(d6.index[-1]),
                })
            else:
                results.append({'symbol': symbol, 'factor': 0, 'percentile': 50, 'p_high': 0, 'p_low': 0, 'signal': 'FLAT'})
    except Exception as e:
        print(f"Error in api_factors: {e}")
        for symbol in UNIVERSE:
            results.append({'symbol': symbol, 'factor': 0, 'percentile': 50, 'p_high': 0, 'p_low': 0, 'signal': 'FLAT'})

    return jsonify(results)


@app.route('/api/oi_sparklines')
@app.route('/api/oi_history')
def api_oi_history():
    """30-hour Open Interest trends for HYPE, ZEC, ETH."""
    results = {}
    for sym in UNIVERSE:
        rows = query_db(DB_ALPHA, "SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT 30", params=(sym,))
        if rows:
            rows.reverse()
            values = [r['oi_value'] for r in rows if r.get('oi_value') is not None]
            results[sym] = values
        else:
            results[sym] = []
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
    now_bj = datetime.now(timezone.utc) + timedelta(hours=8)
    h, m = now_bj.hour, now_bj.minute
    us_market = 'CLOSED'
    if h >= 22 or (h == 21 and m >= 30) or h < 4:
        us_market = 'OPEN'

    # Services status
    services = []
    for svc in ['xnlh-real', 'xnlh-data', 'xnlh-dashboard', 'oi-monitor.timer', 'dca']:
        status = get_service_status(f'{svc}.service') if svc != 'oi-monitor.timer' else get_service_status(svc)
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
    """P3-2: Position reconciliation — 不再凭空编造，从实际数据查询。"""
    try:
        # 查询交易记录中的最新持仓状态
        rows = query_db(DB_TRADING, """
            SELECT symbol, direction, entry_price, exit_price, pnl, exit_type,
                   entry_time, exit_time
            FROM trades ORDER BY ts DESC LIMIT 20
        """)
        recs = []
        for r in rows:
            is_open = not r.get('exit_time')
            recs.append({
                'time': r.get('entry_time', ''),
                'symbol': r.get('symbol', ''),
                'direction': r.get('direction', ''),
                'entry_price': r.get('entry_price', 0),
                'exit_price': r.get('exit_price', ''),
                'pnl': r.get('pnl', ''),
                'status': 'OPEN' if is_open else 'CLOSED',
                'exit_type': r.get('exit_type', ''),
            })
        return jsonify(recs)
    except Exception as e:
        return jsonify({'error': str(e)})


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
    """D-3: 从 strategy_config.py 和 drawdown_monitor.py 读取实际配置，不再硬编码。"""
    try:
        sys.path.insert(0, '/opt/xnlh')
        from trading.strategy_config import CURRENT_VERSION
        from trading.drawdown_monitor import drawdown_monitor

        strat = CURRENT_VERSION
        rp = strat.risk_params
        ap = strat.allocation_params

        return jsonify({
            'strategy': {
                'signal': strat.factor,
                'threshold': f"{strat.factor_params.get('threshold', '--')}%",
                'direction': 'LONG & SHORT',
                'tp_pct': round(rp.get('take_profit', 0) * 100, 1),
                'sl_pct': round(rp.get('fixed_sl', 0) * 100, 1),
                'trailing_pct': round(rp.get('trailing_sl', 0) * 100, 1),
                'pos_pct': 100.0,
                'leverage': '1x',
                'max_hold_hours': rp.get('max_hold_hours', 24),
                'regime_filter': ap.get('mode', 'IC Weighting'),
                'us_hours': '24H',
                'version': strat.version,
                'universe': ', '.join(strat.universe),
            },
            'risk': {
                'max_consecutive_losses': drawdown_monitor.max_consecutive_losses,
                'cooldown_minutes': drawdown_monitor.cooldown_hours * 60,
                'max_drawdown_pct': round(drawdown_monitor.max_drawdown_pct * 100, 1),
                'max_daily_loss_pct': round(drawdown_monitor.max_daily_loss_pct * 100, 1),
            }
        })
    except Exception as e:
        return jsonify({'error': str(e)})


@app.route('/api/ic_scanner')
def api_ic_scanner():
    """D-6: 从 health API 获取实际 IC 状态，不再返回静态假文本。"""
    try:
        sys.path.insert(0, '/opt/xnlh')
        from trading.health import AlphaHealthCenter
        health = AlphaHealthCenter(db_path=DB_ALPHA)
        sh = health.get_system_health()
        alpha_details = sh.get('details', {}).get('alpha', {}).get('details', {})

        lines = []
        for sym in UNIVERSE:
            ad = alpha_details.get(sym, {})
            ic7 = ad.get('ic_7d', 'N/A')
            ic30 = ad.get('ic_30d', 'N/A')
            p7 = ad.get('p_7d', 'N/A')
            p30 = ad.get('p_30d', 'N/A')
            status = ad.get('status', 'UNKNOWN')
            lines.append(f"[{sym}] 7D IC={ic7} (p={p7})  30D IC={ic30} (p={p30})  Status={status}")

        return jsonify({
            'status': sh.get('status', 'unknown'),
            'latest_report': '\n'.join(lines) if lines else 'No IC data available.',
        })
    except Exception as e:
        return jsonify({'status': 'error', 'latest_report': f'Error: {e}'})


@app.route('/api/alpha_factory')
def api_alpha_factory():
    """D-6: 从实际数据查询当前策略状态，不再返回静态假文本。"""
    try:
        sys.path.insert(0, '/opt/xnlh')
        from trading.strategy_config import CURRENT_VERSION

        strat = CURRENT_VERSION
        rp = strat.risk_params

        # 查询最近交易统计
        trades = query_db(DB_TRADING,
            "SELECT COUNT(*) as cnt, "
            "SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as wins, "
            "COALESCE(SUM(pnl), 0) as total_pnl "
            "FROM trades WHERE exit_price IS NOT NULL")

        cnt = trades[0]['cnt'] if trades else 0
        wins = trades[0]['wins'] if trades else 0
        total_pnl = trades[0]['total_pnl'] if trades else 0
        win_rate = round(wins / cnt * 100, 1) if cnt > 0 else 0

        report = (
            f"Strategy: {strat.factor} (v{strat.version})\n"
            f"Universe: {', '.join(strat.universe)}\n"
            f"TP={rp.get('take_profit', 0)*100:.1f}%  SL={rp.get('fixed_sl', 0)*100:.1f}%  "
            f"Trail={rp.get('trailing_sl', 0)*100:.1f}%\n"
            f"Closed Trades: {cnt}  Wins: {wins}  Win Rate: {win_rate}%\n"
            f"Total PnL: ${total_pnl:.2f}\n"
            f"Status: {'ACTIVE' if cnt > 0 else 'STANDBY'}"
        )

        return jsonify({
            'status': 'active' if cnt > 0 else 'standby',
            'log': report,
        })
    except Exception as e:
        return jsonify({'status': 'error', 'log': f'Error: {e}'})


@app.route('/api/ws_data')
def api_ws_data():
    """WebSocket real-time data fallback to alpha_os.db."""
    try:
        # P0-23: Fix SQL — 'oi' column doesn't exist, use 'oi_value'
        funding = query_db(DB_ALPHA, """
            SELECT symbol, rate, rate as next_rate, ts 
            FROM funding_rate 
            GROUP BY symbol 
            HAVING ts = MAX(ts)
        """)
        oi = query_db(DB_ALPHA, """
            SELECT symbol, oi_value, oi_value as oi_ccy, ts 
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
            'timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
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
    """P3-4: 修复 SQL 错误 — SELECT ts 列以支持 sort_values。"""
    try:
        latest = []
        for symbol in UNIVERSE:
            row = query_db(DB_ALPHA, "SELECT close, ts FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 1", params=(symbol,))
            # P3-4: SELECT ts 列，使后续 sort_values('ts') 不报 KeyError
            factor_row = query_db(DB_ALPHA, "SELECT oi_value, ts FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT 200", params=(symbol,))
            if row and factor_row and len(factor_row) >= 34:
                close = row[0]['close']
                df = pd.DataFrame(factor_row).sort_values('ts')
                factor = df['oi_value'].pct_change(1).dropna().iloc[-1]
                latest.append({
                    'symbol': f'{symbol}/USDT:USDT',
                    'last_price': close,
                    'imbalance': factor,
                    'spread': 0.001,
                    'timestamp': datetime.now(timezone.utc).isoformat()
                })
        return jsonify({
            'status': 'active',
            'total_rows': len(latest),
            'latest': latest,
            'per_symbol': [{'symbol': f'{s}/USDT:USDT', 'cnt': 100} for s in UNIVERSE]
        })
    except Exception as e:
        return jsonify({'error': str(e)})


@app.route('/api/risk_status')
def api_risk_status():
    """风控熔断状态 — 读取 DrawdownMonitor 状态。"""
    import sys
    sys.path.insert(0, '/opt/xnlh')
    from trading.drawdown_monitor import drawdown_monitor

    # 实盘基础资金固定为 INITIAL_CAPITAL (547.4)
    base_capital = _get_base_capital()

    # 从 equity 表读取最新权益（包含已实现 + 未实现盈亏，由引擎每次循环更新）
    current_equity = base_capital
    try:
        conn = sqlite3.connect(DB_TRADING, timeout=10)
        row = conn.execute("SELECT equity FROM equity ORDER BY rowid DESC LIMIT 1").fetchone()
        if row:
            current_equity = row[0]
        conn.close()
    except:
        pass
    
    # 实盘回撤：以 INITIAL_CAPITAL (547.4) 为基准计算
    # 如果当前权益低于起始资金，显示回撤；如果高于起始资金，回撤为 0
    display_peak = max(INITIAL_CAPITAL, current_equity)
    drawdown_pct = (display_peak - current_equity) / display_peak if display_peak > 0 else 0
    daily_loss_pct = 0.0  # 从 daily_report 获取更准确

    # 构造只读 state 对象用于展示
    from collections import namedtuple
    DrawdownStateView = namedtuple('DrawdownStateView', ['peak_equity', 'current_equity', 'drawdown_pct', 'daily_loss_pct'])
    state = DrawdownStateView(
        peak_equity=display_peak,
        current_equity=current_equity,
        drawdown_pct=drawdown_pct,
        daily_loss_pct=daily_loss_pct
    )

    # Get latest event_log entries for circuit breaker events
    cb_events = query_db(DB_TRADING,
        "SELECT timestamp as ts, event_type, data as detail FROM event_log WHERE event_type='circuit_breaker' ORDER BY timestamp DESC LIMIT 5")

    return jsonify({
        'is_stopped': drawdown_monitor.is_stopped,  # P3-2: 不再硬编码 False
        'stop_reason': drawdown_monitor.stop_reason or '',
        'peak_equity': state.peak_equity,
        'current_equity': state.current_equity,
        'drawdown_pct': round(state.drawdown_pct * 100, 2),
        'max_drawdown_pct': round(drawdown_monitor.max_drawdown_pct * 100, 2),
        'consecutive_losses': drawdown_monitor.consecutive_losses,  # P3-2: 不再硬编码 0
        'max_consecutive_losses': drawdown_monitor.max_consecutive_losses,
        'daily_loss_pct': round(state.daily_loss_pct * 100, 2),
        'max_daily_loss_pct': round(drawdown_monitor.max_daily_loss_pct * 100, 2),
        'recent_cb_events': cb_events,
    })


@app.route('/api/regime_gate')
def api_regime_gate():
    """Regime Gate 状态 — IC + OI 活跃度门控"""
    try:
        sys.path.insert(0, '/opt/xnlh')
        from trading.regime_gate import regime_gate
        status = regime_gate.get_status()
        result = {}
        for sym, s in status.items():
            act = s.get('activity')
            ic = s.get('ic_7d')
            ic_smooth = s.get('ic_smooth')
            result[sym] = {
                'state': s.get('state', 'UNKNOWN'),
                'activity_pct': round(act * 100, 3) if act else None,
                'ic_7d': round(ic, 4) if ic else None,
                'ic_smooth': round(ic_smooth, 4) if ic_smooth else None,
                'first_pass_ts': s.get('first_pass_ts'),
                'last_check_ts': s.get('last_check_ts'),
            }
        tradeable = [s for s in status if status[s]['state'] == 'ACTIVE']
        return jsonify({
            'symbols': result,
            'tradeable': tradeable,
            'all_dormant': len(tradeable) == 0,
            'thresholds': {
                'activity': '1.452% (P30)',
                'ic': 0.10,
                'observation_hours': 0,
            }
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/ic_history')
def api_ic_history():
    """IC 历史趋势 — 从原始 OI+OHLCV 数据实时计算滚动 IC 时间序列。
    
    与 regime_gate._calc_ic 使用相同的计算方法:
    - 6H resample
    - oi_chg = oi_value.pct_change(1)
    - fwd_ret = close.shift(-6) / close - 1  (36h 前瞻收益)
    - 滚动 28-bar 窗口 Spearman IC
    
    返回每个 symbol 最近 N 个 IC 数据点 (ts, ic) 供前端画趋势图。
    """
    from scipy.stats import spearmanr
    try:
        conn = sqlite3.connect(DB_ALPHA, timeout=10)
        results = {}
        for sym in UNIVERSE:
            data = pd.read_sql('''
                SELECT oi.ts, oi.oi_value, p.close
                FROM open_interest oi
                JOIN ohlcv_1h p ON oi.ts = p.ts AND oi.symbol = p.symbol
                WHERE oi.symbol=?
                ORDER BY oi.ts DESC
                LIMIT 800
            ''', conn, params=(sym,))
            
            if data.empty or len(data) < 200:
                results[sym] = []
                continue
            
            data['ts'] = pd.to_datetime(data['ts'], format='mixed', utc=True)
            data = data.set_index('ts').sort_index()
            if data.index.has_duplicates:
                data = data[~data.index.duplicated(keep='last')]
            
            d6 = data.resample('6h').last().dropna()
            d6['oi_chg'] = d6['oi_value'].pct_change(1)
            d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
            d6 = d6.dropna(subset=['oi_chg', 'fwd_ret'])
            
            if len(d6) < 28:
                results[sym] = []
                continue
            
            # 滚动 28-bar IC
            ic_points = []
            for i in range(28, len(d6)):
                chunk = d6.iloc[i-28:i]
                valid = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
                if len(valid) >= 15:
                    ic, _ = spearmanr(valid['oi_chg'], valid['fwd_ret'])
                    if not np.isnan(ic):
                        ic_points.append({
                            'ts': d6.index[i].strftime('%m-%d %H:%M'),
                            'ic': round(float(ic), 4),
                        })
            
            # 最近 80 个点 (约 20 天)
            results[sym] = ic_points[-80:]
        
        conn.close()
        return jsonify(results)
    except Exception as e:
        return jsonify({'error': str(e)}), 500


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

