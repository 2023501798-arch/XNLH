# -*- coding: utf-8 -*-
"""
XNLH Shadow Dashboard — v3.0 5D Macro Sector Swing
=============================================================================
纯影子引擎面板，数据源:
  - shadow_active_positions  (活跃持仓)
  - shadow_trade_records     (已平仓交易记录)
  - shadow_daily_nav          (每日 NAV 快照)
  - pipeline_state            (引擎状态: capital/peak_equity/kill_switch)
  - market_universe_4m.db     (币安 1H K 线 — 市场雷达 + 价格)
"""
import sys, os, sqlite3, subprocess, shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from flask import Flask, render_template, jsonify, request, Response
import pandas as pd
import numpy as np

os.environ['XNLH_DATA_DIR'] = os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data')
_project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

from trading.strategy_config import UNIVERSE, SYMBOL_CONFIG

app = Flask(__name__)

from dotenv import load_dotenv
cur_dir = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(cur_dir, '..', '.env'))
load_dotenv('/opt/xnlh/.env')

DB_TRADING = os.path.join(os.environ['XNLH_DATA_DIR'], 'trading_log.db')
DB_ALPHA   = os.path.join(os.environ['XNLH_DATA_DIR'], 'market_universe_4m.db')
DB_US      = os.path.join(os.environ['XNLH_DATA_DIR'], 'us_market_100_universe.db')

INITIAL_CAPITAL = 525.0


# ── Auth ──
@app.before_request
def check_authentication():
    expected_user = os.environ.get('DASHBOARD_USER')
    expected_pass = os.environ.get('DASHBOARD_PASS')
    if not expected_user or not expected_pass:
        return Response('Dashboard credentials not configured.', 503, {'Content-Type': 'text/plain'})
    auth = request.authorization
    if not auth or auth.username != expected_user or auth.password != expected_pass:
        return Response('Unauthorized', 401, {'WWW-Authenticate': 'Basic realm="Login"'})


def query_db(db_path, sql, params=()):
    try:
        conn = sqlite3.connect(db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, params).fetchall()
        conn.close()
        return [dict(r) for r in rows]
    except Exception as e:
        return []


def get_service_status(name):
    try:
        r = subprocess.run(['systemctl', 'is-active', name], capture_output=True, text=True, timeout=5)
        return r.stdout.strip()
    except:
        return 'unknown'


# ── 页面 ──
@app.route('/')
def index():
    return render_template('terminal_v6.html')


# ── API: 持仓 (shadow_active_positions) ──
@app.route('/api/positions')
def api_positions():
    """活跃持仓 — 从 shadow_active_positions 读取"""
    return jsonify(query_db(DB_TRADING, '''
        SELECT symbol, entry_date, entry_price, shares, budget,
               highest_price, lowest_price, mfe_pct, mae_pct,
               hold_days, entry_gap_pct, vwap_status, mode, last_updated
        FROM shadow_active_positions
        ORDER BY entry_date DESC
    '''))


# ── API: 持仓面板 (factors = holdings with live price) ──
@app.route('/api/factors')
def api_factors():
    """v3.0 持仓状态面板 — 读 shadow_active_positions + 最新价格"""
    results = []
    try:
        conn = sqlite3.connect(DB_TRADING, timeout=10)
        rows = conn.execute('''
            SELECT symbol, entry_date, entry_price, shares, budget,
                   highest_price, lowest_price, mfe_pct, mae_pct,
                   hold_days, entry_gap_pct, vwap_status, mode
            FROM shadow_active_positions ORDER BY entry_date DESC
        ''').fetchall()

        # 获取最新价格
        price_map = {}
        for row in rows:
            sym = row[0]
            try:
                p_row = conn.execute(
                    "SELECT close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 1", (sym,)
                ).fetchone()
                if p_row:
                    price_map[sym] = p_row[0]
            except:
                pass

        for row in rows:
            sym = row[0]
            entry_price = row[2] or 0.0
            shares = row[3] or 0.0
            budget = row[4] or 0.0
            highest = row[5] or entry_price
            lowest = row[6] or entry_price
            mfe_pct = row[7] or 0.0
            mae_pct = row[8] or 0.0
            hold_days = row[9] or 0
            gap_pct = row[10] or 0.0
            vwap_status = row[11] or ''
            mode = row[12] or 'shadow'

            cur_price = price_map.get(sym, entry_price)
            unrealized_pct = (cur_price / entry_price - 1.0) * 100.0 if entry_price > 0 else 0.0
            unrealized_usd = (cur_price - entry_price) * shares if shares > 0 else 0.0
            trailing_sl_price = highest * (1.0 - 0.035)
            hard_sl_price = entry_price * (1.0 - 0.05)

            results.append({
                'symbol': sym, 'signal': 'HOLDING', 'mode': mode,
                'entry_price': round(entry_price, 4), 'cur_price': round(cur_price, 4),
                'shares': round(shares, 2), 'budget': round(budget, 2),
                'unrealized_pct': round(unrealized_pct, 2),
                'unrealized_usd': round(unrealized_usd, 2),
                'mfe_pct': round(mfe_pct, 2), 'mae_pct': round(mae_pct, 2),
                'hold_days': hold_days, 'max_hold_days': 5,
                'gap_pct': round(gap_pct, 2), 'vwap_status': vwap_status,
                'sl_price': round(trailing_sl_price, 4),
                'hard_sl_price': round(hard_sl_price, 4),
                'highest_price': round(highest, 4),
                'entry_date': str(row[1])[:16] if row[1] else '--',
            })

        if not results:
            results.append({
                'symbol': 'CASH', 'signal': 'FLAT', 'mode': '--',
                'entry_price': 0, 'cur_price': 0, 'shares': 0, 'budget': 0,
                'unrealized_pct': 0, 'unrealized_usd': 0, 'mfe_pct': 0, 'mae_pct': 0,
                'hold_days': 0, 'max_hold_days': 5, 'gap_pct': 0, 'vwap_status': '',
                'sl_price': 0, 'hard_sl_price': 0, 'highest_price': 0, 'entry_date': '--',
            })
        conn.close()
    except Exception as e:
        results = [{'symbol': 'ERROR', 'signal': 'FLAT', 'mode': '--',
                     'entry_price': 0, 'cur_price': 0, 'shares': 0, 'budget': 0,
                     'unrealized_pct': 0, 'unrealized_usd': 0, 'mfe_pct': 0, 'mae_pct': 0,
                     'hold_days': 0, 'max_hold_days': 5, 'gap_pct': 0, 'vwap_status': '',
                     'sl_price': 0, 'hard_sl_price': 0, 'highest_price': 0, 'entry_date': '--'}]
    return jsonify(results)


# ── API: 资金曲线 (shadow_daily_nav) ──
@app.route('/api/equity')
def api_equity():
    """NAV 历史 — 从 shadow_daily_nav 读取"""
    limit = request.args.get('limit', 500, type=int)
    limit = max(1, min(limit, 500))
    rows = query_db(DB_TRADING, f'SELECT date, total_nav, cash, positions_value, drawdown_pct, active_count FROM shadow_daily_nav ORDER BY date DESC LIMIT {limit}')
    rows.reverse()
    return jsonify(rows)


# ── API: 仓位监控 (实时浮盈) ──
@app.route('/api/position_monitor')
def api_position_monitor():
    """实时仓位监控 — 读 shadow_active_positions + 最新价格"""
    prices = {}
    positions = query_db(DB_TRADING, '''
        SELECT symbol, entry_price, shares, budget, highest_price, lowest_price,
               mfe_pct, mae_pct, hold_days, entry_gap_pct, vwap_status, mode, entry_date
        FROM shadow_active_positions
    ''')

    # 从 market_universe_4m.db 获取最新价格
    try:
        conn_a = sqlite3.connect(DB_ALPHA, timeout=5)
        for pos in positions:
            sym = pos.get('symbol', '')
            row = conn_a.execute("SELECT close, open, high, low, volume FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 1", (sym,)).fetchone()
            if row:
                prices[sym] = {'last': row[0], 'open': row[1], 'change_24h': 0.0}
        conn_a.close()
    except:
        pass

    details = {}
    total_value = 0
    total_unrealized = 0

    # 获取引擎状态
    state = {}
    try:
        conn = sqlite3.connect(DB_TRADING, timeout=10)
        for key, value in conn.execute("SELECT key, value FROM pipeline_state").fetchall():
            state[key] = value
        conn.close()
    except:
        pass

    capital = float(state.get('capital', INITIAL_CAPITAL))
    cash = capital
    peak = float(state.get('peak_equity', capital))

    for pos in positions:
        sym = pos['symbol']
        entry_price = pos['entry_price']
        shares = pos['shares']
        cur_price = prices.get(sym, {}).get('last', entry_price)
        unrealized = (cur_price - entry_price) * shares
        total_unrealized += unrealized
        total_value += cur_price * shares
        cash -= pos.get('budget', 0)

        details[sym] = {
            'entry_price': entry_price,
            'current_price': cur_price,
            'shares': shares,
            'budget': pos['budget'],
            'unrealized_pnl': round(unrealized, 2),
            'unrealized_pct': round((cur_price / entry_price - 1) * 100, 2) if entry_price > 0 else 0,
            'mfe_pct': pos.get('mfe_pct', 0),
            'mae_pct': pos.get('mae_pct', 0),
            'hold_days': pos.get('hold_days', 0),
            'vwap_status': pos.get('vwap_status', ''),
            'mode': pos.get('mode', 'shadow'),
        }

    equity = cash + total_value

    return jsonify({
        'position_count': len(positions),
        'base_capital': capital,
        'equity': round(equity, 2),
        'cash': round(cash, 2),
        'peak_equity': peak,
        'total_pnl': round(equity - capital, 2),
        'total_unrealized': round(total_unrealized, 2),
        'total_value': round(total_value, 2),
        'kill_switch': state.get('kill_switch_active', '0') == '1',
        'consecutive_losses': int(state.get('consecutive_losses', 0)),
        'details': details,
        'prices': prices,
    })


# ── API: 交易记录 (shadow_trade_records) ──
@app.route('/api/trades')
def api_trades():
    """已平仓交易记录 — 从 shadow_trade_records 读取"""
    return jsonify(query_db(DB_TRADING, '''
        SELECT symbol, entry_date, exit_date, entry_price, exit_price,
               shares, pnl_pct, pnl_usd, mfe_pct, mae_pct,
               hold_days, entry_gap_pct, vwap_status, exit_reason, created_at
        FROM shadow_trade_records
        ORDER BY created_at DESC
        LIMIT 100
    '''))


# ── API: 交易统计 ──
@app.route('/api/trade_stats')
def api_trade_stats():
    """聚合交易统计"""
    try:
        rows = query_db(DB_TRADING, '''
            SELECT
                COUNT(*) as total_trades,
                SUM(CASE WHEN pnl_usd > 0 THEN 1 ELSE 0 END) as wins,
                SUM(CASE WHEN pnl_usd <= 0 THEN 1 ELSE 0 END) as losses,
                COALESCE(SUM(pnl_usd), 0) as realized_pnl,
                COALESCE(AVG(CASE WHEN pnl_usd > 0 THEN pnl_usd END), 0) as avg_win,
                COALESCE(AVG(CASE WHEN pnl_usd <= 0 THEN pnl_usd END), 0) as avg_loss
            FROM shadow_trade_records
        ''')
        if not rows:
            return jsonify({'total_trades': 0, 'wins': 0, 'losses': 0, 'realized_pnl': 0, 'today_pnl': 0, 'avg_win': 0, 'avg_loss': 0, 'since_date': '08-19'})
        r = rows[0]
        total = r.get('total_trades', 0) or 0
        wins = r.get('wins', 0) or 0
        losses = r.get('losses', 0) or 0

        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        today_rows = query_db(DB_TRADING, "SELECT COALESCE(SUM(pnl_usd), 0) as today_pnl FROM shadow_trade_records WHERE exit_date LIKE ?", (f"{today}%",))
        today_pnl = today_rows[0].get('today_pnl', 0) if today_rows else 0

        return jsonify({
            'total_trades': total, 'wins': wins, 'losses': losses,
            'realized_pnl': round(r.get('realized_pnl', 0), 2),
            'today_pnl': round(today_pnl, 2),
            'avg_win': round(r.get('avg_win', 0), 2),
            'avg_loss': round(r.get('avg_loss', 0), 2),
            'since_date': '08-19',
        })
    except Exception as e:
        return jsonify({'total_trades': 0, 'wins': 0, 'losses': 0, 'realized_pnl': 0, 'today_pnl': 0, 'avg_win': 0, 'avg_loss': 0, 'since_date': '08-19'})


# ── API: 风控状态 (pipeline_state) ──
@app.route('/api/risk_status')
def api_risk_status():
    """风控熔断状态 — 读 pipeline_state"""
    state = {}
    try:
        conn = sqlite3.connect(DB_TRADING, timeout=10)
        for key, value in conn.execute("SELECT key, value FROM pipeline_state").fetchall():
            state[key] = value
        conn.close()
    except:
        pass

    capital = float(state.get('capital', INITIAL_CAPITAL))
    peak = float(state.get('peak_equity', capital))
    consec_losses = int(state.get('consecutive_losses', 0))
    kill = state.get('kill_switch_active', '0') == '1'

    # 获取当前 NAV
    positions = query_db(DB_TRADING, "SELECT shares, entry_price, budget FROM shadow_active_positions")
    total_pos_value = sum(p['shares'] * p['entry_price'] for p in positions)
    allocated = sum(p['budget'] for p in positions)
    cash = capital - allocated
    current_equity = cash + total_pos_value

    drawdown = (peak - current_equity) / peak if peak > 0 else 0

    return jsonify({
        'is_stopped': kill,
        'stop_reason': '连续亏损≥3笔熔断' if kill else '',
        'peak_equity': round(peak, 2),
        'current_equity': round(current_equity, 2),
        'drawdown_pct': round(drawdown * 100, 2),
        'max_drawdown_pct': 20.0,
        'consecutive_losses': consec_losses,
        'max_consecutive_losses': 3,
    })


# ── API: 市场雷达 (market_universe_4m.db) ──
@app.route('/api/market_radar')
def api_market_radar():
    """v3.0 市场雷达 — 读 market_universe_4m.db"""
    radar = []
    try:
        conn = sqlite3.connect(DB_ALPHA, timeout=5)
        now_utc = datetime.now(timezone.utc)
        current_1h = now_utc.replace(minute=0, second=0, microsecond=0)
        for s in UNIVERSE:
            df = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{s}' ORDER BY ts DESC LIMIT 30", conn)
            if df.empty:
                continue
            df = df.iloc[::-1].reset_index(drop=True)
            df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
            df = df[df['ts'] < current_1h].reset_index(drop=True)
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
                state, badge = "放量主升突破", "bull"
            elif curr_p < ema20 and vol_surge >= 1.8:
                state, badge = "放量破位下杀", "bear"
            elif vol_surge < 0.8:
                state, badge = "缩量窄幅横盘", "chop"
            else:
                state, badge = "正常技术震荡", "neutral"

            radar.append({
                "symbol": s, "price": curr_p,
                "ret_1h": round(ret_1h, 2), "ret_24h": round(ret_24h, 2),
                "vol_surge": vol_surge, "market_state": state, "badge": badge,
                "last_update": df['ts'].iloc[-1].isoformat(),
            })
        conn.close()
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    return jsonify(radar)


# ── API: 价格历史 ──
@app.route('/api/price_history')
def api_price_history():
    results = {}
    for sym in UNIVERSE:
        rows = query_db(DB_ALPHA, "SELECT ts, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 48", params=(sym,))
        if rows:
            rows.reverse()
            results[sym] = [r['close'] for r in rows if r.get('close') is not None]
        else:
            results[sym] = []
    return jsonify(results)


# ── API: 系统状态 ──
@app.route('/api/system_status')
def api_system_status():
    import psutil
    cpu = psutil.cpu_percent()
    mem = psutil.virtual_memory().percent
    total, used, free = shutil.disk_usage('/')

    now_utc = datetime.now(timezone.utc)
    h = now_utc.hour
    us_market = 'OPEN' if 13 <= h < 21 else 'CLOSED'

    services = []
    for svc in ['xnlh-shadow', 'xnlh-dashboard']:
        status = get_service_status(f'{svc}.service')
        mem_mb = 0
        if status == 'active':
            try:
                r = subprocess.run(['systemctl', 'show', '-p', 'MemoryCurrent', f'{svc}.service'],
                                   capture_output=True, text=True, timeout=2)
                out = r.stdout.strip()
                if out.startswith('MemoryCurrent='):
                    mem_mb = round(int(out.split('=')[1]) / 1024 / 1024, 1)
            except:
                pass
        services.append({'name': svc, 'status': status, 'memory_mb': mem_mb})

    return jsonify({
        'cpu_pct': cpu, 'mem_pct': mem,
        'disk_pct': round(used / total * 100, 1),
        'us_market': us_market,
        'services': services,
    })


# ── API: 数据新鲜度 ──
@app.route('/api/data_status')
def api_data_status():
    ohlcv = query_db(DB_ALPHA, 'SELECT symbol, COUNT(*) as cnt, MAX(ts) as last_ts FROM ohlcv_1h GROUP BY symbol')
    return jsonify({'ohlcv_1h': ohlcv})


# ── API: 数据中心 ──
@app.route('/api/data_center')
def api_data_center():
    dbs = []
    for name, path in [('trading_log', DB_TRADING), ('market_universe_4m', DB_ALPHA), ('us_market_100', DB_US)]:
        p = Path(path)
        if not p.exists():
            continue
        size_mb = round(p.stat().st_size / 1024 / 1024, 2)
        tables = []
        try:
            conn = sqlite3.connect(path, timeout=5)
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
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
        dbs.append({'name': name, 'size_mb': size_mb, 'tables': tables})
    return jsonify(dbs)


# ── API: 健康检查 ──
@app.route('/api/health')
def api_health():
    now_utc = datetime.now(timezone.utc)
    db_trading_ok = os.path.exists(DB_TRADING) and os.path.getsize(DB_TRADING) > 0
    db_alpha_ok = os.path.exists(DB_ALPHA) and os.path.getsize(DB_ALPHA) > 0
    data_delay_min = 0
    try:
        conn = sqlite3.connect(DB_ALPHA, timeout=5)
        row = conn.execute("SELECT MAX(ts) FROM ohlcv_1h").fetchone()
        conn.close()
        if row and row[0]:
            last_ts = pd.to_datetime(row[0], utc=True)
            data_delay_min = int((now_utc - last_ts).total_seconds() / 60)
    except:
        pass
    return jsonify({
        'overall_status': 'HEALTHY' if (db_trading_ok and db_alpha_ok) else 'DEGRADED',
        'db_trading_ok': db_trading_ok,
        'db_alpha_ok': db_alpha_ok,
        'data_delay_min': data_delay_min,
        'timestamp': now_utc.isoformat(),
        'strategy_version': 'v3.0 (5D_Macro_Sector_Swing)',
    })


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5002, debug=False)
