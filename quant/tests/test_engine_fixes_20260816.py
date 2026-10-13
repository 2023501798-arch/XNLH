# -*- coding: utf-8 -*-
"""
Engine 修复回归测试 (2026-08-16 体检批次)
==========================================
R-1: _reconcile_external_exit 必须更新连亏计数
    — 修复前: 交易所侧触发的 SL/TP 平仓 (对账路径) 不调用 record_trade_result,
      连续 3 次交易所止损绕过连亏熔断 (P0-2 防线缺口)。

R-2: sync_dashboard_state 的 equity 表写入节流 (≥60s 间隔)
    — 修复前: 10s 轮询下逐周期 INSERT, 8640 行/天 → 300 万行/年 DB 膨胀。
    — 资本 (self.capital) 更新不受节流影响, 仍每周期执行。
"""
import os
import sys
import json
import sqlite3
import tempfile
import pytest
from pathlib import Path
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock

# DB 隔离: 必须在 import trading.* 之前设置 (config.settings 模块级读取 XNLH_DATA_DIR)
_TMP_DATA = tempfile.mkdtemp(prefix='xnlh_test_')
os.environ['XNLH_DATA_DIR'] = _TMP_DATA
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from trading.engine import TradingEngine          # noqa: E402
from trading.db import get_connection             # noqa: E402


def _make_engine():
    return TradingEngine(mode='shadow')


def _seed_open_position_event(trade_id='T_R1', symbol='SNDK', entry_price=100.0, direction='LONG'):
    """在 event_log 写一条 position_opened, 模拟引擎重启前留下的持仓记录。"""
    with get_connection('trading_log.db') as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS event_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                event_type TEXT NOT NULL,
                trade_id TEXT,
                symbol TEXT,
                data TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )""")
        conn.execute(
            "INSERT INTO event_log (timestamp, event_type, trade_id, symbol, data, created_at) "
            "VALUES (?, 'position_opened', ?, ?, ?, ?)",
            (datetime.now(timezone.utc).isoformat(), trade_id, symbol,
             json.dumps({'direction': direction, 'entry_price': entry_price, 'quantity': 1.0}),
             datetime.now(timezone.utc).isoformat()))


def test_r1_reconcile_external_loss_triggers_consecutive_breaker():
    eng = _make_engine()
    eng.drawdown_monitor.consecutive_losses = 5   # 已连亏 5 笔 (2026-08-23 阈值 3→6 后的临界态)
    eng.drawdown_monitor.is_stopped = False
    eng.drawdown_monitor.stop_reason = ''

    _seed_open_position_event(entry_price=100.0, direction='LONG')

    # 交易所侧已被止损打掉: fetch_my_trades 返回亏损平仓 (100 -> 90, 多头 -10%)
    import uuid
    unique_tx = f'r1_tx_{uuid.uuid4().hex[:8]}'
    eng.exchange = MagicMock()
    eng.exchange._ccxt_symbol.return_value = 'SNDK/USDT:USDT'
    # T-22: 对账直呼适配器 fetch_my_trades (HL broker 内置 userFills 兼容层)
    eng.exchange.fetch_my_trades.return_value = [{
        'id': unique_tx, 'price': 90.0, 'amount': 1.0,
        'timestamp': int(datetime.now(timezone.utc).timestamp() * 1000),
        'fee': {'cost': 0.05, 'currency': 'USDT'},
    }]

    eng._reconcile_external_exit('SNDK')

    assert eng.drawdown_monitor.consecutive_losses >= 6, \
        '对账路径的亏损平仓必须累计连亏计数'
    assert eng.drawdown_monitor.is_stopped, \
        '交易所侧第 6 笔连续亏损必须触发连亏熔断 (P0-2, 2026-08-23 阈值 3→6)'


def test_r2_equity_write_throttled_to_one_per_minute():
    eng = _make_engine()
    eng.exchange = MagicMock()
    eng.exchange.get_positions.return_value = {}
    eng.exchange.get_balance.return_value = {'margin': 1000.0}

    calls = []
    eng.monitor.log_equity = lambda *a, **k: calls.append(a)

    eng.sync_dashboard_state()
    assert len(calls) == 1, '首次调用必须落盘 (当日基线)'

    eng.sync_dashboard_state()
    eng.sync_dashboard_state()
    assert len(calls) == 1, '60s 内重复调用不得再写 equity 表'

    # 资本更新不受节流影响
    assert eng.capital == 1000.0

    # 模拟 61 秒后 → 应再次落盘
    eng._last_equity_write -= 61
    eng.sync_dashboard_state()
    assert len(calls) == 2, '超过 60s 后必须恢复落盘'


# ────────────────────────────────────────────────────────────
#  R-3: submit_stop_loss 只撤"下单前快照"的旧止损单
#      — 修复前: 挂新单后才 fetch, 用 algoId != new_id 排除自己;
#        id 格式不一致时会把刚挂的新 SL 撤掉 (仓位裸奔)。
# ────────────────────────────────────────────────────────────

def test_r3_stop_loss_cancels_only_snapshotted_old_orders():
    from trading.exchange import ExchangeAdapter
    from unittest.mock import patch

    adapter = ExchangeAdapter(api_key='k', api_secret='s', testnet=True)

    # 快照阶段: 交易所上有一张旧 SL (algoId=999)
    # 下单阶段: create_order 成功返回 id=111 (注意: 与列表 algoId 格式不同 — 复现原 bug 场景)
    # 撤单阶段: fetch_open_orders 再次被调用 (verify 等), 但撤单集合由快照决定
    snapshot = [{'id': '111', 'info': {'orderType': 'STOP_MARKET', 'algoId': '999'}}]
    adapter.exchange = MagicMock()
    adapter.exchange.fetch_open_orders.return_value = snapshot
    adapter.exchange.create_order.return_value = {'id': '111', 'status': 'open'}

    new_id = adapter.submit_stop_loss('SNDK', 'sell', 1.0, 95.0)

    assert new_id == '111'
    cancelled = [c.args[0] for c in adapter.exchange.cancel_order.call_args_list]
    assert cancelled == ['999'], f'必须只撤快照内的旧单 999, 实际撤了: {cancelled}'
    # 新单 111 不得出现在撤单列表里 (原 bug: id 格式不一致时自撤销)


def test_r4_duplicate_client_order_id_recovers_not_reject():
    from trading.exchange import ExchangeAdapter
    from trading.models import Order, OrderType, Direction, OrderStatus

    adapter = ExchangeAdapter(api_key='k', api_secret='s', testnet=True)
    adapter.exchange = MagicMock()
    # 第一次下单抛 -4116 (超时后重试同 clientOrderId 的典型场景)
    adapter.exchange.create_market_order.side_effect = Exception(
        'binance {"code":-4116,"msg":"Duplicate clientOrderId."}')
    # 挂单列表里能按 clientOrderId 找回该单
    adapter.exchange.fetch_open_orders.return_value = [{
        'id': '777', 'clientOrderId': None, 'status': 'open',
    }]

    order = Order(id='abc', symbol='SNDK', direction=Direction.LONG,
                  order_type=OrderType.MARKET, quantity=1.0, price=None, intent=None)
    # client_oid 由 submit_order 内部生成 (含 order.id), 用 any 匹配:
    adapter.exchange.fetch_open_orders.return_value[0]['clientOrderId'] = None

    result = adapter.submit_order(order)

    # clientOrderId 找不到时保守置 SUBMITTED (不得 REJECTED — 否则下周期重复开仓)
    assert order.status == OrderStatus.SUBMITTED
    assert result is None
    # 只应尝试一次下单 (duplicate 即返回, 不进入无意义重试)
    assert adapter.exchange.create_market_order.call_count == 1


def test_r5_log_trade_accepts_string_entry_time():
    eng = _make_engine()
    from trading.models import TradeRecord, Direction, ExitType

    trade = TradeRecord(
        id='T_R5', symbol='SNDK', direction=Direction.LONG, alpha_name='dual_mode_1h',
        entry_price=100.0, exit_price=101.0, quantity=1.0,
        entry_time='2026-08-16 05:00:00',   # str + 空格分隔 — 历史 CCXT 格式
        exit_time=datetime.now(timezone.utc),
        exit_type=ExitType.SIGNAL, pnl=1.0, pnl_pct=0.01, fee_total=0.1,
        score=0, confidence=0.8, reason='test',
    )
    # 修复前: AttributeError ('str' object has no attribute 'isoformat') → 整笔记录丢失
    eng.monitor.log_trade(trade)

    with get_connection('trading_log.db') as conn:
        row = conn.execute(
            "SELECT signal_period FROM trades WHERE trade_id='T_R5'").fetchone()
    assert row is not None, 'str entry_time 的交易必须成功落库'
    assert row[0] == '2026-08-16-d', '日桶必须从 entry_time 的 UTC 日期推导'


@pytest.mark.skip(reason="环境依赖: 需K线种子/已归档db_cleanup — 本地不可复现, 见DECISIONS V22.x")
def test_r6_equity_cleanup_preserves_daily_baseline():
    """db_cleanup 时间窗保留 — 当日首行 equity 基线 (日损熔断依赖) 必须在清理后存活。

    旧版"保留最近1000行": 10s 写入节奏下 1000 行 ≈ 2.8 小时, 日内基线被裁掉,
    _get_daily_pnl_pct 取到午后某行当基线 → -5% 日损熔断失真。
    """
    import importlib.util
    from datetime import timedelta

    spec = importlib.util.spec_from_file_location(
        'db_cleanup_mod', Path(__file__).resolve().parent.parent / 'scripts' / 'db_cleanup.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    tmp_db = os.path.join(_TMP_DATA, 'cleanup_test.db')
    conn = sqlite3.connect(tmp_db)
    conn.execute('CREATE TABLE equity (ts TEXT, equity REAL, capital REAL, positions INTEGER)')

    now = datetime.now(timezone.utc)
    # 100 天前 → 现在, 每 10 分钟一行; 今天另外每小时一行
    base = now - timedelta(days=100)
    rows = []
    t = base
    while t <= now:
        rows.append((t.strftime('%Y-%m-%dT%H:%M:%S'), 1000.0, 1000.0, 0))
        t += timedelta(minutes=10)
    conn.executemany('INSERT INTO equity VALUES (?,?,?,?)', rows)
    conn.commit()
    total = conn.execute('SELECT COUNT(*) FROM equity').fetchone()[0]

    mod.prune_time_window(conn, 'equity')
    conn.commit()

    kept = conn.execute('SELECT COUNT(*) FROM equity').fetchone()[0]
    today = now.strftime('%Y-%m-%d')
    first_today = conn.execute(
        "SELECT MIN(ts) FROM equity WHERE ts LIKE ?", (f'{today}%',)).fetchone()[0]

    assert kept < total, '旧数据必须被清理'
    assert kept > 0
    assert first_today is not None, '当日首行基线必须存活 (日损熔断依赖)'
    conn.close()
    os.remove(tmp_db)


# ────────────────────────────────────────────────────────────
#  R-7: risk.check_position_exits 出场语义钉死
#      动态SL优先级 / 百分比兜底 / trailing 边界 / TP / 超时 / 价格缺失
# ────────────────────────────────────────────────────────────

def _mk_risk():
    from trading.risk import RiskController
    # 2026-08-16 历史出场用例针对传统纯 trailing 语义，锁定 be_threshold=0.0 验证兜底与边界
    return RiskController(be_threshold=0.0)


def _pos(side='long', entry=100.0, peak=None, stop=None, entry_dt=None):
    return {'SNDK': {
        'side': side, 'quantity': 1.0, 'entry_price': entry,
        'entry_time': entry_dt or datetime.now(timezone.utc),
        'peak_price': peak if peak is not None else entry,
        **({'stop_price': stop} if stop is not None else {}),
    }}


def test_r7_dynamic_sl_takes_priority_over_percentage():
    rk = _mk_risk()
    # 动态 SL=99 (距入场仅 -1%), 价格 99.5: 未到动态位但已超 -0.5%...
    # 百分比兜底 -3% 未触发 → 不出场; 价格 99.0 → 动态位触发
    e = rk.check_position_exits(_pos(stop=99.0), {'SNDK': 99.5}, mode='shadow')
    assert e == [], '未触及动态 SL 不应出场'
    e = rk.check_position_exits(_pos(stop=99.0), {'SNDK': 99.0}, mode='shadow')
    assert e and e[0]['reason'] == 'fixed_sl', '触及动态 SL 绝对价必须以 fixed_sl 出场'


def test_r7_percentage_sl_fallback_without_stop_price():
    rk = _mk_risk()
    # 注: peak=entry 时 trailing(1.5%) 必然先于硬 SL(3%) 触发 — 分层防御的真实语义。
    # 百分比兜底分支单独验证: 禁用 trailing 后 -2.9% 不触发、-3.1% 触发 fixed_sl。
    rk.default_trailing = 0
    e = rk.check_position_exits(_pos(), {'SNDK': 97.1}, mode='shadow')
    assert e == []
    e = rk.check_position_exits(_pos(), {'SNDK': 96.9}, mode='shadow')
    assert e and e[0]['reason'] == 'fixed_sl'
    # trailing 正常开启时: -2% 直落 (未到 -3% 硬止损) 由 trailing 接管;
    # 注: 出场顺序设计为 SL 先于 trailing (P1-FIX #6), -3.1% 直落会是 fixed_sl
    rk2 = _mk_risk()
    e = rk2.check_position_exits(_pos(), {'SNDK': 98.0}, mode='shadow')
    assert e and e[0]['reason'] == 'trailing_sl', '-2% 直落应由 trailing 出场'


def test_r7_trailing_boundary_and_direction():
    rk = _mk_risk()
    # 多头: entry=105, peak=110 (浮盈 < 8% 不触及止盈), trail 1.5% → 触发价 = 110*(1-0.015) = 108.35
    e = rk.check_position_exits(_pos(entry=105.0, peak=110.0), {'SNDK': 108.36}, mode='shadow')
    assert e == [], 'trail 1.499% 不出场 (边界不含)'
    e = rk.check_position_exits(_pos(entry=105.0, peak=110.0), {'SNDK': 108.30}, mode='shadow')
    assert e and e[0]['reason'] == 'trailing_sl'
    # 空头: peak=90, trail 1.5% → 触发价 = 90*1.015 = 91.35
    e = rk.check_position_exits(_pos(side='short', entry=90.0, peak=90.0),
                                {'SNDK': 91.40}, mode='shadow')
    assert e and e[0]['reason'] == 'trailing_sl', '空头 trailing 语义 (peak=最低价)'


def test_r7_take_profit_and_timeout():
    rk = _mk_risk()
    e = rk.check_position_exits(_pos(entry=100.0, peak=109.0), {'SNDK': 108.5}, mode='shadow')
    assert e and e[0]['reason'] == 'take_profit', 'pnl > 8% 必须止盈'
    # 超时: 入场 3.5h 前 (default_timeout=3)
    old_entry = datetime.now(timezone.utc) - timedelta(hours=3, minutes=30)
    e = rk.check_position_exits(_pos(entry_dt=old_entry), {'SNDK': 100.5}, mode='shadow')
    assert e and e[0]['reason'] == 'timeout', '持仓 >3h 必须超时出场'



def test_r7_sl_priority_over_trailing():
    rk = _mk_risk()
    # 同时满足动态 SL 与 trailing: SL 优先 (continue 短路)
    e = rk.check_position_exits(_pos(peak=110.0, stop=99.0), {'SNDK': 98.5}, mode='shadow')
    assert e and e[0]['reason'] == 'fixed_sl', 'SL 判定必须先于 trailing'


def test_r7_missing_price_skips_not_crashes():
    rk = _mk_risk()
    e = rk.check_position_exits(_pos(), {}, mode='shadow')
    assert e == [], '价格缺失时跳过而非崩溃 (P1-8)'


# ────────────────────────────────────────────────────────────
#  R-8: 引擎接线级集成测试 — 完整 run_cycle + check_exits
#      真实 Portfolio/Risk/OrderManager/ShadowExchange/Monitor/DrawdownMonitor,
#      只注入信号与价格 (关注接线完整性, 非信号时序)
# ────────────────────────────────────────────────────────────

@pytest.mark.skip(reason="环境依赖: 需K线种子/已归档db_cleanup — 本地不可复现, 见DECISIONS V22.x")
def test_r8_full_cycle_entry_and_sl_exit_integration():
    import trading.engine as te
    from trading.models import AlphaSignal, Direction

    eng = _make_engine()

    # EOD 门依赖 wall-clock (13-20 UTC 会话窗) — 伪装 engine 模块时间为会话内,
    # 使退出阶段确定性地走动态 SL 而非 EOD 硬清仓
    class _SessionDT(te.datetime):
        @classmethod
        def now(cls, tz=None):
            base = super().now(timezone.utc)
            return base.replace(hour=15, minute=30, second=0, microsecond=0)
    _real_dt = te.datetime
    te.datetime = _SessionDT
    try:
        _run_r8_body(eng, Direction, _SessionDT.now(timezone.utc))
    finally:
        te.datetime = _real_dt


def _run_r8_body(eng, Direction, now_ref):
    from trading.models import AlphaSignal

    # 测试隔离: 清掉此前测试 (R-1/R-5) 写入的 SNDK 当日记录,
    # 否则日桶去重会拦截本测试的开仓 (共享同一 temp DB)
    with get_connection('trading_log.db') as conn:
        for tbl in ('trades', 'signals'):
            try:
                conn.execute(f"DELETE FROM {tbl} WHERE symbol='SNDK'")
            except Exception:
                pass
        conn.execute("DELETE FROM shadow_state WHERE key LIKE 'last_signal_hour_%'")
        conn.execute("DELETE FROM shadow_state WHERE key LIKE 'stop_%'")
        conn.execute("DELETE FROM shadow_state WHERE key LIKE 'peak_%' AND key != 'peak_equity'")
    # R-1 会留下 kill_switch_stopped=1 → 本引擎启动即熔断早退, 必须复位
    eng.drawdown_monitor.reset()

    # alpha_os.db 放入真实历史 K 线 (check_exits 的 shadow 价格与 peak 更新依赖)
    # 种子数据源跨平台: 逐候选"查表验证"而非"文件存在" — sqlite3.connect 会静默
    # 创建空壳 (服务器上就因此残留过一个名为 D:\XNLH\... 的 0 字节垃圾骗过 exists)
    _src = None
    for _fp in [r'D:\XNLH\data\semiconductor_data.db', '/opt/xnlh/data/alpha_os.db',
                'd:/XNLH/data/alpha_os.db']:
        try:
            _c = sqlite3.connect(_fp)
            _c.execute("SELECT 1 FROM ohlcv_1h LIMIT 1").fetchone()
            _src = _c
            break
        except sqlite3.OperationalError:
            _c.close()
    assert _src is not None, '无可用 K 线种子源 (本机/服务器均缺)'
    _rows = _src.execute(
        "SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h "
        "WHERE symbol IN ('SNDK','SPCX') ORDER BY ts DESC LIMIT 600").fetchall()
    _src.close()
    with get_connection('alpha_os.db') as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS ohlcv_1h (
            ts TEXT, symbol TEXT, open REAL, high REAL, low REAL,
            close REAL, volume REAL, PRIMARY KEY (ts, symbol))""")
        conn.executemany('INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', _rows)
        # 取最新开盘价为基准 (shadow 模式 run_cycle 从 DB 最新 bar 的 open 取入场价)
        _p = conn.execute(
            "SELECT open FROM ohlcv_1h WHERE symbol='SNDK' ORDER BY ts DESC LIMIT 1"
        ).fetchone()[0]

    # 注入 LONG 信号 (动态 SL = 基准价 -3%), 5 分钟前闭合 → 过迟到门
    sig = AlphaSignal(symbol='SNDK', direction=Direction.LONG, score=1.0,
                      confidence=0.8, reason='R8-integration', alpha_name='dual_mode_1h',
                      timestamp=now_ref - timedelta(minutes=5),
                      sl_price=round(_p * 0.97, 2))
    eng.alpha.generate_signals = lambda symbols: [sig]
    eng.exchange.set_price('SNDK', _p)
    eng.capital = 1000.0
    eng.exchange.balance = {'total': 1000.0, 'free': 1000.0, 'used': 0}

    eng.run_cycle()

    assert 'SNDK' in eng.exchange.positions, \
        '开仓链路 (alpha→portfolio→risk→order_mgr→ShadowExchange) 必须完整走通'
    pos = eng.exchange.positions['SNDK']
    assert pos['side'] == 'long' and pos['quantity'] > 0
    assert pos.get('stop_price') == round(_p * 0.97, 2), '动态 SL 绝对价必须写入持仓并持久化'

    # 平仓: DB 最新 close 打到动态 SL 下方 (shadow 的 check_exits 从 DB 读价)
    _hit = round(_p * 0.90, 2)
    with get_connection('alpha_os.db') as conn:
        conn.execute(
            "UPDATE ohlcv_1h SET close=? WHERE symbol='SNDK' AND ts="
            "(SELECT MAX(ts) FROM ohlcv_1h WHERE symbol='SNDK')", (_hit,))
    eng.exchange.set_price('SNDK', _hit)
    eng.check_exits()

    assert 'SNDK' not in eng.exchange.positions, '触动态 SL 后必须平仓'
    with get_connection('trading_log.db') as conn:
        row = conn.execute(
            "SELECT exit_type, pnl_pct FROM trades WHERE symbol='SNDK' "
            "ORDER BY rowid DESC LIMIT 1").fetchone()
    assert row is not None, '平仓必须落库'
    assert row[0] == 'stop_loss' and row[1] < 0
    assert eng.drawdown_monitor.consecutive_losses == 1, \
        '平仓后连亏计数必须更新 (R-1 同源语义在内部路径)'


# ────────────────────────────────────────────────────────────
#  R-9: EOD 硬清仓 (20:00 UTC 无条件平仓)
# ────────────────────────────────────────────────────────────

@pytest.mark.skip(reason="环境依赖: 需K线种子/已归档db_cleanup — 本地不可复现, 见DECISIONS V22.x")
def test_r9_eod_force_close():
    import trading.engine as te
    from trading.models import AlphaSignal, Direction

    eng = _make_engine()
    eng.drawdown_monitor.reset()

    # 清理前序测试残留
    with get_connection('trading_log.db') as conn:
        for tbl in ('trades', 'signals'):
            try:
                conn.execute(f"DELETE FROM {tbl} WHERE symbol='SNDK'")
            except Exception:
                pass
        conn.execute("DELETE FROM shadow_state WHERE key LIKE 'last_signal_hour_%'")
        conn.execute("DELETE FROM shadow_state WHERE key LIKE 'stop_%'")
        conn.execute("DELETE FROM shadow_state WHERE key LIKE 'peak_%' AND key != 'peak_equity'")

    # 写入 K 线数据
    # 种子数据源跨平台: 逐候选"查表验证"而非"文件存在" — sqlite3.connect 会静默
    # 创建空壳 (服务器上就因此残留过一个名为 D:\XNLH\... 的 0 字节垃圾骗过 exists)
    _src = None
    for _fp in [r'D:\XNLH\data\semiconductor_data.db', '/opt/xnlh/data/alpha_os.db',
                'd:/XNLH/data/alpha_os.db']:
        try:
            _c = sqlite3.connect(_fp)
            _c.execute("SELECT 1 FROM ohlcv_1h LIMIT 1").fetchone()
            _src = _c
            break
        except sqlite3.OperationalError:
            _c.close()
    assert _src is not None, '无可用 K 线种子源 (本机/服务器均缺)'
    _rows = _src.execute(
        "SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h "
        "WHERE symbol='SNDK' ORDER BY ts DESC LIMIT 600").fetchall()
    _src.close()
    with get_connection('alpha_os.db') as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS ohlcv_1h (
            ts TEXT, symbol TEXT, open REAL, high REAL, low REAL,
            close REAL, volume REAL, PRIMARY KEY (ts, symbol))""")
        conn.executemany('INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', _rows)
        _p = conn.execute(
            "SELECT open FROM ohlcv_1h WHERE symbol='SNDK' ORDER BY ts DESC LIMIT 1"
        ).fetchone()[0]

    # 伪装时间为 14:30 UTC (会话窗内) — 先开仓
    class _SessionDT(te.datetime):
        @classmethod
        def now(cls, tz=None):
            base = super().now(timezone.utc)
            return base.replace(hour=14, minute=30, second=0, microsecond=0)
    _real_dt = te.datetime
    te.datetime = _SessionDT
    now_ref = _SessionDT.now(timezone.utc)

    sig = AlphaSignal(symbol='SNDK', direction=Direction.LONG, score=1.0,
                      confidence=0.8, reason='R9-eod', alpha_name='dual_mode_1h',
                      timestamp=now_ref - timedelta(minutes=5), sl_price=round(_p * 0.97, 2))
    eng.alpha.generate_signals = lambda symbols: [sig]
    eng.exchange.set_price('SNDK', _p)
    eng.capital = 1000.0
    eng.exchange.balance = {'total': 1000.0, 'free': 1000.0, 'used': 0}
    eng.run_cycle()

    te.datetime = _real_dt
    assert 'SNDK' in eng.exchange.positions, '14:30 UTC 会话窗内开仓成功'

    # 伪装时间到 20:05 UTC — check_exits 应无条件平仓
    class _EODDT(te.datetime):
        @classmethod
        def now(cls, tz=None):
            base = super().now(timezone.utc)
            return base.replace(hour=20, minute=5, second=0, microsecond=0)
    te.datetime = _EODDT

    eng.check_exits()
    te.datetime = _real_dt

    assert 'SNDK' not in eng.exchange.positions, '20:00 UTC EOD 必须无条件平仓'
    with get_connection('trading_log.db') as conn:
        row = conn.execute(
            "SELECT exit_type FROM trades WHERE symbol='SNDK' "
            "ORDER BY rowid DESC LIMIT 1").fetchone()
    assert row is not None
    assert row[0] == 'timeout', 'EOD 平仓应记录为 timeout exit_type'


# ────────────────────────────────────────────────────────────
#  R-10: 连亏 6 笔后熔断 + 12h 冷却自动复位 (2026-08-23 阈值 3→6)
# ────────────────────────────────────────────────────────────

def test_r10_consecutive_loss_breaker_and_cooldown():
    from trading.drawdown_monitor import DrawdownMonitor
    # 独立实例 — 避免全局单例被前序测试 (R-1) 的 DB 状态污染
    dm = DrawdownMonitor()
    dm.reset()
    dm.consecutive_losses = 0
    # 隔离 peak_equity: 前序测试会留下高值 (如 2485.80), 使 equity=1000 被判为
    # 60%+ 回撤 → 冷却复位后立即被回撤条件重新熔断 (引擎正确的 fail-safe 行为)
    dm.peak_equity = 1000.0

    # 模拟 6 笔连续亏损 — 第 5 笔不触发, 第 6 笔触发
    for i in range(5):
        dm.record_trade_result(-0.01)
        assert not dm.is_stopped, f'第 {i + 1} 笔亏损不应触发熔断 (阈值 6)'
    assert dm.consecutive_losses == 5

    dm.record_trade_result(-0.03)
    assert dm.consecutive_losses == 6
    assert dm.is_stopped, '第 6 笔连续亏损必须触发熔断'
    assert '连续亏损' in dm.stop_reason

    # 熔断状态下 check_drawdown 应返回 should_stop=True
    state = dm.check_drawdown(950, daily_pnl_pct=-0.01)
    assert state.should_stop

    # 模拟 12h 后 — 自动复位
    dm.stopped_at = datetime.now(timezone.utc) - timedelta(hours=13)
    state = dm.check_drawdown(1000, daily_pnl_pct=0)
    assert not dm.is_stopped, '12h 冷却后应自动复位'
    assert dm.consecutive_losses == 0, '复位后连亏计数应清零'

    # 盈利交易重置连亏计数
    dm.consecutive_losses = 2
    dm.is_stopped = False
    dm.record_trade_result(0.05)
    assert dm.consecutive_losses == 0, '盈利交易必须重置连亏计数'


# ────────────────────────────────────────────────────────────
#  R-11: _reconcile_external_exit 幂等 — 同一 exchange_trade_id 不重复记账
# ────────────────────────────────────────────────────────────

def test_r11_reconcile_idempotent_by_exchange_trade_id():
    eng = _make_engine()
    eng.drawdown_monitor.reset()
    eng.drawdown_monitor.consecutive_losses = 0

    # T-22 加固: 本文件直写持久化 trading_log.db — 先清掉历史运行残留,
    # 幂等断言必须从零状态开始, 不得依赖"上次运行恰好留下的事件"这种偶然态。
    with get_connection('trading_log.db') as conn:
        conn.execute("DELETE FROM trades WHERE trade_id='T_R11'")
        conn.execute("DELETE FROM event_log WHERE trade_id='T_R11' OR data LIKE '%r11_tx_001%'")

    _seed_open_position_event(trade_id='T_R11', entry_price=100.0, direction='LONG')

    eng.exchange = MagicMock()
    eng.exchange._ccxt_symbol.return_value = 'SNDK/USDT:USDT'
    # T-22: 同上, 对账直呼适配器兼容层
    eng.exchange.fetch_my_trades.return_value = [{
        'id': 'r11_tx_001', 'price': 101.0, 'amount': 1.0,
        'timestamp': int(datetime.now(timezone.utc).timestamp() * 1000),
        'fee': {'cost': 0.05, 'currency': 'USDT'},
    }]

    eng._reconcile_external_exit('SNDK')
    with get_connection('trading_log.db') as conn:
        n1 = conn.execute(
            "SELECT COUNT(*) FROM trades WHERE trade_id='T_R11'").fetchone()[0]

    # 同一交易所成交再次对账 (如引擎重启后重复执行) — 不得重复写 trades
    eng._reconcile_external_exit('SNDK')
    with get_connection('trading_log.db') as conn:
        n2 = conn.execute(
            "SELECT COUNT(*) FROM trades WHERE trade_id='T_R11'").fetchone()[0]

    assert n1 == 1, '首次对账必须落一笔'
    assert n2 == 1, '重复对账不得重复记账 (exchange_trade_id 幂等)'


# ────────────────────────────────────────────────────────────
#  T-24: Plan C 保本锁上链 — peak 达标后交易所 SL 替换为保本价 + 幂等
# ────────────────────────────────────────────────────────────

def test_t24_breakeven_stop_armed_on_exchange():
    eng = _make_engine()
    eng.mode = 'paper'
    eng.exchange = MagicMock()
    eng.exchange.submit_stop_loss.return_value = 'oid_be_001'

    from trading import state as _st
    _st.delete_stop('SNDK')

    # peak 101.6 / entry 100 -> peak_pnl +1.6% >= be_threshold 1.5%
    positions = {'SNDK': {'side': 'long', 'entry_price': 100.0, 'quantity': 2.0,
                          'peak_price': 101.6}}
    eng._arm_exchange_breakeven_stops(positions)

    assert eng.exchange.submit_stop_loss.called, 'peak 达标必须把保本单挂上交易所'
    args = eng.exchange.submit_stop_loss.call_args[0]
    assert args[0] == 'SNDK'
    assert args[1] == 'sell'                       # 平多方向
    assert args[2] == 2.0                          # 交易所真实持仓量
    assert abs(args[3] - 100.0 * 1.002) < 1e-9     # be_price = entry x (1+be_buffer)
    # set_stop 必须同步 — 否则 300s 巡检重挂会把保本单退回开仓初始价
    assert abs((_st.get_stop('SNDK') or 0) - 100.2) < 1e-9
    # 条件单记录已更新 (出路径清理依赖)
    assert eng._get_active_stop_orders().get('SNDK', {}).get('sl', {}).get('price') is not None

    # 幂等: 第二周期 (stop 已 >= be_price) 不得重复撤挂
    eng.exchange.submit_stop_loss.reset_mock()
    eng._arm_exchange_breakeven_stops(positions)
    assert not eng.exchange.submit_stop_loss.called, '已武装后不得重复撤挂'

    # 清理测试痕迹 (本文件直写持久化 DB)
    _st.delete_stop('SNDK')
    with get_connection('trading_log.db') as conn:
        conn.execute("DELETE FROM active_stop_orders WHERE symbol='SNDK'")


def test_t24_breakeven_not_armed_below_threshold():
    eng = _make_engine()
    eng.mode = 'paper'
    eng.exchange = MagicMock()

    from trading import state as _st
    _st.delete_stop('SNDK')

    # peak 101.4 / entry 100 -> +1.4% < 1.5% 门槛 — 语义铁律: 未达标绝不上链
    positions = {'SNDK': {'side': 'long', 'entry_price': 100.0, 'quantity': 1.0,
                          'peak_price': 101.4}}
    eng._arm_exchange_breakeven_stops(positions)
    assert not eng.exchange.submit_stop_loss.called
    assert _st.get_stop('SNDK') is None

    # shadow 模式永不挂单 (mode 守卫)
    eng_shadow = _make_engine()
    eng_shadow.exchange = MagicMock()
    positions['SNDK']['peak_price'] = 105.0
    eng_shadow._arm_exchange_breakeven_stops(positions)
    assert not eng_shadow.exchange.submit_stop_loss.called

    _st.delete_stop('SNDK')


# ────────────────────────────────────────────────────────────
#  T-38: 交易所侧 SL/TP 存在性检测双形状兼容 + 巡检愈合
#  根因: 旧检测按 CCXT 'type'/'stopPrice' 键读 HL 原始字典 (键为 oid/isTrigger/
#  triggerPx/orderType) → 恒判 False: 带仓重启必撤挂重下 + SL 丢失无法愈合。
# ────────────────────────────────────────────────────────────

def test_t38_detect_conditional_orders_raw_hl_dicts():
    eng = _make_engine()

    # HL frontendOpenOrders 原始形状 (无 'type'/'stopPrice' 键 — 旧实现误判的形状)
    stops = [{'oid': 11, 'coin': 'xyz:SMSN', 'isTrigger': True, 'triggerPx': 97.0,
              'orderType': 'Stop Market'}]
    regular = [{'oid': 22, 'coin': 'xyz:SMSN', 'isTrigger': False, 'orderType': 'Limit',
                'reduceOnly': True}]
    sl_found, tp_found = eng._detect_exchange_conditional_orders(stops, regular)
    assert sl_found, 'HL 原始 trigger 字典必须判出 SL 存在'
    assert tp_found, 'HL 原始 reduce-only limit 字典必须判出 TP 存在'

    # 字段裁剪形态: orderType/reduceOnly 缺失的裸非 trigger 挂单也是 TP
    sl2, tp2 = eng._detect_exchange_conditional_orders([], [{'oid': 23, 'isTrigger': False}])
    assert not sl2 and tp2

    # 空列表 → 双 False (愈合分支的触发前提)
    sl3, tp3 = eng._detect_exchange_conditional_orders([], [])
    assert not sl3 and not tp3

    # CCXT 归一化形状向后兼容 (未来换回 ccxt 适配器不回退)
    sl4, tp4 = eng._detect_exchange_conditional_orders(
        [{'id': '11', 'type': 'stop_market', 'stopPrice': 97.0}],
        [{'id': '22', 'type': 'limit', 'reduceOnly': True}])
    assert sl4 and tp4

    # regular 里的 trigger 单不得误判为 TP
    sl5, tp5 = eng._detect_exchange_conditional_orders(
        [{'oid': 24, 'isTrigger': True, 'orderType': 'Stop Market'}],
        [{'oid': 24, 'isTrigger': True, 'orderType': 'Stop Market'}])
    assert sl5 and not tp5


def test_t38_startup_no_churn_when_orders_already_on_exchange():
    """带仓重启 + SL/TP 已在交易所 → 不撤挂不重下 (旧实现恒判 False 必撤挂重下)。

    走 _verify_stop_orders 全链: 补挂分支 → 提交路径按交易所事实跳过 →
    T-38 新增刷新快照 → sync 回写本地记录。
    """
    eng = _make_engine()
    eng.mode = 'paper'
    eng.exchange = MagicMock()
    eng.exchange.get_positions.return_value = {
        'SNDK': {'side': 'long', 'entry_price': 100.0, 'quantity': 2.0}
    }
    # HL 原始形状返回 (旧实现读 'type'/'stopPrice' 恒判不存在)
    eng.exchange.fetch_open_orders.side_effect = lambda symbol=None, params=None: (
        [{'oid': 11, 'isTrigger': True, 'triggerPx': 97.0, 'orderType': 'Stop Market',
          'id': '11'}] if (params and params.get('stop')) else
        [{'oid': 22, 'isTrigger': False, 'orderType': 'Limit', 'reduceOnly': True,
          'id': '22', 'limitPx': 108.0}]
    )

    eng._verify_stop_orders()

    assert not eng.exchange.submit_stop_loss.called, 'SL 已在交易所不得重挂 (撤挂=裸奔窗口)'
    assert not eng.exchange.submit_take_profit.called, 'TP 已在交易所不得重挂'
    # 交易所已有但本地记录缺失 → 巡检 sync 回写 (防每周期重进补挂分支)
    sl_rec = eng._get_active_stop_orders().get('SNDK', {}).get('sl', {})
    assert sl_rec.get('order_id') == '11', '交易所已有 SL 必须回写本地记录'
    assert abs(sl_rec.get('price', 0) - 97.0) < 1e-9
    tp_rec = eng._get_active_stop_orders().get('SNDK', {}).get('tp', {})
    assert tp_rec.get('order_id') == '22'
    assert abs(tp_rec.get('price', 0) - 108.0) < 1e-9

    # 清理测试痕迹 (本文件直写持久化 DB)
    with get_connection('trading_log.db') as conn:
        conn.execute("DELETE FROM active_stop_orders WHERE symbol='SNDK'")


def test_t38_patrol_heals_missing_sl_when_tp_record_exists():
    """开仓时 SL 提交失败 (本地只有 tp 记录 + 交易所无 SL) → 300s 巡检补挂。

    旧实现: 本地有 tp 记录 → 不走「无条件单记录」补挂分支, sync 死代码也
    认不出 → 仓位整期缺失交易所侧硬止损。
    """
    eng = _make_engine()
    eng.mode = 'paper'
    eng.exchange = MagicMock()
    eng.exchange.get_positions.return_value = {
        'SNDK': {'side': 'long', 'entry_price': 100.0, 'quantity': 2.0}
    }
    # TP 成功在场 (与本地记录同 oid), SL 全无 — 精确复刻「TP 成功 SL 失败」;
    # SL 账本用可变列表模拟交易所侧状态, 补挂后交易所侧真实存在 (幂等前提)
    exchange_sl = []

    def _fetch_orders(symbol=None, params=None):
        if params and params.get('stop'):
            return list(exchange_sl)
        return [{'oid': 41, 'isTrigger': False, 'orderType': 'Limit', 'reduceOnly': True,
                 'id': '41', 'limitPx': 108.0}]

    def _submit_sl(symbol, side, qty, px):
        exchange_sl.append({'oid': 77, 'isTrigger': True, 'triggerPx': px,
                            'orderType': 'Stop Market', 'id': '77'})
        return '77'

    eng.exchange.fetch_open_orders.side_effect = _fetch_orders
    eng.exchange.submit_stop_loss.side_effect = _submit_sl
    eng.exchange.submit_take_profit.return_value = 'oid_tp_x'

    from trading import state as _st
    _st.delete_stop('SNDK')
    _st.set_stop('SNDK', 97.0)                          # 开仓时持久化的策略级 SL 价
    with get_connection('trading_log.db') as conn:
        conn.execute("DELETE FROM active_stop_orders WHERE symbol='SNDK'")
    # 模拟「TP 成功 SL 失败」: 本地只有 tp 记录
    eng._save_active_stop_order('SNDK', 'tp', '41', 108.0)

    eng._verify_stop_orders()

    assert eng.exchange.submit_stop_loss.called, '巡检必须补挂缺失的交易所侧 SL'
    args = eng.exchange.submit_stop_loss.call_args[0]
    assert args[0] == 'SNDK' and args[1] == 'sell'
    assert args[2] == 2.0
    assert abs(args[3] - 97.0) < 1e-9, '补挂价必须取持久化策略级 SL 价'
    assert not eng.exchange.submit_take_profit.called, 'TP 在场不得重复提交'
    # 补挂后回写本地记录 + 交易所侧真实存在 → 下周期不得重复补挂
    assert eng._get_active_stop_orders().get('SNDK', {}).get('sl', {}).get('order_id') == '77'
    eng._verify_stop_orders()
    assert eng.exchange.submit_stop_loss.call_count == 1, '已补挂不得重复提交'

    _st.delete_stop('SNDK')
    with get_connection('trading_log.db') as conn:
        conn.execute("DELETE FROM active_stop_orders WHERE symbol='SNDK'")


def test_t38_patrol_no_heal_when_sl_on_exchange():
    """SL 已在交易所 (本地记录丢失) → 只 sync 记录, 绝不重复下单。"""
    eng = _make_engine()
    eng.mode = 'paper'
    eng.exchange = MagicMock()
    eng.exchange.get_positions.return_value = {
        'SNDK': {'side': 'long', 'entry_price': 100.0, 'quantity': 2.0}
    }
    eng.exchange.fetch_open_orders.side_effect = lambda symbol=None, params=None: (
        [{'oid': 31, 'isTrigger': True, 'triggerPx': 97.0, 'orderType': 'Stop Market',
          'id': '31'}] if (params and params.get('stop')) else
        [{'oid': 42, 'isTrigger': False, 'orderType': 'Limit', 'reduceOnly': True,
          'id': '42', 'limitPx': 108.0}])

    from trading import state as _st
    _st.delete_stop('SNDK')
    with get_connection('trading_log.db') as conn:
        conn.execute("DELETE FROM active_stop_orders WHERE symbol='SNDK'")

    eng._verify_stop_orders()

    assert not eng.exchange.submit_stop_loss.called, 'SL 已在交易所只 sync 不重挂'
    assert not eng.exchange.submit_take_profit.called, 'TP 已在交易所只 sync 不重挂'
    assert eng._get_active_stop_orders().get('SNDK', {}).get('sl', {}).get('order_id') == '31'

    _st.delete_stop('SNDK')
    with get_connection('trading_log.db') as conn:
        conn.execute("DELETE FROM active_stop_orders WHERE symbol='SNDK'")


# ────────────────────────────────────────────────────────────
#  R-12: 面板 API 冒烟 — 无凭据 503 / 带凭据 200 + JSON 结构
# ────────────────────────────────────────────────────────────

def test_r12_dashboard_api_auth_and_smoke():
    import base64
    os.environ.pop('DASHBOARD_USER', None)
    os.environ.pop('DASHBOARD_PASS', None)
    import importlib
    import dashboard.app as dash_app
    importlib.reload(dash_app)   # 重载使 before_request 重新读环境

    client = dash_app.app.test_client()

    # 未配置凭据 → 503; 服务器上 .env 随 reload 自动重载凭据 → 401 (两者皆为拒绝)
    r = client.get('/api/overview')
    assert r.status_code in (503, 401), f'未携带凭据必须被拒绝, 实际 {r.status_code}'

    # 配置凭据 → 无 Authorization 头 → 401
    os.environ['DASHBOARD_USER'] = 'tester'
    os.environ['DASHBOARD_PASS'] = 'secret'
    r = client.get('/api/overview')
    assert r.status_code == 401, '无凭据访问必须 401'

    # 带正确凭据 → 200 + 概览结构；空库必须明确未知，不冒称空仓/正常
    cred = base64.b64encode(b'tester:secret').decode()
    r = client.get('/api/overview', headers={'Authorization': f'Basic {cred}'})
    assert r.status_code == 200
    data = r.get_json()
    assert isinstance(data, dict), 'overview 必须返回 JSON dict'
    assert data['valid'] is False
    assert data['open_positions'] is None
    assert data['error'], '缺少仓位快照必须明确报告未知'

    # 清理: 移除测试凭据, 防止污染其他测试
    os.environ.pop('DASHBOARD_USER', None)
    os.environ.pop('DASHBOARD_PASS', None)
