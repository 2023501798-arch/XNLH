"""
DCA Dashboard — Flask Web 服务

端点:
  GET /              → 面板页面
  GET /api/overview  → 系统概览
  GET /api/positions → 持仓详情
  GET /api/equity    → 资金曲线
  GET /api/buys      → 买入记录
  GET /api/health    → 健康检查
"""

import os
import time
import json
import logging
import threading
from datetime import datetime
from pathlib import Path
from collections import deque
from functools import wraps
from flask import Flask, jsonify, send_from_directory, request

from config import DASHBOARD_PORT, BASE_DIR, DAILY_AMOUNT_RMB, DIP_AMOUNT_RMB, DAILY_QTY, DIP_QTY, LEVERAGE, LOG_DIR

logger = logging.getLogger('dca.dashboard')

# 引擎和 tracker 引用（由 run.py 设置）
_engine = None
_tracker = None

app = Flask(__name__, static_folder=str(BASE_DIR / 'dashboard'))
# 抑制 Flask 请求日志，避免与 dca logger 重复
app.logger.setLevel(logging.WARNING)
logging.getLogger('werkzeug').setLevel(logging.WARNING)


def set_engine(engine):
    global _engine
    _engine = engine
    # 持久化首次启动时间
    if 'first_start_ts' not in engine.state:
        engine.state['first_start_ts'] = time.time()
        engine._save_state()


def set_tracker(tracker):
    global _tracker
    _tracker = tracker


def _uptime_str() -> str:
    """格式化运行时长 (基于持久化的首次启动时间)"""
    if _engine and 'first_start_ts' in _engine.state:
        start = _engine.state['first_start_ts']
    else:
        start = time.time()
    elapsed = int(time.time() - start)
    days = elapsed // 86400
    hours = (elapsed % 86400) // 3600
    minutes = (elapsed % 3600) // 60
    if days > 0:
        return f"{days}d {hours}h {minutes}m"
    elif hours > 0:
        return f"{hours}h {minutes}m"
    else:
        return f"{minutes}m"


def _uptime_seconds() -> int:
    """运行秒数"""
    if _engine and 'first_start_ts' in _engine.state:
        return int(time.time() - _engine.state['first_start_ts'])
    return 0


# ── 页面 ─────────────────────────────────────────

@app.route('/')
def index():
    return send_from_directory(str(BASE_DIR / 'dashboard'), 'index.html')


@app.route('/bg.jpg')
def bg_image():
    return send_from_directory(str(BASE_DIR / 'dashboard'), 'bg.jpg')


# ── Summary 缓存 (减少 OKX API 调用) ──────────────

_cached_summary = None
_cached_ts = 0
_cache_lock = threading.Lock()


def _get_summary():
    global _cached_summary, _cached_ts
    with _cache_lock:
        if time.time() - _cached_ts > 30:
            try:
                _cached_summary = _engine.get_summary()
            except Exception as e:
                logger.error(f"获取摘要失败: {e}")
                if _cached_summary is not None:
                    return _cached_summary
                return {}
            _cached_ts = time.time()
        return _cached_summary


# ── API 端点 ─────────────────────────────────────

@app.route('/api/overview')
def api_overview():
    """系统概览"""
    if not _engine:
        return jsonify({'error': 'engine not ready'}), 503

    summary = _get_summary()
    state = _engine.state

    total_cost = sum(s['total_cost_usdt'] for s in summary.values())
    total_value = sum(s['market_value'] for s in summary.values())
    total_pnl = total_value - total_cost
    total_pnl_pct = total_pnl / total_cost if total_cost > 0 else 0

    paused = (BASE_DIR / 'state' / 'paused').exists()
    return jsonify({
        'uptime': _uptime_str(),
        'uptime_seconds': _uptime_seconds(),
        'total_invested_rmb': state.get('total_invested_rmb', 0),
        'total_cost_usdt': total_cost,
        'total_buys': state.get('total_buys', 0),
        'total_value_usdt': total_value,
        'total_pnl_usdt': total_pnl,
        'total_pnl_pct': total_pnl_pct,
        'mode': 'live',
        'paused': paused,
        'last_updated': time.strftime('%Y-%m-%d %H:%M:%S'),
    })


@app.route('/api/positions')
def api_positions():
    """持仓详情"""
    if not _engine:
        return jsonify({'error': 'engine not ready'}), 503

    summary = _get_summary()
    state = _engine.state

    positions = []
    for asset, s in summary.items():
        asset_state = state['assets'].get(asset, {})
        ref_price = asset_state.get('ref_price', 0)
        last_buy_ts = asset_state.get('last_buy_ts', 0)
        last_buy_date = time.strftime('%Y-%m-%d %H:%M', time.localtime(last_buy_ts)) if last_buy_ts else ''
        is_dip = s['current_price'] < ref_price if ref_price > 0 else False

        positions.append({
            'asset': asset,
            'current_price': s['current_price'],
            'avg_price': s['avg_price'],
            'total_size': s['total_size'],
            'total_cost_usdt': s['total_cost_usdt'],
            'market_value': s['market_value'],
            'pnl_usdt': s['pnl_usdt'],
            'pnl_pct': s['pnl_pct'],
            'buy_count': s['buy_count'],
            'ref_price': ref_price,
            'last_buy_date': last_buy_date,
            'is_dip': is_dip,
            'next_buy_rmb': DIP_AMOUNT_RMB if is_dip else DAILY_AMOUNT_RMB,
            'daily_qty': DAILY_QTY,
            'dip_qty': DIP_QTY,
            'leverage': LEVERAGE,
        })

    return jsonify({'positions': positions})


@app.route('/api/equity')
def api_equity():
    """资金曲线数据"""
    if not _tracker:
        return jsonify({'data': []})

    data = _tracker.get_data(limit=2000)
    # 转为前端需要的格式
    equity_history = []
    for d in data:
        equity_history.append({
            'date': d['time'],
            'equity': d['equity'],
        })

    return jsonify({'data': equity_history})


@app.route('/api/buys')
def api_buys():
    """买入记录"""
    if not _engine:
        return jsonify({'error': 'engine not ready'}), 503

    state = _engine.state
    all_buys = []

    for asset, asset_state in state.get('assets', {}).items():
        for buy in asset_state.get('buys', []):
            all_buys.append({
                'asset': asset,
                'time': buy.get('time', ''),
                'price': buy.get('price', 0),
                'size': buy.get('size', 0),
                'cost_usdt': buy.get('cost_usdt', 0),
                'cost_rmb': buy.get('cost_rmb', 0),
                'reason': buy.get('reason', ''),
                'order_id': buy.get('order_id', ''),
            })

    # 按时间倒序
    all_buys.sort(key=lambda x: x['time'], reverse=True)
    return jsonify({'buys': all_buys})


@app.route('/api/funding')
def api_funding():
    """资金费率信息"""
    if not _engine:
        return jsonify({'error': 'engine not ready'}), 503

    summary = _get_summary()
    state = _engine.state

    funding_data = []
    for asset, s in summary.items():
        asset_state = state['assets'].get(asset, {})
        funding_data.append({
            'asset': asset,
            'current_rate': s.get('funding_rate', 0),
            'current_rate_pct': s.get('funding_rate', 0) * 100,
            'daily_cost_est': abs(s.get('funding_rate', 0)) * 3 * s.get('market_value', 0),
            'annual_cost_est': abs(s.get('funding_rate', 0)) * 3 * 365 * s.get('market_value', 0),
            'total_funding_fee': asset_state.get('total_funding_fee', 0),
        })

    return jsonify({'funding': funding_data})


@app.route('/api/report')
def api_report():
    """月度/年度收益报表"""
    if not _engine:
        return jsonify({'error': 'engine not ready'}), 503

    state = _engine.state
    summary = _get_summary()

    # 按月聚合买入记录
    monthly = {}
    yearly = {}
    for asset, asset_state in state.get('assets', {}).items():
        for buy in asset_state.get('buys', []):
            time_str = buy.get('time', '')
            if not time_str:
                continue
            try:
                dt = datetime.fromisoformat(time_str)
                ym = dt.strftime('%Y-%m')
                y = dt.strftime('%Y')
                cost = buy.get('cost_usdt', 0)
                size = buy.get('size', 0)

                if ym not in monthly:
                    monthly[ym] = {'cost': 0, 'size': 0, 'buys': 0}
                monthly[ym]['cost'] += cost
                monthly[ym]['size'] += size
                monthly[ym]['buys'] += 1

                if y not in yearly:
                    yearly[y] = {'cost': 0, 'size': 0, 'buys': 0}
                yearly[y]['cost'] += cost
                yearly[y]['size'] += size
                yearly[y]['buys'] += 1
            except Exception:
                pass

    # 计算当前市值
    total_value = sum(s['market_value'] for s in summary.values())

    monthly_list = []
    for ym in sorted(monthly.keys(), reverse=True):
        m = monthly[ym]
        monthly_list.append({
            'month': ym,
            'cost_usdt': m['cost'],
            'size': m['size'],
            'buys': m['buys'],
        })

    yearly_list = []
    for y in sorted(yearly.keys(), reverse=True):
        yr = yearly[y]
        yearly_list.append({
            'year': y,
            'cost_usdt': yr['cost'],
            'size': yr['size'],
            'buys': yr['buys'],
        })

    return jsonify({
        'monthly': monthly_list,
        'yearly': yearly_list,
        'total_value_usdt': total_value,
    })


@app.route('/api/verify')
def api_verify():
    """仓位校验结果"""
    if not _engine:
        return jsonify({'error': 'engine not ready'}), 503

    verify = _engine.state.get('last_verify', {})
    return jsonify({
        'time': verify.get('time', ''),
        'ok': verify.get('ok', False),
        'result': verify.get('result', {}),
    })


@app.route('/api/health')
def api_health():
    """健康检查"""
    engine_ok = _engine is not None
    tracker_ok = _tracker is not None
    paused = (BASE_DIR / 'state' / 'paused').exists()
    status = 'paused' if paused else ('ok' if (engine_ok and tracker_ok) else 'degraded')
    resp = jsonify({
        'status': status,
        'paused': paused,
        'engine_ready': engine_ok,
        'tracker_ready': tracker_ok,
        'uptime_seconds': _uptime_seconds(),
        'uptime': _uptime_str(),
        'last_check': time.strftime('%Y-%m-%d %H:%M:%S'),
    })
    return resp, 200


@app.route('/api/logs')
def api_logs():
    """最近日志"""
    log_file = LOG_DIR / 'dca.log'
    lines = []
    if log_file.exists():
        try:
            with open(log_file, 'r', encoding='utf-8') as f:
                lines = list(deque(f, 200))
            lines = [l.rstrip() for l in lines]
        except Exception:
            pass
    return jsonify({'lines': lines})


def require_api_key(f):
    """API Key 验证装饰器"""
    @wraps(f)
    def decorated(*args, **kwargs):
        api_key = os.getenv('DASHBOARD_API_KEY', '')
        if api_key:
            auth = request.headers.get('Authorization', '')
            if auth != f'Bearer {api_key}':
                return jsonify({'error': 'unauthorized'}), 401
        return f(*args, **kwargs)
    return decorated


@app.route('/api/start', methods=['POST'])
@require_api_key
def api_start():
    """恢复引擎"""
    flag = BASE_DIR / 'state' / 'paused'
    if flag.exists():
        flag.unlink()
    return jsonify({'status': 'ok', 'paused': False})


@app.route('/api/stop', methods=['POST'])
@require_api_key
def api_stop():
    """暂停引擎"""
    flag = BASE_DIR / 'state' / 'paused'
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text('paused')
    return jsonify({'status': 'ok', 'paused': True})


def run_dashboard(host: str = '127.0.0.1', port: int = DASHBOARD_PORT):
    """启动 Dashboard"""
    logger.info(f"Dashboard 启动: http://{host}:{port}")
    app.run(host=host, port=port, debug=False, use_reloader=False)
