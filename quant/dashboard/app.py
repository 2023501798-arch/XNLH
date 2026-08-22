"""
XNLH Dashboard — Dual-Mode 1H Shadow Trading Monitor (SNDK/SPCX)
=================================================================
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

# dual_mode_1h shadow 起始资金 — 2026-08-15 双模态账本重置
INITIAL_CAPITAL = 1000.0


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
    # Check if timezone info is present (P2: 兼容负偏移 '-05:00', 原实现只认 '+')
    tail = s[10:]  # 跳过日期部分 '2026-08-15'
    has_tz = ('+' in tail) or ('-' in tail)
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
    2. 同一 (日桶, symbol) 只保留最新一条 (不论 direction) — dual_mode_1h 每标的每日一笔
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
        # 日桶 key (UTC) — dual_mode_1h 语义
        period_key = dt.strftime('%Y-%m-%d')
        # 每个 symbol 每天只保留一条 (不管是 FLAT 还是 LONG/SHORT)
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


def _get_ledger_base_and_peak():
    """账本感知的基准资金与峰值 (实盘口径)。
    base = 账本首条 >0 的权益 (即入金时刻的实际余额);
    未注资 (账本为空或全零) → base=0, 显示中性状态, 不虚构 1000 基线。
    shadow 无权益记录时回退 INITIAL_CAPITAL。"""
    try:
        conn = sqlite3.connect(DB_TRADING, timeout=10)
        first = conn.execute(
            "SELECT equity FROM equity WHERE equity > 0 ORDER BY rowid ASC LIMIT 1").fetchone()
        peak = conn.execute("SELECT MAX(equity) FROM equity").fetchone()
        conn.close()
        if first and first[0] is not None:
            base = float(first[0])
        elif peak and peak[0] is None:
            base = INITIAL_CAPITAL  # 空表 (shadow 初启, 无任何记录)
        else:
            base = 0.0  # 有记录但全零 → 实盘未注资
        peak_val = float(peak[0]) if (peak and peak[0] is not None) else 0.0
        return base, max(base, peak_val)
    except Exception:
        return INITIAL_CAPITAL, INITIAL_CAPITAL


def _get_base_capital():
    """基准资金 — 账本感知 (见 _get_ledger_base_and_peak)。"""
    return _get_ledger_base_and_peak()[0]


@app.route('/')
def index():
    # v6: 三区制信息架构 (作战/历史/系统) + 手机真 Tab — 见 REDESIGN_PLAN_20260816.md
    return render_template('terminal_v6.html')


@app.route('/api/overview')
def api_overview():
    services = []
    for svc in ['xnlh-dashboard']:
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
    placeholders = ','.join('?' for _ in UNIVERSE)
    ohlcv = query_db(DB_ALPHA, f'SELECT symbol, COUNT(*) as cnt, MAX(ts) as last_ts FROM ohlcv_1h WHERE symbol IN ({placeholders}) GROUP BY symbol', UNIVERSE)
    return jsonify({'ohlcv_1h': ohlcv})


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
                # P2: 'last' 可能缺失或为 None — 用 .get 防单个 ticker 毁掉整批价格
                last_val = ticker.get('last')
                if last_val is None:
                    continue
                open_val = ticker.get('open')
                pct_val = ticker.get('percentage') or 0.0
                prices[sym] = {'last': last_val, 'change_24h': pct_val}
            if len(prices) >= 1:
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
        # P1 修复 (2026-08-22 回炉): 换池后旧持仓 sym 可能不在 prices, 直接下标会 KeyError 500, 改安全取值
        current_price = (prices.get(sym) or {}).get('last')

        # P1 修复 (2026-08-22 回炉): last 为 None/<=0 或 entry_price<=0 时跳过该行, 不做 pnl 计算也不崩端点
        if not current_price or current_price <= 0 or not entry_price or entry_price <= 0:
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
                'since_date': '08-15',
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
            'since_date': '08-15',
        })
    except Exception as e:
        return jsonify({
            'error': str(e),
            'total_trades': 0, 'wins': 0, 'losses': 0,
            'realized_pnl': 0, 'today_pnl': 0,
            'avg_win': 0, 'avg_loss': 0,
            'since_date': '08-15',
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
    # P3 修复 (2026-08-22 回炉): 删除本机不存在的 '/opt/xnlh' 注入(每请求重复插入膨胀), 顶部已有 project root
    from trading.health import AlphaHealthCenter

    health = AlphaHealthCenter(db_path=DB_ALPHA)
    return jsonify(health.get_system_health())


@app.route('/api/factors')
def api_factors():
    """dual_mode_1h 实时信号状态。

    Must mirror alpha_engine.py exactly: same data window, same
    build_dual_mode_opening_signal call, same unclosed-bar removal logic.
    """
    # P3 修复 (2026-08-22 回炉): 删除本机不存在的 '/opt/xnlh' 注入(每请求重复插入膨胀), 顶部已有 project root
    from trading.signal_builder import build_dual_mode_opening_signal

    results = []
    try:
        now_utc = datetime.now(timezone.utc)
        current_1h_start = now_utc.replace(minute=0, second=0, microsecond=0)

        conn = sqlite3.connect(DB_ALPHA, timeout=10)
        for symbol in UNIVERSE:
            # P2: 镜像 alpha_engine — 每标的各取 200 根 (原实现全标的共享 400 行, 窗口不一致)
            ohlcv_raw = pd.read_sql_query(
                "SELECT ts, symbol, open, high, low, close FROM ohlcv_1h "
                "WHERE symbol=? ORDER BY ts DESC LIMIT 200", conn, params=(symbol,))
            d = build_dual_mode_opening_signal(
                symbol, ohlcv_raw, hold_hours=3, wick_threshold=0.38, body_threshold=0.55)
            if d is not None and not d.empty:
                d = d.set_index('ts')
                # Remove unclosed bar — same as alpha_engine._compute_signal
                if len(d) >= 2 and d.index[-1] >= current_1h_start:
                    d = d.iloc[:-1]

                if d.empty:
                    results.append({'symbol': symbol, 'signal': 'FLAT', 'sl_price': 0, 'bar': '--'})
                    continue

                latest = d.iloc[-1]
                sig_val = int(latest['signal'])
                sig_name = 'LONG' if sig_val == 1 else ('SHORT' if sig_val == -1 else 'FLAT')
                sl_price = float(latest['sl_price']) if sig_val != 0 and pd.notna(latest.get('sl_price')) else 0

                results.append({
                    'symbol': symbol,
                    'signal': sig_name,
                    'sl_price': round(sl_price, 4),
                    'bar': str(d.index[-1])[:16],
                })
            else:
                results.append({'symbol': symbol, 'signal': 'FLAT', 'sl_price': 0, 'bar': '--'})
        conn.close()
    except Exception as e:
        print(f"Error in api_factors: {e}")
        try:
            conn.close()
        except Exception:
            pass
        # P2 修复 (2026-08-22 回炉): results 可能已部分填充, 先清空再追加占位, 避免重复行
        results.clear()
        for symbol in UNIVERSE:
            results.append({'symbol': symbol, 'signal': 'FLAT', 'sl_price': 0, 'bar': '--'})

    return jsonify(results)


@app.route('/api/price_history')
def api_price_history():
    """近 48 根 1H close — dual_mode 面板价格趋势图。"""
    results = {}
    for sym in UNIVERSE:
        rows = query_db(DB_ALPHA, "SELECT ts, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 48", params=(sym,))
        if rows:
            rows.reverse()
            results[sym] = [r['close'] for r in rows if r.get('close') is not None]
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

    # P2 修复 (2026-08-22): 用 market_calendar 的 DST 自适应时段, 不再硬编码北京时间窗。
    # 旧实现固定 21:30-04:00 BJT, 冬令时实际为 22:30-05:00 BJT, 错 1 小时。
    try:
        from data.market_calendar import MarketCalendar as _MC
        from datetime import datetime as _dt, timezone as _tz, timedelta as _td
        _sess = _MC.get_session_times_utc(_dt.now(_tz.utc).date())
        _now = datetime.now(timezone.utc)
        _close = _sess['utc_open'] + _td(hours=6, minutes=30)  # NYSE 常规时段 6.5h
        us_market = 'OPEN' if (_sess['utc_open'] <= _now < _close) else 'CLOSED'
    except Exception:
        # P4 修复 (2026-08-22 回炉): fallback 内联美国 DST 判定(3月第2个周日~11月第1个周日), 替换固定北京时间窗
        _now_fb = datetime.now(timezone.utc)
        _mar1 = datetime(_now_fb.year, 3, 1, tzinfo=timezone.utc)
        _dst_start = _mar1 + timedelta(days=(6 - _mar1.weekday()) % 7 + 7)
        _nov1 = datetime(_now_fb.year, 11, 1, tzinfo=timezone.utc)
        _dst_end = _nov1 + timedelta(days=(6 - _nov1.weekday()) % 7)
        _is_dst = _dst_start <= _now_fb < _dst_end
        _open_fb = _now_fb.replace(hour=13 if _is_dst else 14, minute=30, second=0, microsecond=0)
        _close_fb = _now_fb.replace(hour=20 if _is_dst else 21, minute=0, second=0, microsecond=0)
        us_market = 'OPEN' if (_open_fb <= _now_fb < _close_fb) else 'CLOSED'

    # Services status — dual_mode_1h 只跑 real + dashboard + dca
    services = []
    for svc in ['xnlh-real', 'xnlh-dashboard', 'dca']:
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


@app.route('/api/market_radar')
def api_market_radar():
    """dual_mode_1h 标的市场雷达 (SNDK, SPCX) — 读 alpha_os.db, 纯规则无 LLM。"""
    radar = []
    try:
        conn = sqlite3.connect(DB_ALPHA, timeout=5)
        now_utc = datetime.now(timezone.utc)
        current_1h_start = now_utc.replace(minute=0, second=0, microsecond=0)
        for s in UNIVERSE:
            df = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{s}' ORDER BY ts DESC LIMIT 30", conn)
            if df.empty:
                continue
            df = df.iloc[::-1].reset_index(drop=True)
            # P2: 剔除未闭合的当小时 bar (forming) — 避免量能/涨跌幅被半根K线污染
            df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
            df = df[df['ts'] < current_1h_start].reset_index(drop=True)
            if df.empty:
                continue
            curr_p = float(df['close'].iloc[-1])
            ret_1h = (curr_p / df['close'].iloc[-2] - 1.0) * 100 if len(df) >= 2 else 0.0
            ret_24h = (curr_p / df['close'].iloc[-25] - 1.0) * 100 if len(df) >= 25 else 0.0
            vol_ma24 = df['volume'].rolling(24).mean().iloc[-1]
            curr_vol = df['volume'].iloc[-1]
            vol_surge = round(curr_vol / vol_ma24, 2) if vol_ma24 > 0 else 1.0

            ema20 = df['close'].ewm(span=20).mean().iloc[-1]
            if curr_p > ema20 and vol_surge >= 1.8:
                state = "🚀 放量主升突破"
                badge = "bull"
            elif curr_p < ema20 and vol_surge >= 1.8:
                state = "📉 放量破位下杀"
                badge = "bear"
            elif vol_surge < 0.8:
                state = "💤 缩量窄幅横盘"
                badge = "chop"
            else:
                state = "⚖️ 正常技术震荡"
                badge = "neutral"

            radar.append({
                "symbol": s,
                "price": curr_p,
                "ret_1h": round(ret_1h, 2),
                "ret_24h": round(ret_24h, 2),
                "vol_surge": vol_surge,
                "market_state": state,
                "badge": badge,
                "last_update": df['ts'].iloc[-1]
            })
        conn.close()
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    return jsonify(radar)


@app.route('/api/risk_status')
def api_risk_status():
    """风控熔断状态 — 读取 DrawdownMonitor 状态。"""
    # P3 修复 (2026-08-22 回炉): 删除本机不存在的 '/opt/xnlh' 注入(每请求重复插入膨胀), 顶部已有 project root
    from trading.drawdown_monitor import drawdown_monitor

    # 基础资金/峰值 — 账本感知 (未注资 → 0, 入金后以入金时刻权益为基准)
    base_capital, display_peak = _get_ledger_base_and_peak()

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

    # 回撤：以账本峰值计算; 未注资 (peak=0) 时显示 0
    display_peak = max(display_peak, current_equity) if current_equity > 0 else max(display_peak, 0)
    drawdown_pct = (display_peak - current_equity) / display_peak if display_peak > 0 else 0
    # P2: 当日已实现盈亏 → daily_loss_pct (UTC 日, 双格式时间戳兼容)
    daily_pnl = 0.0
    try:
        _day = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        conn = sqlite3.connect(DB_TRADING, timeout=10)
        row = conn.execute(
            "SELECT COALESCE(SUM(pnl), 0) FROM trades WHERE exit_time LIKE ? OR exit_time LIKE ?",
            (f"{_day}T%", f"{_day} %")).fetchone()
        if row:
            daily_pnl = float(row[0] or 0)
        conn.close()
    except Exception:
        pass
    daily_loss_pct = (daily_pnl / base_capital) if base_capital > 0 else 0.0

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
        'consecutive_losses': getattr(drawdown_monitor, 'consecutive_losses', 0),
        'max_consecutive_losses': getattr(drawdown_monitor, 'max_consecutive_losses', 3),
        'daily_loss_pct': round(state.daily_loss_pct * 100, 2),
        'max_daily_loss_pct': round(drawdown_monitor.max_daily_loss_pct * 100, 2),
        'recent_cb_events': cb_events,
    })


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5002, debug=False)

