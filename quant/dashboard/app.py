"""
XNLH Dashboard — Dual-Mode 1H Trading Monitor (active pool)
============================================================
Reads from trading_log.db and alpha_os.db
标的列表来自 pool_symbols 表 (引擎同一数据源), 轮换后面板自动跟随, 无需改代码。
"""
import sys, os, sqlite3, subprocess, shutil, time, json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from flask import Flask, render_template, jsonify, request, Response
import pandas as pd
import numpy as np
import math
import threading

# Add project root to sys.path so trading modules are importable
# 注意: 此处 _project_root 实际指向 quant/ (trading.* 的父包), 不是仓库根。
# T-BT-06: 实验页需要 import quant.backtest.pipeline.storage, 故额外把仓库根
# 加入 sys.path (与 quant/config/__init__.py 的 `from config.settings import *`
# 所需的 quant/ 自身在路径上并存, 两者都要在)。
_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_repo_root = os.path.dirname(_project_root)
for _p in (_repo_root, _project_root):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Symbol universe from central config (single source of truth)
from trading.strategy_config import UNIVERSE, SYMBOL_CONFIG, CURRENT_VERSION
from trading.signal_builder import _is_korean_symbol  # v6.2: KR/US 会话分组 (与引擎同一判定)
from trading.factor_base import FactorRegistry
import trading.factors  # 确保自动注册因子库

from quant.dashboard.runtime_status import build_runtime_status, collect_services
from quant.hl.symbols import _canonical_symbol as _hl_canonical_symbol

app = Flask(__name__)

# Load dotenv to read credentials
# 2026-09-30 安全加固: 面板只读渲染, 绝不需要 Agent 私钥 / API secret / Telegram token。
#   旧实现 load_dotenv('/opt/xnlh/.env') 会把 HL_AGENT_PRIVATE_KEY 等凭据加载进这个
#   对全网开放 (0.0.0.0:5002) 的 Flask 进程内存。裸 Flask + 无访问日志, 一旦存在
#   路径穿越/模板注入/调试端点类漏洞, 私钥即在可达范围且无迹可查。
#   改为只加载面板专用 .env.dashboard (不含私钥), 并由 systemd InaccessiblePaths 兜底。
from dotenv import load_dotenv
cur_dir = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(cur_dir, '..', '.env.dashboard'))   # 面板专用 (无私钥)
load_dotenv('/opt/xnlh/.env.dashboard')                       # 服务器同款
# 本地开发如需非敏感变量, 显式用 DASHBOARD_ENV_FILE 指向, 不再隐式读主 .env
_extra_env = os.environ.get('DASHBOARD_ENV_FILE')
if _extra_env:
    load_dotenv(_extra_env)

# Set data directory default for both Flask app and imported modules
# 2026-08-24 复审修复 (P2-4): 此处曾无条件预置 XNLH_DATA_DIR, 架空了下方
# _DATA_DIR 的模块相对回退 (本地开发机查询全部打到不存在的 /opt/xnlh/data)。
# 现改为: 未设置时才注入服务器默认值 — setdefault 语义, 本地回退可达。
# dotenv中的目录同样是显式边界；服务器自动默认值必须在它之后填充。
_EXPLICIT_DATA_DIR = bool(os.environ.get('XNLH_DATA_DIR'))
if not os.environ.get('XNLH_DATA_DIR'):
    _is_server = os.path.isdir('/opt/xnlh/data')
    if _is_server:
        os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

@app.before_request
def check_authentication():
    expected_user = os.environ.get('DASHBOARD_USER', '')
    expected_pass = os.environ.get('DASHBOARD_PASS', '')
    if not expected_user or not expected_pass:
        return Response('Dashboard authentication is not configured.', 503)
    # Optional loopback-only enforcement for deployments with SSH tunnels or reverse proxies
    if os.environ.get('DASHBOARD_LOOPBACK_ONLY', '0') == '1':
        if not request.is_secure and request.remote_addr not in ('127.0.0.1', '::1'):
            return Response('HTTPS or a loopback tunnel is required.', 403)
    
    auth = request.authorization
    import hmac as _hmac
    if (not auth
            or not _hmac.compare_digest(str(auth.username or ''), str(expected_user))
            or not _hmac.compare_digest(str(auth.password or ''), str(expected_pass))):
        return Response(
            'Unauthorized access. Please login.', 401,
            {'WWW-Authenticate': 'Basic realm="XNLH Dashboard Login"'}
        )

# ===== 性能优化: 自动 Gzip 压缩传输 (缩减 70%~80% 传输体积) =====

# ===== 性能优化: 自动 Gzip 压缩传输 (缩减 70%~80% 传输体积) =====
import gzip as _gzip
@app.after_request
def compress_response(response):
    if response.is_json and 200 <= response.status_code < 300:
        try:
            json.dumps(response.get_json(), allow_nan=False)
        except (ValueError, TypeError, RecursionError):
            response = jsonify(valid=False, status='unavailable', error='响应包含无效数值')
            response.status_code = 503
    if response.status_code < 200 or response.status_code >= 300:
        return response
    if response.direct_passthrough:
        return response
    if response.mimetype == 'text/event-stream':
        return response
    accept_encoding = request.headers.get('Accept-Encoding', '')
    if 'gzip' in accept_encoding and len(response.data) > 500:
        try:
            compressed = _gzip.compress(response.data, compresslevel=6)
            response.set_data(compressed)
            response.headers['Content-Encoding'] = 'gzip'
            response.headers['Content-Length'] = len(compressed)
            response.headers['Vary'] = 'Accept-Encoding'
        except Exception:
            pass
    return response

# 2026-08-23 审计修复: environ[...] 直取在无 env 的开发机 import 即 KeyError —
# 统一 getenv + 模块相对回退 (quant/dashboard → 项目根/data, 与服务器布局一致)
_DATA_DIR = os.environ.get('XNLH_DATA_DIR') or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'data')
DB_TRADING = os.path.join(_DATA_DIR, 'trading_log.db')
DB_ALPHA = os.path.join(_DATA_DIR, 'alpha_os.db')
DB_KNOWLEDGE = os.path.join(_DATA_DIR, 'knowledge.db')

# momentum_breakout shadow 起始资金 — 2026-08-15 账本重置
INITIAL_CAPITAL = 1000.0

# ===== 性能优化: 内存缓存层 (TTL 缓存) =====
_CACHE_STORE = {}
_CACHE_LOCKS = {}
_CACHE_LOCKS_GUARD = threading.Lock()


def get_cached(key, ttl_seconds, fetcher_func, *, revision=None):
    """Coalesce cold requests per key; unrelated keys never wait for DB work."""
    with _CACHE_LOCKS_GUARD:
        lock = _CACHE_LOCKS.setdefault(key, threading.Lock())
    # Bound thread occupation when a producer stalls. Never duplicate its work.
    if not lock.acquire(timeout=8):
        raise TimeoutError(f'dashboard cache producer timed out: {key}')
    try:
        item = _CACHE_STORE.get(key)
        if (item is not None and item.get('revision') == revision
                and 0 <= time.monotonic() - item['ts'] < ttl_seconds):
            return item['data']
        data = fetcher_func()
        _CACHE_STORE[key] = {'ts': time.monotonic(), 'data': data, 'revision': revision}
        return data
    finally:
        lock.release()


def _open_readonly_db(db_path, timeout=5):
    """mode=ro refuses to create missing files, unlike PRAGMA query_only after open."""
    conn = sqlite3.connect(Path(db_path).resolve().as_uri() + '?mode=ro',
                           uri=True, timeout=timeout)
    return conn


def query_db(db_path, sql, params=()):
    conn = None
    try:
        conn = _open_readonly_db(db_path)
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    except Exception as e:
        return [{'error': str(e)}]
    finally:
        if conn is not None:
            conn.close()


# 引擎不写 shadow_positions / active_stop_orders; 真源是
# position_snapshots 最新一批 + shadow_state 的 sl_px_{sym}

def engine_positions():
    """当前持仓 —— 取 position_snapshots 最新一批 (引擎每周期写入)。

    字段与旧 shadow_positions 兼容: symbol/side/quantity/entry_price/
    entry_time/unrealized_pnl。size 带符号 (正=多)。

    引擎平仓后不再写 position_snapshots, MAX(ts) 停在有仓的最后一刻 —
    加 5 分钟时效窗口: 超出则标记数据不可用；过期不能证明清仓。
    """
    import math
    # 先查最新快照的时间戳, 超过 5 分钟视为过期
    ts_rows = query_db(DB_TRADING, "SELECT MAX(ts) AS max_ts FROM position_snapshots")
    if not ts_rows or 'error' in ts_rows[0] or not ts_rows[0]['max_ts']:
        raise ValueError('Position snapshot unavailable')
    try:
        from datetime import datetime, timezone, timedelta
        max_ts = datetime.strptime(ts_rows[0]['max_ts'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
        age = datetime.now(timezone.utc) - max_ts
        if age > timedelta(minutes=5) or age < timedelta(seconds=-5):
            raise ValueError('Position snapshot stale or future-dated')
    except (TypeError, ValueError) as e:
        raise ValueError('Position snapshot timestamp invalid or stale') from e

    rows = query_db(DB_TRADING, """
        SELECT symbol, size, entry_price, mark_price
        FROM position_snapshots
        WHERE ts = (SELECT MAX(ts) FROM position_snapshots)
    """)
    if rows and 'error' in rows[0]:
        raise ValueError('Position snapshot query failed')
    # entry_time 不在 position_snapshots 里, 从 shadow_state 补
    times = {}
    for r in query_db(DB_TRADING,
                      "SELECT key, value FROM shadow_state "
                      "WHERE key LIKE 'entry_time_%'"):
        if 'error' in r:
            continue
        times[r['key'][len('entry_time_'):]] = r['value']
    out = []
    seen = set()
    for r in rows:
        sym = r['symbol']
        if not isinstance(sym, str) or not sym or sym in seen:
            raise ValueError('Position snapshot identity invalid or duplicated')
        seen.add(sym)
        values = [r[k] for k in ('size', 'entry_price', 'mark_price')]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values):
            raise ValueError('Position snapshot contains invalid numbers')
        size, entry, mark = values
        if sym == '__FLAT__' and (len(rows) != 1 or size != 0):
            raise ValueError('Flat sentinel contradicts snapshot batch')
        if abs(size) <= 1e-8:
            continue
        if sym == '__FLAT__' or '__FLAT__' in seen:
            raise ValueError('Position snapshot flat sentinel contradicts positions')
        if entry <= 0 or mark <= 0:
            raise ValueError('Position snapshot contains invalid prices')
        out.append({
            'symbol': sym,
            'side': 'long' if size > 0 else 'short',
            'quantity': abs(size),
            'entry_price': entry,
            'mark_price': mark,
            'entry_time': times.get(sym),
            'unrealized_pnl': (mark - entry) * size,
        })
    return out



def engine_stop_prices():
    """交易所侧止损触发价 —— shadow_state 的 sl_px_{sym}。

    返回 {sym: {'sl_price': float}}。
    **没有 tp_price** —— 止盈是引擎侧规则, 不在交易所挂单 (确认),
    前端遇到缺失应显示 '—' 而不是 0。
    """
    out = {}
    for r in query_db(DB_TRADING,
                      "SELECT key, value FROM shadow_state "
                      "WHERE key LIKE 'sl_px_%'"):
        if 'error' in r:
            continue
        sym = r['key'][len('sl_px_'):]
        try:
            value = float(r['value'])
            if math.isfinite(value) and value > 0:
                out.setdefault(sym, {})['sl_price'] = value
        except (TypeError, ValueError):
            continue
    return out


# ===== 活动交易池 (v6.2 2026-08-22: 面板随池轮换, 不再引用启动时固化的 UNIVERSE) =====
# UNIVERSE 是模块级导入, 引擎周二重载换池后 dashboard 进程不会刷新 — 必须直读
# pool_symbols 表 (引擎 load_pool_overrides 同一数据源), 60s 缓存 (轮换周期 14 天)。
_POOL_CACHE = {'ts': 0.0, 'rows': None}
_POOL_TTL = 60


def active_pool():
    """返回 [{'symbol':..., 'weight_pct':...}, ...]; 表空/异常回退代码默认池。"""
    now = time.time()
    if _POOL_CACHE['rows'] is not None and now - _POOL_CACHE['ts'] < _POOL_TTL:
        return _POOL_CACHE['rows']
    rows = []
    for r in query_db(DB_TRADING, 'SELECT symbol, config FROM pool_symbols'):
        if 'error' in r:
            break  # 表不存在 = 未桥接, 走代码默认池
        w = None
        try:
            w = round(float(json.loads(r['config']).get('weight', 0)) * 100)
        except Exception:
            pass
        rows.append({'symbol': r['symbol'], 'weight_pct': w})
    _POOL_CACHE.update(ts=now, rows=rows)
    return rows


def pool_symbols():
    return [r['symbol'] for r in active_pool()]


def trade_symbols():
    """交易记录过滤集 = 当前池 ∪ 默认池 ∪ 历史成交过的标的 (轮换后旧标的记录不消失)。"""
    syms = set(pool_symbols()) | set(UNIVERSE)
    for r in query_db(DB_TRADING, 'SELECT DISTINCT symbol FROM trades'):
        if 'error' not in r:
            syms.add(r['symbol'])
    return sorted(syms)


def _normalize_ts_to_utc(ts_str):
    """现役账本无偏移时间为 UTC；历史无来源时不猜测 CST，不改写原记录。"""
    if not ts_str:
        return None
    s = str(ts_str).strip().replace(' ', 'T')
    try:
        dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    except Exception:
        return None


def _factor_display(name):
    """T-57 (2026-09-15): 因子契约 ID → 显示名映射。

    `signals.alpha_name` / `trades.alpha_name` 落库值是不可变的契约 ID
    (`dual_mode_1h`, 见 DEC-20260915-03), 但面板需展示显示名
    (`momentum_breakout`, 来自 `CURRENT_VERSION.factor_display`)。
    此处仅在读取展示时映射, 不触碰库内数据; 未知 / 历史值原样返回,
    确保改名不会让面板丢行。
    """
    if not name:
        return name or ''
    try:
        if name == getattr(CURRENT_VERSION, 'factor', None):
            return (getattr(CURRENT_VERSION, 'factor_display', '') or name)
    except Exception:
        pass
    return name


def _get_signals_data():
    """获取归一化的信号流水列表与可用性状态。

    规则:
    1. 所有时间戳归一化为 UTC
    2. 保留完整的状态演变历史 (无入场信号 -> 订单待确认 -> 已成交 -> 持仓管理), 不做单日截断
    3. 按 (utc_ts DESC, rowid DESC) 排序, UTC 时间相同时保持新插入记录在最前
    4. 赋予唯一 record_id, 保证前端稳定渲染
    """
    rows = query_db(DB_TRADING, 'SELECT rowid AS rowid, ts, symbol, direction, score, confidence, reason, alpha_name, status FROM signals ORDER BY rowid DESC LIMIT 500')
    if rows and 'error' in rows[0]:
        return [], False

    result = []
    for r in rows:
        dt = _normalize_ts_to_utc(r.get('ts'))
        r['time_valid'] = dt is not None
        r['display_ts'] = dt.strftime('%H:%M:%S') if dt else '时间异常'
        r['display_date'] = dt.strftime('%m-%d') if dt else ''
        r['utc_ts'] = dt.isoformat() if dt else None
        if dt is None and r.get('ts') is not None:
            r['ts'] = str(r['ts'])
        r['record_id'] = str(r['rowid'])
        r['alpha_name'] = _factor_display(r.get('alpha_name'))
        r['status'] = r.get('status') or ''
        result.append(r)

    # Sort by (utc_ts, rowid) DESC
    result.sort(key=lambda x: (x['time_valid'], x['utc_ts'] or '', x['rowid']), reverse=True)
    return result, True


def _get_signals_deduped():
    return _get_signals_data()[0]


def get_service_status(name):
    try:
        r = subprocess.run(['systemctl', 'is-active', name],
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip()
    except:
        return 'unknown'


def _ledger_amount(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f'{label} is not a numeric ledger value')
    amount = float(value)
    if not math.isfinite(amount) or amount < 0:
        raise ValueError(f'{label} must be finite and nonnegative')
    return amount


def _database_revision(db_path):
    """Only reuse history when both the DB identity and WAL metadata are unchanged."""
    source = Path(db_path).resolve()
    revision = [str(source)]
    for path in (source, Path(str(source) + '-wal')):
        try:
            stat = path.stat()
            revision.append((stat.st_dev, stat.st_ino, stat.st_size,
                             stat.st_mtime_ns, stat.st_ctime_ns))
        except FileNotFoundError:
            revision.append(None)
    return tuple(revision)


def _get_ledger_base_and_peak():
    # Current equity/positions still get their normal fresh reads. Cache only the
    # expensive historical baseline/peak, invalidating even WAL-only commits.
    try:
        revision = _database_revision(DB_TRADING)
    except OSError as error:
        raise ValueError(f'Capital baseline unavailable: {error}') from error
    return get_cached('ledger_base_and_peak', 30, _read_ledger_base_and_peak,
                      revision=revision)


def _read_ledger_base_and_peak():
    """Use an explicit baseline or proven first positive equity, never an error as zero."""
    conn = None
    try:
        conn = _open_readonly_db(DB_TRADING, timeout=10)
        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")
        custom = conn.execute("SELECT value FROM shadow_state WHERE key='base_capital'").fetchone()
        peak = conn.execute("SELECT COUNT(*), MAX(equity) FROM equity").fetchone()
        if not peak or not peak[0] or peak[1] is None:
            raise ValueError('No equity evidence for capital baseline')
        peak_value = _ledger_amount(peak[1], 'Peak equity')
        if custom is not None:
            base = _ledger_amount(custom[0], 'Capital baseline')
            return base, max(base, peak_value)
        first = conn.execute("SELECT equity FROM equity WHERE equity > 0 ORDER BY rowid ASC LIMIT 1").fetchone()
        if first:
            base = _ledger_amount(first[0], 'First positive equity')
        else:
            known = conn.execute("SELECT MIN(equity), COUNT(equity) FROM equity").fetchone()
            if known[1] != peak[0] or _ledger_amount(known[0], 'Zero-equity history') != 0:
                raise ValueError('Equity history does not prove a zero baseline')
            base = 0.0
        return base, max(base, peak_value)
    except (sqlite3.Error, TypeError, ValueError, OverflowError) as error:
        raise ValueError(f'Capital baseline unavailable: {error}') from error
    finally:
        if conn is not None:
            conn.close()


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
    # 持仓数改走引擎真源 (position_snapshots), 不再读死表 shadow_positions
    status_error = None
    try:
        positions = engine_positions()
    except ValueError as e:
        positions = None
        status_error = str(e)
    if not equity or 'error' in equity[0]:
        status_error = status_error or 'Latest equity unavailable'

    exchange_type = os.getenv('EXCHANGE_TYPE', 'binance').lower()
    exchange_label = 'Hyperliquid L1' if exchange_type in ('hyperliquid', 'hl') else 'Binance Futures'
    return jsonify({
        'valid': status_error is None,
        'status': 'available' if status_error is None else 'unavailable',
        'error': status_error,
        'services': services,
        'databases': dbs,
        'equity': equity[0] if (equity and 'error' not in equity[0]) else None,
        'open_positions': len(positions) if positions is not None else None,
        'exchange': exchange_type,
        'exchange_badge': exchange_label,
        'factor': getattr(CURRENT_VERSION, 'factor', 'dual_mode_1h'),
        'factor_display': (getattr(CURRENT_VERSION, 'factor_display', '')
                           or getattr(CURRENT_VERSION, 'factor', 'momentum_breakout')),
        'timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
    })


@app.route('/api/fast_poll')
def api_fast_poll():
    """兼容旧聚合与独立账户轮询，复用各组件的查询结果。"""
    # New clients refresh the account independently; old aggregate callers keep
    # their response shape and share the same per-component cold producers.
    if request.args.get("account") == "1":
        account = get_cached('position_monitor', 1.5, _get_position_monitor_data)
        return jsonify({
            'position_monitor': account,
            'timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'),
        }), 200 if account.get('valid') else 503
    include_signals = request.args.get("signals") != "0"

    def _fetch_all():
        pm = {}
        try:
            pm = get_cached('position_monitor', 1.5, _get_position_monitor_data)
        except Exception as e:
            print(f"[fast_poll] pm error: {e}")
        factors = []
        try:
            factors = get_cached('factors', 1.5, _get_factors_data)
        except Exception as e:
            print(f"[fast_poll] factors error: {e}")
        signals = []
        signals_valid = False
        if include_signals:
            try:
                signals, signals_valid = _get_signals_data()
            except Exception as e:
                print(f"[fast_poll] signals error: {e}")
        radar = []
        try:
            radar = get_cached('market_radar', 1.5, _get_market_radar_data)
        except Exception as e:
            print(f"[fast_poll] radar error: {e}")
        result = {
            'position_monitor': pm,
            'factors': factors,
            'signals': signals,
            'signals_valid': signals_valid,
            'market_radar': radar,
            'timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
        }
        if not include_signals:
            result.pop('signals')
            result.pop('signals_valid')
        return result
    return jsonify(get_cached('fast_poll' if include_signals else 'fast_poll_compact', 1.5, _fetch_all))


@app.route('/api/stream')
def api_stream():
    """Legacy unused streaming endpoint is retired to bound WSGI thread lifetime."""
    return jsonify(valid=False, error='请使用有限时轮询接口 /api/fast_poll'), 410


@app.route('/api/signals')
def api_signals():
    data, valid = _get_signals_data()
    if not valid:
        return jsonify({'valid': False, 'error': 'Database unavailable'}), 503
    return jsonify(data)


@app.route('/api/orders')
def api_orders():
    # 数据源是 Python 时代的 orders 表, Rust 引擎不写 — 保留契约返回空, 避免前端报错
    return jsonify([])


def _get_trades_data():
    universe_list = ','.join(repr(s) for s in trade_symbols())
    rows = query_db(DB_TRADING, f"""
        SELECT * FROM trades
        WHERE exit_price IS NOT NULL
          AND symbol IN ({universe_list})
        ORDER BY rowid DESC LIMIT 100
    """)
    if rows and 'error' in rows[0]:
        raise ValueError('成交记录读取失败')
    return rows


@app.route('/api/trades')
def api_trades():
    try:
        return jsonify(get_cached('trades', 3.0, _get_trades_data))
    except ValueError as error:
        return jsonify(valid=False, error=str(error)), 503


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
    if rows and 'error' in rows[0]:
        return jsonify({'valid': False, 'status': 'unavailable', 'error': rows[0]['error']}), 503
    rows.reverse()  # oldest first → left side of chart
    return jsonify(rows)


@app.route('/api/decisions')
def api_decisions():
    # 修复: decision_log 是死表 (Rust 引擎不写, 唯一写者 quant/trading/monitor.py 已封存)。
    # 引擎真源 = signals 表 (每周期每个标的写一条, 含 SIGNAL/BLOCKED 状态)。
    # 这里做字段映射以保持前端契约不变 (decision_log 的列名)。
    return jsonify(query_db(DB_TRADING, """
        SELECT ts,
               alpha_name  AS alpha,
               score       AS score,
               NULL        AS weight,
               status      AS regime,
               status      AS risk,
               symbol      AS portfolio,
               reason      AS reason,
               confidence  AS confidence,
               direction   AS mode
        FROM signals
        ORDER BY ts DESC LIMIT 50
    """))


@app.route('/api/positions')
def api_positions():
    # 引擎真源 (position_snapshots 最新一批), 不再读死表 shadow_positions
    try:
        return jsonify(engine_positions())
    except ValueError as e:
        return jsonify({'valid': False, 'status': 'unavailable', 'error': str(e)}), 503


@app.route('/api/intents')
def api_intents():
    # 数据源是 Python 时代的 intents 表, Rust 引擎不写 — 保留契约返回空
    return jsonify([])


@app.route('/api/data_status')
def api_data_status():
    syms = pool_symbols()
    placeholders = ','.join('?' for _ in syms)
    cutoff = (datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)-timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S')
    ohlcv = query_db(DB_ALPHA, f'SELECT symbol, COUNT(*) as cnt, MAX(ts) as last_ts FROM ohlcv_1h WHERE symbol IN ({placeholders}) AND ts<=? GROUP BY symbol', [*syms, cutoff])
    return jsonify({'ohlcv_1h': ohlcv})


PRICE_CACHE = {
    'data': {},  # P3-3: 移除硬编码假价格，空字典初始化
    'last_updated': 0
}

def _hl_quote_keys(coin):
    """Native provider identity plus existing xyz aliases; never strip another DEX."""
    if not isinstance(coin, str) or not coin or any(c.isspace() for c in coin):
        return []
    canonical = _hl_canonical_symbol(coin)
    keys = {coin, coin.upper(), canonical}
    if coin.startswith('xyz:') and ':' not in canonical:
        clean = coin[4:]
        keys.update((clean, 'XYZ-' + clean, 'XYZ-' + canonical))
    return sorted(keys)


def _hl_quote_dexes():
    symbols = list(pool_symbols())
    try:
        held = get_cached('hl_quote_held_symbols', 60,
                          lambda: [row['symbol'] for row in engine_positions()])
        symbols.extend(held)
    except ValueError:
        pass  # Quote subscription is diagnostic; unavailable positions confer no financial trust.
    dexes = {'', 'xyz'}
    for symbol in symbols:
        if not isinstance(symbol, str) or symbol.count(':') != 1:
            continue
        dex, coin = symbol.split(':')
        dex = dex.lower()
        if (coin and dex != 'main' and len(dex) <= 32 and dex[:1].isascii()
                and dex[:1].isalpha() and all(c in 'abcdefghijklmnopqrstuvwxyz0123456789_-' for c in dex)):
            dexes.add(dex)
    return sorted(dexes)


def _run_hl_price_fetcher():
    import asyncio, aiohttp, json

    is_testnet = os.getenv('HL_TESTNET', '').lower() in ('1', 'true', 'yes')
    ws_url = "wss://api.hyperliquid-testnet.xyz/ws" if is_testnet else "wss://api.hyperliquid.xyz/ws"
    info_url = "https://api.hyperliquid-testnet.xyz/info" if is_testnet else "https://api.hyperliquid.xyz/info"

    async def _hl_meta_ctx_loop():
        async with aiohttp.ClientSession() as session:
            while True:
                try:
                    for dex in _hl_quote_dexes():
                        payload = {"type": "metaAndAssetCtxs"}
                        if dex:
                            payload["dex"] = dex
                        async with session.post(info_url, json=payload, timeout=aiohttp.ClientTimeout(total=6)) as resp:
                            if resp.status == 200:
                                data = await resp.json()
                                universe = data[0].get("universe", []) if len(data) > 0 and isinstance(data[0], dict) else []
                                ctxs = data[1] if len(data) > 1 and isinstance(data[1], list) else []
                                for u, c in zip(universe, ctxs):
                                    name = u.get("name", "")
                                    targets = _hl_quote_keys(name)
                                    prev = float(c.get("prevDayPx") or 0)
                                    mark = float(c.get("markPx") or 0)
                                    chg = ((mark / prev - 1) * 100) if prev > 0 else 0.0
                                    for t in targets:
                                        if t in PRICE_CACHE['data']:
                                            PRICE_CACHE['data'][t]['change_24h'] = round(chg, 2)
                except Exception:
                    pass
                await asyncio.sleep(30)

    async def _hl_ws_loop():
        global PRICE_CACHE
        fail_streak = 0
        while True:
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.ws_connect(ws_url, heartbeat=20, timeout=10) as ws:
                        fail_streak = 0
                        subscribed = set()
                        next_scope_check = 0.0

                        async def _sync_subscriptions():
                            nonlocal next_scope_check
                            now = time.monotonic()
                            if now < next_scope_check:
                                return
                            desired = set(_hl_quote_dexes())
                            for method, dexes in (("unsubscribe", subscribed - desired),
                                                  ("subscribe", desired - subscribed)):
                                for dex in sorted(dexes):
                                    sub = {"type": "allMids"}
                                    if dex:
                                        sub["dex"] = dex
                                    await ws.send_str(json.dumps({"method": method, "subscription": sub}))
                            subscribed.clear()
                            subscribed.update(desired)
                            next_scope_check = now + 5.0

                        await _sync_subscriptions()

                        async def _pinger():
                            try:
                                while not ws.closed:
                                    await asyncio.sleep(20)
                                    if not ws.closed:
                                        await ws.send_str(json.dumps({"method": "ping"}))
                            except (asyncio.CancelledError, Exception):
                                pass

                        ping_task = asyncio.create_task(_pinger())
                        try:
                            async for msg in ws:
                                if msg.type == aiohttp.WSMsgType.TEXT:
                                    data = json.loads(msg.data)
                                    if data.get("channel") == "pong":
                                        continue
                                    if data.get("channel") == "allMids":
                                        await _sync_subscriptions()
                                        mids = data.get("data", {}).get("mids", {})
                                        now = time.time()
                                        now_iso = datetime.now(timezone.utc).isoformat()
                                        for k, v in mids.items():
                                            targets = _hl_quote_keys(k)
                                            try:
                                                px = float(v)
                                                if not math.isfinite(px) or px <= 0:
                                                    continue
                                                for sym_key in targets:
                                                    existing = PRICE_CACHE['data'].get(sym_key, {})
                                                    PRICE_CACHE['data'][sym_key] = {
                                                        'last': px,
                                                        'change_24h': existing.get('change_24h'),
                                                        'venue': 'hyperliquid',
                                                        'source': 'hl_ws',
                                                        'event_time': now_iso,
                                                        'recv_time': now,
                                                        'age_s': 0,
                                                        'stale': False
                                                    }
                                                PRICE_CACHE['last_updated'] = now
                                            except Exception:
                                                pass
                                elif msg.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                                    break
                        finally:
                            ping_task.cancel()
            except Exception as e:
                fail_streak += 1
                if fail_streak <= 3 or fail_streak % 10 == 0:
                    print(f"  [HL-WS-Fetcher] Reconnecting ({fail_streak}): {e}")
            await asyncio.sleep(2)

    async def _hl_main():
        await asyncio.gather(_hl_ws_loop(), _hl_meta_ctx_loop())

    try:
        asyncio.run(_hl_main())
    except Exception as e:
        print(f"  [HL-WS-Fetcher] Fatal loop error: {e}")

def _bg_price_fetcher():
    venue = os.getenv('EXCHANGE_TYPE', 'hyperliquid').lower()
    if venue in ('hyperliquid', 'hl'):
        _run_hl_price_fetcher()
        return
    import time, ccxt
    # 2026-08-24 复审修复 (P1): 客户端移出循环 — 每轮重建会反复 load_markets
    # 浪费 API 权重并自招限频; 连续失败改为可见日志 (此前 except pass 静默,
    # 价格停更数小时运维无从察觉)。PRICE_CACHE['last_updated'] 同步暴露给
    # /api/position_monitor 的 price_age_s, 前端 >60s 标红。
    exchange = ccxt.binance({
        'enableRateLimit': True,
        'options': {'defaultType': 'future'},
        'timeout': 4000,
    })
    fail_streak = 0
    while True:
        try:
            symbols = [f'{s}/USDT:USDT' for s in pool_symbols()]  # v6.2: 随池轮换 (60s 缓存)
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
                observed = time.time()
                event_time = None
                stamp = ticker.get('timestamp')
                if type(stamp) in (int, float) and math.isfinite(stamp):
                    try:
                        event_time = datetime.fromtimestamp(stamp / 1000, timezone.utc).isoformat()
                    except (ValueError, OverflowError, OSError):
                        pass
                prices[sym] = {'last': last_val, 'change_24h': pct_val,
                               'venue': 'binance', 'source': 'binance_rest',
                               'recv_time': observed, 'event_time': event_time, 'stale': False}
            if len(prices) >= 1:
                PRICE_CACHE['data'] = prices
                PRICE_CACHE['last_updated'] = time.time()
                fail_streak = 0
        except Exception as e:
            fail_streak += 1
            print(f'  [PriceFetcher] FAIL #{fail_streak}: {type(e).__name__}: {str(e)[:100]}')
        # P-perf (2026-08-25): 3s->1.5s — 配合前端2s轮询, 价格最坏延迟从8s压至3.5s
        time.sleep(1.5)

import threading
_price_thread_started = False
_price_thread_lock = threading.Lock()

def _ensure_price_thread():
    """D-4: 懒加载背景价格线程，不在 import 时启动。"""
    global _price_thread_started
    with _price_thread_lock:
        if _price_thread_started:
            return
        t = threading.Thread(target=_bg_price_fetcher, daemon=True)
        t.start()
        _price_thread_started = True

def get_realtime_prices():
    global PRICE_CACHE
    _ensure_price_thread()  # D-4: 首次调用时启动背景线程
    venue = os.getenv('EXCHANGE_TYPE', 'hyperliquid').lower()
    stamp = PRICE_CACHE.get('last_updated')
    if (PRICE_CACHE['data'] and type(stamp) in (int, float)
            and math.isfinite(stamp) and 0 <= time.time() - stamp <= 15):
        return PRICE_CACHE['data']
    # P3-3: 缓存为空时从数据库获取最新价格，不再用硬编码假价格
    prices = {}
    for sym in pool_symbols():
        try:
            rows = query_db(DB_ALPHA, "SELECT close, ts FROM ohlcv_1h WHERE symbol IN (?, ?) ORDER BY ts DESC LIMIT 1", params=(sym, 'XYZ-' + sym))
            if rows and 'error' not in rows[0]:
                event_dt = _normalize_ts_to_utc(rows[0]['ts'])
                age = (datetime.now(timezone.utc) - event_dt).total_seconds() if event_dt else None
                prices[sym] = {'last': rows[0]['close'], 'change_24h': None,
                               'venue': venue, 'source': 'persisted_1h_candle',
                               'event_time': rows[0]['ts'], 'recv_time': None,
                               'age_s': age, 'stale': age is None or age > 3600 or age < 0}
        except:
            prices[sym] = {'last': 0.0, 'change_24h': 0.0}
    return prices


def _fresh_valuation_price(quote, now, cache_time):
    """Only a received live quote may revise fresh ledger/snapshot valuation."""
    if (not isinstance(quote, dict) or quote.get('source') == 'persisted_1h_candle'
            or quote.get('stale', False) is not False):
        return None
    if (type(cache_time) not in (int, float) or not math.isfinite(cache_time)
            or not 0 <= now - cache_time <= 15):
        return None
    recv = quote.get('recv_time')
    if type(recv) not in (int, float) or not math.isfinite(recv) or not 0 <= now - recv <= 15:
        return None
    event = _normalize_ts_to_utc(quote.get('event_time'))
    if event is None or not 0 <= now - event.timestamp() <= 15:
        return None
    value = quote.get('last')
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
        return None
    return value


def _get_position_monitor_data():
    """实时仓位监控数据提取器 (带缓存)。"""
    try:
        base_capital = _get_base_capital()
        total_deposits = base_capital
        rows = query_db(DB_TRADING, "SELECT ts, equity FROM equity ORDER BY ts DESC LIMIT 1")
        if not rows or 'error' in rows[0]:
            raise ValueError('Latest equity unavailable')
        latest = rows[0]
        asof = datetime.strptime(latest['ts'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - asof).total_seconds()
        current_equity = float(latest['equity'])
        if age > 90 or age < -5 or not np.isfinite(current_equity) or current_equity < 0:
            raise ValueError('Latest equity stale or invalid')
        positions = engine_positions()
    except (KeyError, TypeError, ValueError) as e:
        return {'valid': False, 'status': 'unavailable', 'error': str(e),
                'equity': None, 'position_count': None}
    prices = get_realtime_prices()
    quote_now = time.time()
    cache_time = PRICE_CACHE.get('last_updated')
    owns_live_cache = prices is PRICE_CACHE.get('data')
    stop_map = engine_stop_prices()

    # Calculate PnL
    details = {}
    total_pnl = 0
    total_value = 0

    for pos in (positions or []):
        if 'error' in pos:
            continue
        sym = pos['symbol']
        side = pos['side']
        qty = pos['quantity']
        entry_price = pos['entry_price']
        live_price = _fresh_valuation_price(prices.get(sym), quote_now, cache_time) if owns_live_cache else None
        current_price = live_price if live_price is not None else pos.get('mark_price')

        if (not isinstance(current_price, (int, float)) or not math.isfinite(current_price)
                or current_price <= 0 or not entry_price or entry_price <= 0):
            return {'valid': False, 'error': '持仓估值价格无效', 'equity': None, 'position_count': None}

        if side == 'long':
            pnl = (current_price - entry_price) * qty
            pnl_pct = (current_price / entry_price - 1) * 100
        else:
            pnl = (entry_price - current_price) * qty
            pnl_pct = (1 - current_price / entry_price) * 100

        entry_value = entry_price * qty
        current_value = current_price * qty

        # A symbol's latest historical event need not belong to this lifecycle.
        # Only the current position's persisted entry key proves its holding age.
        entry_time_str = pos.get('entry_time', '')

        hold_str = '--'
        if entry_time_str:
            entry_dt = _normalize_ts_to_utc(entry_time_str)
            if entry_dt and entry_dt <= datetime.now(timezone.utc):
                diff_secs = (datetime.now(timezone.utc) - entry_dt).total_seconds()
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

    valid_positions = [p for p in (positions or []) if 'error' not in p and p.get('quantity', 0) > 0]
    snapshot_pnl = sum(float(p.get('unrealized_pnl') or 0.0) for p in valid_positions)
    dynamic_equity = current_equity
    if valid_positions:
        dynamic_equity = current_equity - snapshot_pnl + total_pnl

    display_symbols = set(pool_symbols()) | set(details)
    return {
        'valid': True,
        'asof': latest['ts'],
        'position_count': len(valid_positions),
        'base_capital': total_deposits,
        'total_pnl': round(dynamic_equity - base_capital, 2),
        'total_value': round(total_value, 2),
        'equity': round(dynamic_equity, 4),
        'ledger_equity': current_equity,
        'valuation_source': '账本权益 + 行情估值调整（非最终收益）',
        'details': details,
        'prices': {symbol: quote for symbol, quote in prices.items()
                   if symbol in display_symbols},
        'price_age_s': int(quote_now - cache_time)
                       if type(cache_time) in (int, float) and math.isfinite(cache_time)
                       and 0 < cache_time <= quote_now else None,
    }


@app.route('/api/position_monitor')
def api_position_monitor():
    """实时仓位监控 - 浮动盈亏 (内存微缓存 1.5s)。"""
    data = get_cached('position_monitor', 1.5, _get_position_monitor_data)
    return jsonify(data), 200 if data.get('valid') else 503


def _get_ledger_cost_totals(symbols):
    """Sum stored closed-trade columns, not the capped trade list or exchange evidence.

    Missing/invalid records invalidate the total; a known subtotal stays separate.
    Decimal accumulation preserves the decimal representation of SQLite values.
    """
    from decimal import Decimal, localcontext
    result = {'exchange_reconciled': False, 'scope': 'closed_trades'}
    conn = None
    try:
        conn = _open_readonly_db(DB_TRADING)
        conn.execute('BEGIN')
        columns = {r[1] for r in conn.execute('PRAGMA table_info(trades)')}
        fields = ('fee_total', 'funding_paid')
        expressions = [field if field in columns else 'NULL' for field in fields]
        placeholders = ','.join('?' for _ in symbols)
        rows = conn.execute(f"SELECT {','.join(expressions)} FROM trades WHERE exit_price IS NOT NULL AND symbol IN ({placeholders})", symbols)
        buckets = [{'sum': Decimal(0), 'records': 0, 'missing': 0, 'invalid': 0} for _ in fields]
        with localcontext() as context:
            context.prec = 800
            for row in rows:
                for value, bucket in zip(row, buckets):
                    if value is None:
                        bucket['missing'] += 1
                    elif type(value) not in (int, float) or not math.isfinite(value):
                        bucket['invalid'] += 1
                    else:
                        bucket['records'] += 1
                        bucket['sum'] += Decimal(str(value))
        for name, field, bucket in zip(('fees', 'funding'), fields, buckets):
            valid = field in columns and not bucket['missing'] and not bucket['invalid']
            amount = format(bucket.pop('sum'), 'f')
            if '.' in amount:
                amount = amount.rstrip('0').rstrip('.')
            result[name] = {**bucket, 'valid': valid, 'total': amount if valid else None,
                            'known_total': amount, 'column_present': field in columns}
        complete = result['fees']['valid'] and result['funding']['valid']
        with localcontext() as context:
            context.prec = 800
            result['total'] = format(Decimal(result['fees']['total']) + Decimal(result['funding']['total']), 'f') if complete else None
        return result
    except sqlite3.Error:
        return {'exchange_reconciled': False, 'fees': {'valid': False, 'total': None},
                'funding': {'valid': False, 'total': None}}
    finally:
        if conn is not None:
            conn.close()


def _get_trade_stats_data():
    """聚合交易统计提取器 (带缓存)。"""
    try:
        universe_list = ','.join(repr(s) for s in trade_symbols())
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
              AND symbol IN ({universe_list})
        """)
        
        if not rows or 'error' in rows[0]:
            raise ValueError('Trade statistics unavailable')

        r = rows[0]
        total = r.get('total_trades', 0) or 0
        wins = r.get('wins', 0) or 0
        losses = r.get('losses', 0) or 0
        
        today_rows = query_db(DB_TRADING, f"""
            SELECT COALESCE(SUM(pnl), 0) as today_pnl
            FROM trades
            WHERE exit_price IS NOT NULL
              AND pnl IS NOT NULL
              AND symbol IN ({universe_list})
              AND DATE(exit_time) = DATE('now')
        """)
        if not today_rows or 'error' in today_rows[0]:
            raise ValueError('Today statistics unavailable')
        today_pnl = today_rows[0].get('today_pnl', 0)
        if any(not math.isfinite(float(v)) for v in [today_pnl, *r.values()] if v is not None):
            raise ValueError('Trade statistics contain nonfinite numbers')
        
        return {
            'valid': True,
            'total_trades': total,
            'wins': wins,
            'losses': losses,
            'realized_pnl': round(r.get('realized_pnl', 0), 2),
            'today_pnl': round(today_pnl, 2),
            'avg_win': round(r.get('avg_win', 0), 2),
            'avg_loss': round(r.get('avg_loss', 0), 2),
            'since_date': '08-15',
            'ledger_costs': _get_ledger_cost_totals(trade_symbols()),
        }
    except Exception as e:
        return {'valid': False, 'error': str(e)}


@app.route('/api/trade_stats')
def api_trade_stats():
    """聚合交易统计 (内存微缓存 3.0s)。"""
    data = get_cached('trade_stats', 3.0, _get_trade_stats_data)
    return jsonify(data), 200 if data.get('valid') else 503


@app.route('/api/health')
def api_health():
    """只读账本心跳；不再实例化会建表的历史 Python 引擎健康对象。"""
    rows = query_db(DB_TRADING, 'SELECT ts, equity FROM equity ORDER BY ts DESC LIMIT 1')
    if not rows or 'error' in rows[0]:
        return jsonify(valid=False, status='unavailable'), 503
    row = rows[0]
    dt = _normalize_ts_to_utc(row.get('ts'))
    age = (datetime.now(timezone.utc) - dt).total_seconds() if dt else None
    valid = (age is not None and 0 <= age <= 90
             and isinstance(row.get('equity'), (float, int))
             and math.isfinite(row['equity']) and row['equity'] >= 0)
    return jsonify(valid=valid, status='available' if valid else 'unavailable',
                   asof=row.get('ts'), source='equity ledger heartbeat'), 200 if valid else 503


def _evidence_json(raw):
    """Display only bounded strict JSON; duplicate/nonfinite values are corruption."""
    if not isinstance(raw, str) or len(raw.encode('utf-8')) > 1024 * 1024:
        raise ValueError('记录超出面板读取上限')
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('重复 JSON 键')
            result[key] = value
        return result
    def reject(value):
        raise ValueError('非法 JSON 数值: ' + value)
    data = json.loads(raw, object_pairs_hook=pairs, parse_constant=reject)
    def finite(value):
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError('非有限 JSON 数值')
        if isinstance(value, dict):
            for child in value.values():
                finite(child)
        elif isinstance(value, list):
            for child in value:
                finite(child)
    finite(data)
    if not isinstance(data, dict):
        raise ValueError('记录不是 JSON 对象')
    return data


@app.route('/api/account_evidence')
def api_account_evidence():
    """Bounded, single-snapshot ledger navigation, never a financial verifier.

    No external request, fallback scope, DDL, amount aggregation or risk mutation.
    Separate scopes remain separate and account addresses are not returned.
    """
    import hashlib
    import re
    now_ms = int(time.time() * 1000)
    sections = []
    conn = None
    try:
        conn = _open_readonly_db(DB_TRADING)
        conn.row_factory = sqlite3.Row
        conn.execute('BEGIN')
        labels = {
            'collector': '三源账户采集（查询遍历不代表财务完整）',
            'costs': '手续费侧账（未分配与版本修订）',
            'risk': '退出当时的风险决定依据（不追溯改写）',
        }
        source_names = {'userFillsByTime': 'FillFees', 'userFunding': 'Funding',
                        'userNonFundingLedgerUpdates': 'NonFunding'}
        for name, label in labels.items():
            section = {'label': label, 'available': False, 'records': []}
            try:
                if name == 'collector':
                    rows = conn.execute('SELECT scope,source,CASE WHEN length(CAST(payload AS BLOB))<=1048576 THEN payload END AS payload FROM account_evidence_collection_state ORDER BY scope,source LIMIT 31').fetchall()
                    if len(rows) > 30:
                        raise ValueError('账户范围数量超出显示上限')
                    for row in rows:
                        data = _evidence_json(row['payload'])
                        scope = _evidence_json(row['scope'])
                        if (data.get('scope') != scope or data.get('source') != source_names.get(row['source'])
                                or row['source'] not in source_names
                                or scope.get('network') not in ('mainnet', 'testnet')
                                or scope.get('abstraction') != 'unifiedAccount'):
                            raise ValueError('采集状态与账户范围不一致')
                        times = {key: data.get(key) for key in ('anchor_ms', 'observed_through_ms', 'next_start_ms', 'last_attempt_ms')}
                        if any(type(v) is not int or not 0 <= v <= now_ms for v in times.values()):
                            raise ValueError('采集状态时间无效或来自未来')
                        if not times['anchor_ms'] <= times['observed_through_ms'] <= times['next_start_ms']:
                            raise ValueError('采集遍历时间顺序无效')
                        if type(data.get('revision')) is not int or data['revision'] < 0:
                            raise ValueError('采集版本无效')
                        batches = conn.execute('SELECT COUNT(*),MAX(collected_at) FROM account_evidence_batches WHERE scope=? AND source=?', (row['scope'], row['source'])).fetchone()
                        events = conn.execute('SELECT COUNT(*) FROM account_evidence_events WHERE scope=? AND source=?', (row['scope'], row['source'])).fetchone()[0]
                        section['records'].append({'scope_id': hashlib.sha256(row['scope'].encode()).hexdigest()[:16],
                            'source': row['source'], 'revision': data['revision'], **times,
                            'stored_batches': batches[0], 'last_batch_at': batches[1], 'identified_events': events,
                            'financial_coverage': '未证明', 'principal_consumption': '未启用' if row['source'] == 'userNonFundingLedgerUpdates' else '不适用'})
                elif name == 'costs':
                    section['total_heads'] = conn.execute('SELECT COUNT(*) FROM account_cost_heads').fetchone()[0]
                    section['total_revisions'] = conn.execute('SELECT COUNT(*) FROM account_cost_revisions').fetchone()[0]
                    rows = conn.execute('SELECT h.scope,h.lifecycle_id,h.revision,h.input_digest,h.last_attempt_ms,CASE WHEN length(CAST(h.payload AS BLOB))<=1048576 THEN h.payload END AS payload,CASE WHEN length(CAST(r.payload AS BLOB))<=1048576 THEN r.payload END AS revision_payload,r.input_digest AS revision_digest FROM account_cost_heads h LEFT JOIN account_cost_revisions r ON h.scope=r.scope AND h.lifecycle_id=r.lifecycle_id AND h.revision=r.revision ORDER BY h.last_attempt_ms DESC,h.scope,h.lifecycle_id LIMIT 20').fetchall()
                    for row in rows:
                        if (not isinstance(row['scope'], str) or len(row['scope']) > 4096
                                or not isinstance(row['lifecycle_id'], str) or not 1 <= len(row['lifecycle_id']) <= 256):
                            raise ValueError('成本身份无效')
                        if row['payload'] != row['revision_payload'] or row['input_digest'] != row['revision_digest'] or not re.fullmatch('[0-9a-fA-F]{64}', row['input_digest'] or ''):
                            raise ValueError('成本当前头与历史修订不一致')
                        data = _evidence_json(row['payload'])
                        if data.get('status') not in ('Unallocated', 'FeesOnly') or type(row['revision']) is not int or row['revision'] <= 0:
                            raise ValueError('不支持的成本状态或版本')
                        if data['status'] == 'FeesOnly':
                            if (not isinstance(data.get('slices'), list)
                                    or any(type(data.get(k)) not in (float, int) for k in ('opening_fee', 'remaining_opening_fee'))):
                                raise ValueError('成本金额或切片结构无效')
                        elif not isinstance(data.get('reason'), str) or not data['reason'].strip():
                            raise ValueError('缺少未分配原因')
                        section['records'].append({'scope_id': hashlib.sha256(row['scope'].encode()).hexdigest()[:16],
                            'lifecycle_id': row['lifecycle_id'], 'revision': row['revision'],
                            'stored_status': data['status'], 'reason': data.get('reason'),
                            'opening_fee': data.get('opening_fee'), 'remaining_opening_fee': data.get('remaining_opening_fee'),
                            'exit_slices': len(data.get('slices', [])), 'last_attempt_ms': row['last_attempt_ms'],
                            'verification': '仅核对存储头与修订一致，未独立复验财务归属'})
                    section['limit'] = 20
                else:
                    section['total_records'] = conn.execute('SELECT COUNT(*) FROM risk_decision_audit').fetchone()[0]
                    rows = conn.execute('SELECT trade_id,CASE WHEN length(CAST(payload AS BLOB))<=1048576 THEN payload END AS payload,sha256 FROM risk_decision_audit ORDER BY rowid DESC LIMIT 20').fetchall()
                    for row in rows:
                        if not isinstance(row['trade_id'], str) or not 1 <= len(row['trade_id']) <= 256:
                            raise ValueError('风险交易身份无效')
                        if not isinstance(row['payload'], str) or hashlib.sha256(row['payload'].encode()).hexdigest() != row['sha256']:
                            raise ValueError('风险依据摘要不一致')
                        data = _evidence_json(row['payload'])
                        trade = data.get('trade')
                        if (type(data.get('version')) is not int or data['version'] != 1
                                or not isinstance(trade, dict) or trade.get('trade_id') != row['trade_id']):
                            raise ValueError('不支持的风险依据版本')
                        section['records'].append({'trade_id': row['trade_id'], 'version': data['version'],
                            'decided_at': data.get('decided_at'), 'gross_pnl': data.get('gross_pnl'),
                            'cost_input': data.get('cost_input'), 'transition': data.get('transition'),
                            'mode': data.get('mode'), 'verification': '仅核对存储摘要，保留原决定'})
                    section['limit'] = 20
                section['available'] = True
                if not section['records']:
                    section['note'] = '当前无记录，不代表已核实完整历史或零费用'
            except (sqlite3.Error, ValueError, TypeError, KeyError, RecursionError):
                section['records'] = []
                section['error'] = '表缺失、记录损坏或结构不受支持；本项未知'
            sections.append(section)
        return jsonify(valid=True, queried_at=datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'),
                       sections=sections, risk_eligible=False, nav_active=False)
    except sqlite3.Error:
        return jsonify(valid=False, error='账户证据数据库不可用'), 503
    finally:
        if conn is not None:
            conn.close()


def _get_factors_data():
    """momentum_breakout 实时信号状态数据提取器 (带缓存)。"""
    from trading.signal_builder import build_breakout_opening_signal

    results = []
    conn = None
    try:
        now_utc = datetime.now(timezone.utc)
        current_1h_start = now_utc.replace(minute=0, second=0, microsecond=0)

        conn = _open_readonly_db(DB_ALPHA, timeout=5)
        conn.execute("PRAGMA query_only = ON")
        factor = FactorRegistry.get(CURRENT_VERSION.factor)
        for symbol in pool_symbols():  # v6.2: 信号面板随池轮换
            ohlcv_raw = pd.read_sql_query(
                "SELECT ts, symbol, open, high, low, close FROM ohlcv_1h "
                "WHERE symbol=? ORDER BY ts DESC LIMIT 200", conn, params=(symbol,))

            latest_time = _normalize_ts_to_utc(ohlcv_raw.iloc[0]['ts']) if not ohlcv_raw.empty else None
            latest_age = (now_utc - latest_time).total_seconds() if latest_time else None
            if latest_age is None or not 0 <= latest_age <= 150 * 60:
                results.append({'symbol': symbol, 'signal': 'UNKNOWN', 'valid': False, 'bar': '--'})
                continue

            if factor:
                if ohlcv_raw is not None and not ohlcv_raw.empty:
                    ohlcv_raw = ohlcv_raw.sort_values('ts').reset_index(drop=True)
                sig = factor.compute_signal(symbol, ohlcv_raw, params=CURRENT_VERSION.factor_params)
                if sig:
                    results.append({
                        'symbol': symbol,
                        'signal': sig.direction.name,
                        'sl_price': round(sig.sl_price or 0, 4),
                        'bar': str(sig.timestamp)[:16],
                        'factor': factor.name,
                    })
                else:
                    results.append({'symbol': symbol, 'signal': 'FLAT', 'sl_price': 0, 'bar': '--', 'factor': factor.name})
                continue

            d = build_breakout_opening_signal(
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
        print(f"Error in _get_factors_data: {e}")
        try:
            conn.close()
        except Exception:
            pass
        results.clear()
        for symbol in pool_symbols():
            results.append({'symbol': symbol, 'signal': 'UNKNOWN', 'valid': False, 'bar': '--'})
    finally:
        if conn is not None:
            conn.close()

    return results


@app.route('/api/factors')
def api_factors():
    """momentum_breakout 实时信号状态 (内存微缓存 1.5s)。"""
    return jsonify(get_cached('factors', 1.5, _get_factors_data))


@app.route('/api/price_history')
def api_price_history():
    """近 48 根 1H close — breakout 面板价格趋势图。"""
    results = {}
    for sym in pool_symbols():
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
    cpu = mem = disk_pct = None
    try:
        import psutil
        cpu = psutil.cpu_percent()
        mem = psutil.virtual_memory().percent
        total, used, _ = shutil.disk_usage('/')
        disk_pct = round(used / total * 100, 1)
    except (ImportError, OSError, RuntimeError, ValueError):
        pass

    # Shared cash-market calendar; independent of frozen strategy windows.
    try:
        from config.market_calendar import market_clock
        calendar = market_clock(datetime.now(timezone.utc))
        us_market = calendar['markets']['US']['state']
        us_market = 'CLOSED' if us_market == 'PRE' else us_market
    except (ValueError, KeyError, ImportError, OSError):
        calendar = None
        us_market = 'UNKNOWN'

    # One bounded metadata request; there is no dca service in the active runtime.
    services = collect_services()

    runtime = build_runtime_status(_DATA_DIR, DB_TRADING, DB_ALPHA, UNIVERSE_DB)
    gate = next(row for row in runtime['checks'] if row['id'] == 'gate')
    services.append({
        'name': 'breadth-gate',
        'status': 'on' if gate['status'] == 'blocked' else 'off' if gate['status'] == 'ok' else 'none',
        'memory_mb': None,
        'gate_b': f"{gate['breadth'] * 100:.0f}%" if 'breadth' in gate else '',
        'gate_day': gate.get('day', ''),
        'gate_asof': gate.get('at'),
        'needs_human': gate.get('needs_human', False),
    })

    return jsonify({
        'cpu_pct': cpu,
        'mem_pct': mem,
        'disk_pct': disk_pct,
        'us_market': us_market,
        'calendar': calendar,
        'services': services,
        'runtime': runtime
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
        conn = None
        try:
            conn = _open_readonly_db(path, timeout=5)
            conn.execute("PRAGMA query_only = ON")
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
        finally:
            if conn is not None:
                conn.close()
        dbs.append({
            'name': name,
            'size_mb': size_mb,
            'tables': tables
        })
    return jsonify(dbs)


def _get_market_radar_data():
    """momentum_breakout 标的市场雷达数据提取器 (带缓存)。"""
    radar = []
    conn = None
    try:
        conn = _open_readonly_db(DB_ALPHA, timeout=5)
        conn.execute("PRAGMA query_only = ON")
        now_utc = datetime.now(timezone.utc)
        current_1h_start = now_utc.replace(minute=0, second=0, microsecond=0)
        for s in pool_symbols():
            df = pd.read_sql(
                "SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
                "WHERE symbol=? ORDER BY ts DESC LIMIT 30", conn, params=(s,))
            if df.empty:
                continue
            df = df.iloc[::-1].reset_index(drop=True)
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
        radar = [{'error': str(e)}]
    finally:
        if conn is not None:
            conn.close()
    return radar


@app.route('/api/market_radar')
def api_market_radar():
    """momentum_breakout 标的市场雷达 (内存微缓存 1.5s)。"""
    return jsonify(get_cached('market_radar', 1.5, _get_market_radar_data))


def _get_breaker_state():
    rows = query_db(DB_TRADING, "SELECT key, value FROM shadow_state WHERE key IN ('kill_switch_stopped', 'kill_switch_reason', 'consecutive_losses', 'peak_equity', 'day_start_equity', 'daily_anchor_day')")
    if not rows or 'error' in rows[0]:
        raise ValueError('Breaker state unavailable')
    values = {r['key']: r['value'] for r in rows}
    if values.get('kill_switch_stopped') not in ('0', '1'):
        raise ValueError('Breaker stopped state missing or invalid')
    losses = int(values['consecutive_losses'])
    peak = float(values['peak_equity'])
    anchor = float(values['day_start_equity'])
    if losses < 0 or not np.isfinite(peak) or not np.isfinite(anchor) or peak < 0 or anchor < 0:
        raise ValueError('Breaker risk values invalid')
    from backtest.presets import get_profile
    limits = get_profile('live_hl')
    return {'max_drawdown_pct': limits['max_drawdown_limit'],
            'max_consecutive_losses': limits['consecutive_loss_limit'],
            'max_daily_loss_pct': limits['daily_loss_limit'],
            'cooldown_hours': limits['cooldown_hours'],
            'is_stopped': values['kill_switch_stopped'] == '1',
            'stop_reason': values.get('kill_switch_reason', ''),
            'consecutive_losses': losses, 'peak_equity': peak,
            'day_start_equity': anchor, 'daily_anchor_day': values.get('daily_anchor_day')}


@app.route('/api/risk_status')
def api_risk_status():
    """Unavailable/stale ledger evidence must never be shown as a normal funded account."""
    try:
        state = _get_breaker_state()
        rows = query_db(DB_TRADING, "SELECT ts, equity FROM equity ORDER BY ts DESC LIMIT 1")
        if not rows or 'error' in rows[0]:
            raise ValueError('Latest equity unavailable')
        latest = rows[0]
        asof = datetime.strptime(latest['ts'], '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - asof).total_seconds()
        if age < -5 or age > 90:
            raise ValueError('Latest equity stale or future-dated')
        equity = float(latest['equity'])
        if not np.isfinite(equity) or equity < 0:
            raise ValueError('Latest equity invalid')
        peak = state['peak_equity']
        anchor = state['day_start_equity']
        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        if state['daily_anchor_day'] != today:
            raise ValueError('Daily risk anchor is stale or missing')
        dd = max(0.0, (peak - equity) / peak * 100) if peak > 0 else 0.0
        loss = max(0.0, (anchor - equity) / anchor * 100) if anchor > 0 else 0.0
        events = query_db(DB_TRADING, "SELECT timestamp as ts, event_type, data as detail FROM event_log WHERE event_type='circuit_breaker' ORDER BY timestamp DESC LIMIT 5")
        return jsonify({'valid': True, 'status': 'available', 'asof': latest['ts'],
            'is_stopped': state['is_stopped'], 'stop_reason': state['stop_reason'],
            'peak_equity': peak, 'current_equity': equity, 'drawdown_pct': round(dd, 2),
            'consecutive_losses': state['consecutive_losses'], 'max_consecutive_losses': 6,
            'daily_loss_pct': round(loss, 2), 'daily_pnl_pct': round(-loss, 2),
            'max_drawdown_pct': 10.0, 'max_daily_loss_pct': 5.0,
            'recent_cb_events': events if not events or 'error' not in events[0] else [],
            'events_valid': not events or 'error' not in events[0]})
    except (KeyError, TypeError, ValueError, OverflowError) as e:
        return jsonify({'valid': False, 'status': 'unavailable', 'error': str(e),
                        'is_stopped': None, 'current_equity': None, 'peak_equity': None}), 503


@app.route('/api/engine_config')
def api_engine_config():
    """Return a repository declaration; no process configuration is inferred."""
    try:
        from backtest.strategy_profiles_generated import get_engine_config
        account = os.getenv('HL_MASTER_ADDRESS') or os.getenv('HL_ACCOUNT_ADDRESS') or ''
        return jsonify(get_engine_config(account))
    except Exception as e:
        return jsonify({
            'schema_version': 1, 'valid': False, 'status': 'unavailable',
            'configuration_source': 'unknown', 'runtime_verified': False,
            'definition': None,
            'runtime': {'status': 'unverified', 'asof': None, 'process_build_id': None},
            'error': f'profile declaration unavailable: {e}',
        }), 500


# ===== POOL / ROTATION / UNIVERSE (v6.1 2026-08-23: 选股桥接可视化) =====
UNIVERSE_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'universe', 'universe.db')
STOCK_PERP_DB = os.path.join(_DATA_DIR, 'hyperliquid_1h.db')
if not _EXPLICIT_DATA_DIR and not os.path.exists(STOCK_PERP_DB):
    STOCK_PERP_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'hyperliquid_1h.db')
if not _EXPLICIT_DATA_DIR and not os.path.exists(STOCK_PERP_DB):
    STOCK_PERP_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'stock_perp.db')


def _age_hours(ts_str):
    """'YYYY-MM-DD HH:MM:SS' / ISO'T' 格式 → 距今小时数; 失败 None"""
    try:
        s = str(ts_str).replace('T', ' ')[:19]
        t = datetime.strptime(s, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
        return round((datetime.now(timezone.utc) - t).total_seconds() / 3600, 1)
    except Exception:
        return None


def _age_hours_ms(ts_ms):
    try:
        return round((datetime.now(timezone.utc).timestamp() - float(ts_ms) / 1000) / 3600, 1)
    except Exception:
        return None


def _candle_update_info(ts_str, synced_at=None):
    """从 1H K 线或 feed_sync_meta 解析实际更新时刻及距今时长 (解决 1H K线天然包含60m跨度引起的视觉延迟假象)"""
    now_dt = datetime.now(timezone.utc)
    if synced_at:
        try:
            s_dt = datetime.strptime(str(synced_at)[:19], '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
            diff_sec = max(0, int((now_dt - s_dt).total_seconds()))
            diff_min = diff_sec // 60
            ago_str = f"{diff_min}m前" if diff_min < 60 else f"{round(diff_sec/3600, 1)}h前"
            update_time = s_dt.strftime('%H:%M')
            return {
                'update_time': update_time,
                'ago_str': ago_str,
                'diff_min': diff_min,
                'display': f"{update_time}({ago_str})"
            }
        except Exception:
            pass

    if not ts_str:
        return {'update_time': '--', 'ago_str': '--', 'diff_min': None, 'display': '--'}

    try:
        s = str(ts_str).replace('T', ' ')[:19]
        open_dt = datetime.strptime(s, '%Y-%m-%d %H:%M:%S').replace(tzinfo=timezone.utc)
        # 1H K 线闭合时刻 = 开盘时刻 + 1小时
        close_dt = open_dt + timedelta(hours=1)
        diff_sec = max(0, int((now_dt - close_dt).total_seconds()))
        diff_min = diff_sec // 60
        ago_str = f"{diff_min}m前" if diff_min < 60 else f"{round(diff_sec/3600, 1)}h前"
        update_time = close_dt.strftime('%H:%M')
        return {
            'update_time': update_time,
            'ago_str': ago_str,
            'diff_min': diff_min,
            'display': f"{update_time}({ago_str})"
        }
    except Exception:
        return {'update_time': '--', 'ago_str': '--', 'diff_min': None, 'display': '--'}


@app.route('/api/pool')
def api_pool():
    """交易池/桥接/轮换/双库新鲜度 — universe→trading 全链可视化 (2026-08-23)"""
    import json as _json
    from datetime import timedelta
    out = {'timestamp': datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}

    # 1. 引擎交易池 (桥接写入 pool_symbols, 引擎重启时装载)
    pool = []
    for r in query_db(DB_TRADING, 'SELECT symbol, config, updated_at FROM pool_symbols'):
        if 'error' in r:
            break  # 表不存在 = 新账本未桥接, 走代码默认池
        try:
            d = _json.loads(r['config'])
            w = d.get('weight')
            pool.append({'symbol': r['symbol'], 'weight': w,
                         'weight_pct': round(float(w) * 100) if w is not None else None,
                         'session': 'KR' if _is_korean_symbol(r['symbol']) else 'US',
                         'step_size': d.get('step_size'), 'min_qty': d.get('min_qty'),
                         'price_precision': d.get('price_precision'),
                         'source': d.get('_source', 'default'),
                         'bridged_at': r['updated_at']})
        except Exception:
            continue
    out['pool'] = pool
    out['pool_source'] = f'bridge v2 Top{len(pool)}' if pool else '未知 / 未桥接'

    # Membership drives live quotes; unrelated whole-market statistics must not
    # hold that response. The full legacy route remains available to the pool tab.
    if request.args.get('details') == '0':
        out['details_loaded'] = False
        return jsonify(out)
    out['details_loaded'] = True

    # 2. 引擎上次重启时点 (= 池装载时点)
    try:
        r = subprocess.run(['systemctl', 'show', 'xnlh-real', '--property=ActiveEnterTimestamp'],
                           capture_output=True, text=True, timeout=5)
        out['engine_restarted_at'] = r.stdout.strip().split('=', 1)[-1].strip()
    except Exception:
        out['engine_restarted_at'] = ''

    # 3. 轮换日程: next = 第一个 ≥ last+14d 的周二 (cron 只在周二跑)
    rot = {'interval_days': 14, 'cron': '周二 12:00 UTC 选股管线 → 12:30 UTC 引擎自动重载'}
    try:
        kv = {r['k']: r['v'] for r in
              query_db(UNIVERSE_DB, 'SELECT k AS k, v AS v FROM kv') if 'error' not in r}
        rot['last'] = kv.get('last_rotation_date', '')
        if rot['last']:
            last_date = datetime.strptime(rot['last'], '%Y-%m-%d').date()
            # 如果上次轮换不是周二(例如周三手动轮换), 向前回溯到当周周二作为轮换基准原点
            base_tue = last_date - timedelta(days=(last_date.weekday() - 1) % 7)
            d0 = base_tue + timedelta(days=14)
            while d0.weekday() != 1:  # Tuesday
                d0 += timedelta(days=1)
            rot['next'] = d0.isoformat()
            rot['days_until'] = (d0 - datetime.now(timezone.utc).date()).days
    except Exception:
        pass
    out['rotation'] = rot

    # 4. universe 状态分布 + 生产池最新评分
    try:
        out['universe_states'] = [r for r in query_db(
            UNIVERSE_DB, 'SELECT state, COUNT(*) AS n FROM symbols GROUP BY state') if 'error' not in r]
    except Exception:
        out['universe_states'] = []
    prod = []
    pool_syms = [p['symbol'] for p in pool]
    if pool_syms:
        # T-73 (2026-09-20): 池内是清洁符号 (ARM / SAMSUNG), 而 asset_scores 存 HL 形态
        # (XYZ-ARM / XYZ-SMSN), 且含**别名映射** (SAMSUNG→SMSN)。
        # 原实现只拼 'USDT' 后缀 → 命中 0 条, 全靠下面 state='PRODUCTION' 的 fallback 兜底;
        # 一旦 symbols 表的 PRODUCTION 状态与实际池子不同步, 面板就会显示**别的标的**的期望。
        # 故改用项目统一的 SymbolResolver 生成候选, 而非手工拼前缀。
        try:
            from quant.hl.symbols import get_symbol_resolver
            _res = get_symbol_resolver()
        except Exception:
            _res = None
        hl_syms = []
        if _res is not None:
            for s in pool_syms:
                try:
                    hl_syms.append(_res.to_hl_symbol(s))
                except Exception:
                    pass
        match_syms = list(dict.fromkeys(
            pool_syms + [s + 'USDT' for s in pool_syms] + hl_syms))
        p_holders = ','.join(['?'] * len(match_syms))
        sql = f'''
            SELECT a.symbol, a.eval_date AS ed, a.quality_score AS q,
                   a.expectancy_30d AS exp, a.lifecycle AS lc
            FROM asset_scores a
            WHERE a.symbol IN ({p_holders})
              AND a.eval_date = (SELECT MAX(eval_date) FROM asset_scores WHERE symbol = a.symbol)
        '''
        seen = set()
        for r in query_db(UNIVERSE_DB, sql, tuple(match_syms)):
            if 'error' in r:
                break
            raw = r['symbol']
            clean_sym = raw.replace('USDT', '')
            if _res is not None and raw.startswith('XYZ-'):
                try:
                    clean_sym = _res.from_hl_symbol(raw)
                except Exception:
                    pass
            if clean_sym in seen:
                continue
            seen.add(clean_sym)
            r['sym'] = clean_sym
            prod.append(r)
    if not prod:
        for r in query_db(UNIVERSE_DB, '''
                SELECT s.base_asset AS sym, a.eval_date AS ed, a.quality_score AS q,
                       a.expectancy_30d AS exp, a.lifecycle AS lc
                FROM symbols s
                JOIN asset_scores a ON (a.symbol = s.symbol OR a.symbol = s.base_asset)
                WHERE s.state='PRODUCTION'
                  AND a.eval_date = (SELECT MAX(eval_date) FROM asset_scores
                                     WHERE symbol = s.symbol OR symbol = s.base_asset)'''):
            if 'error' in r:
                break
            prod.append(r)
    out['production'] = prod

    # 5. 双库新鲜度 (alpha_os 池内标的 / stock_perp 选股库)
    syms = [p['symbol'] for p in pool] or ['SNDK', 'SPCX']
    fresh = []
    for s in syms:
        r = query_db(DB_ALPHA, 'SELECT MAX(ts) AS m FROM ohlcv_1h WHERE symbol=?', (s,))
        m = r[0].get('m') if r and 'error' not in r[0] else None

        # 优先读取物理入库记录
        meta_r = query_db(DB_ALPHA, 'SELECT synced_at FROM feed_sync_meta WHERE symbol=?', (s,))
        synced_at = meta_r[0].get('synced_at') if meta_r and 'error' not in meta_r[0] else None

        uinfo = _candle_update_info(m, synced_at=synced_at)
        fresh.append({
            'symbol': s,
            'max_ts': m,
            'age_h': _age_hours(m),
            'update_time': uinfo['update_time'],
            'ago_str': uinfo['ago_str'],
            'diff_min': uinfo['diff_min'],
            'display': uinfo['display'],
        })
    out['alpha_freshness'] = fresh
    # hyperliquid_1h.db 是 hl-sync 拉取的**全市场**库 (含 crypto 与 builder dex 永续);
    # 选股实际只消费其中的 HIP-2 股票代币 (XYZ- 前缀, ~104 只)。原实现把
    # COUNT(DISTINCT symbol) 整体当作"选股库标的数"展示 (370), 与真实选股范围
    # 相差 3 倍有余, 且被误读为"分库没生效" (T-61)。
    # 现拆双口径: symbols = 股票口径 (面板主显), symbols_all = 全市场容量 (副显)。
    sp = {'valid': False, 'status': 'unavailable',
          'error': f'Historical candle data unavailable: {STOCK_PERP_DB}',
          'max_age_h': None, 'symbols': None, 'symbols_all': None}
    r = query_db(STOCK_PERP_DB,
                 "SELECT MAX(ts) AS m, COUNT(DISTINCT symbol) AS n, "
                 "COUNT(DISTINCT CASE WHEN symbol LIKE 'XYZ-%' THEN symbol END) AS n_stock "
                 "FROM ohlcv_1h")
    if r and 'error' not in r[0] and r[0].get('m') is not None:
        row = r[0]
        sp = {'valid': True, 'status': 'available',
              'max_age_h': _age_hours(row['m']),
              'symbols': row.get('n_stock') or row['n'],
              'symbols_all': row['n']}
    else:
        r = query_db(STOCK_PERP_DB, "SELECT MAX(ts) AS m, COUNT(DISTINCT symbol) AS n FROM ohlcv WHERE interval='1h'")
        if r and 'error' not in r[0] and r[0].get('m') is not None:
            sp = {'valid': True, 'status': 'available',
                  'max_age_h': _age_hours_ms(r[0]['m']), 'symbols': r[0]['n'],
                  'symbols_all': r[0]['n']}
    out['stock_perp'] = sp

    # 6. 上次引擎自动重载日志
    try:
        p = os.path.join(os.environ['XNLH_DATA_DIR'], 'logs', 'engine_restart.log')
        if os.path.exists(p):
            lines = open(p, encoding='utf-8', errors='replace').read().strip().splitlines()
            out['last_reload_log'] = lines[-1][:120] if lines else ''
    except Exception:
        pass
    return jsonify(out)


def validate_dashboard_environment():
    """Both WSGI and development entrypoints enforce the same credential boundary."""
    if not os.environ.get('DASHBOARD_USER') or not os.environ.get('DASHBOARD_PASS'):
        raise SystemExit('Refusing to start dashboard without explicit credentials')
    # 2026-09-30 运行时护栏: 面板是只读渲染进程, 绝不该持有任何交易凭钥。
    # 代码层面已保证只 load .env.dashboard + Flask 隐式 load_dotenv 关掉, 但那是
    # 静态证据; 这里在启动时直接检查 os.environ (含运行期 load_dotenv 写入的变量,
    # /proc/<pid>/environ 看不到这部分), 出现私钥/token 名字就**拒绝启动**并大声失败,
    # 而不是悄悄把凭据带进一个对全网开放的进程。
    _FORBIDDEN_ENV = (
        'HL_AGENT_PRIVATE_KEY',   # Agent 委托签名私钥 (可下单)
        'HL_MASTER_SECRET',
        'API_SECRET', 'BINANCE_API_SECRET', 'BINANCE_API_KEY', 'OKX_API_SECRET',
        'TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID',
        'XNLH_TESTNET_KEY', 'XNLH_TESTNET_SECRET',
    )
    _found = [k for k in _FORBIDDEN_ENV if os.environ.get(k)]
    # T-OPS-21 (2026-10-06): 上面那份是**变量名**黑名单 — 换个不认识的名字就漏。
    # 这里补一条**值形态**判据: 私钥/token 的典型形态是 64 位十六进制 (EVM 私钥
    # 无论带不带 0x 前缀), Telegram bot token 是 <digits>:<30+ 位混合>。
    # 判据与变量名无关, 命中同样拒绝启动。
    # 先查值形态再查名字: 值形态更严 (漏报代价 = 凭据进公网进程), 先命中先报。
    import re as _re
    _HEX64 = _re.compile(r'^(0x)?[0-9a-fA-F]{64}$')
    _TG_TOKEN = _re.compile(r'^\d{6,}:[A-Za-z0-9_-]{30,}$')
    _shape_hits = []
    for _k, _v in os.environ.items():
        if not _v or len(_v) > 128:
            continue
        if _HEX64.match(_v) or _TG_TOKEN.match(_v):
            _shape_hits.append(_k)
    if _shape_hits:
        raise SystemExit(
            'Refusing to start dashboard: values matching credential shapes (64-hex / '
            'telegram-token) found in environment variables: ' + ', '.join(sorted(_shape_hits))
            + ' — 面板只读渲染, 不得持有私钥/token。变量名不在黑名单内也拦 (T-OPS-21)。'
        )
    if _found:
        raise SystemExit(
            'Refusing to start dashboard: trading credentials present in environment: '
            + ', '.join(sorted(_found))
            + ' — 面板只读渲染, 不得持有私钥/token。请检查 app.py 的 load_dotenv 调用'
              '与 systemd unit 的 Environment/EnvironmentFile, 确认只加载 .env.dashboard。'
        )


def create_production_app():
    try:
        validate_dashboard_environment()
    except SystemExit as error:
        # Gunicorn treats SystemExit(1) as a restartable worker exit. A failed
        # application load must instead terminate boot rather than loop forever.
        raise RuntimeError(str(error)) from None
    return app


if __name__ == '__main__':
    validate_dashboard_environment()
    # 2026-09-30: Flask 的 app.run() 内部会调 flask.cli.load_dotenv(), 默认读取
    # 当前工作目录的 .env (即 /opt/xnlh/.env, 含 HL_AGENT_PRIVATE_KEY)。这会绕过
    # app.py 只为面板加载 .env.dashboard 的设计, 把私钥重新读进面板进程内存。
    # 用 Flask 官方参数 load_dotenv=False 关掉 (flask 3.1.3 已确认签名含该参数,
    # inspect.signature(Flask.run) 验证过)。不 monkeypatch flask.cli.load_dotenv ——
    # 那是改第三方库内部实现, 升级后可能静默失效。
    host = os.environ.get('DASHBOARD_HOST', '0.0.0.0')
    port = int(os.environ.get('DASHBOARD_PORT', 5002))
    app.run(host=host, port=port, debug=False, load_dotenv=False, threaded=True)

