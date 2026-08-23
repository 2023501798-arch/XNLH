"""测试网演练 — P0 确认链"眼见为实" (2026-08-23)
====================================================
在 Binance Futures **Testnet** 上真实验证引擎下单链路的关键行为。
测试网与正式账户完全隔离, 使用平台发放的免费假钱。

场景:
  S0  沙箱激活确认: 客户端必须指向 testnet.binancefuture.com
  S1  市价单 happy path: submit → FILLED, 成交价/手续费/交易所单号齐备
  S2  **P0 核心**: 同 clientOrderId 重复提交 → 触发 -4116 恢复分支 →
      fetch_order_by_client_id 找到已成交终态 → FILLED 迁移闭环
      (修复前此路径会卡死在 SUBMITTED, 止损静默降级为 3% 兜底)
  S3  止损条件单挂单/撤单 (reduceOnly STOP_MARKET)
  S4  清场: 撤单 + reduceOnly 平掉演练仓位

钥匙获取: https://testnet.binancefuture.com 登录 (GitHub/Binance) →
底部 API Key 标签 → Generate HMAC Key → 得到 Key/Secret (免费假钱)。
传入方式 (二选一): 环境变量 XNLH_TESTNET_KEY/XNLH_TESTNET_SECRET,
或 --key/--secret 参数。切勿把正式网钥匙传给本脚本 (会被拒)。

用法: python quant/scripts/testnet_rehearsal.py [--symbol BTCUSDT] [--qty 0.002]
"""
import argparse
import os
import sys
import time
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
QUANT_DIR = os.path.dirname(HERE)
if QUANT_DIR not in sys.path:
    sys.path.insert(0, QUANT_DIR)

import trading.exchange as exmod
from trading.exchange import ExchangeAdapter
from trading.models import Order, OrderStatus, OrderType, Direction

RESULTS = []


def record(name, ok, detail='', warn=False):
    RESULTS.append((name, bool(ok) or bool(warn)))
    tag = 'PASS' if ok else ('WARN' if warn else 'FAIL')
    print(f'  [{tag}] {name}' + (f' — {detail}' if detail else ''))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--symbol', default='BTCUSDT')
    ap.add_argument('--qty', type=float, default=None)
    ap.add_argument('--key', default=os.environ.get('XNLH_TESTNET_KEY', ''))
    ap.add_argument('--secret', default=os.environ.get('XNLH_TESTNET_SECRET', ''))
    args = ap.parse_args()

    if not args.key or not args.secret:
        print('缺少测试网钥匙: 设置 XNLH_TESTNET_KEY/XNLH_TESTNET_SECRET 或 --key/--secret')
        print('领取: https://testnet.binancefuture.com -> API Key -> Generate HMAC Key')
        return 2

    # 符号规范化: BTCUSDT → base BTC → 统一交换符号 BTC/USDT:USDT
    # (直接拼 args.symbol+'/USDT:USDT' 会得到畸形的 BTCUSDT/USDT:USDT)
    sym_base = args.symbol[:-4] if args.symbol.endswith('USDT') else args.symbol
    sym_unified = sym_base + '/USDT:USDT'

    print('=' * 70)
    print('  测试网演练开始 —', time.strftime('%Y-%m-%d %H:%M:%S'))
    print('=' * 70)

    # ---- S0: 构造 + 沙箱激活确认 ----
    adapter = ExchangeAdapter(api_key=args.key, api_secret=args.secret, testnet=True)
    # 2026-08-23: 新版 ccxt 对期货 testnet 弹 NotSupported 警告 (官方引导迁移
    # demo trading), 但 testnet.binancefuture.com API 仍在服务 — 用官方提供的
    # disableFuturesSandboxWarning 开关放行 (实测 ping/签名均正常)。
    adapter.exchange.options['disableFuturesSandboxWarning'] = True
    host = str(adapter.exchange.urls)
    record('S0 沙箱指向 testnet', 'testnet.binancefuture.com' in host)

    # 测试网 exchangeInfo 偶发抖动返回不完整 markets 表 — 循环重载直到目标符号可解析
    probe_sym = sym_unified
    market = None
    for attempt in range(1, 6):
        try:
            adapter.exchange.load_markets(attempt > 1)
            market = adapter.exchange.market(probe_sym)
            break
        except Exception:
            print(f'  [rehearsal] markets attempt {attempt}/5 未解析 {probe_sym}, 2s 后重试...')
            time.sleep(2)
    if market is None:
        record('市场就绪', False, probe_sym + ' 连续 5 次未解析 (测试网 exchangeInfo 抖动, 稍后重跑)')
        return 1
    ticker = adapter.exchange.fetch_ticker(market['symbol'])
    last = float(ticker['last'] or ticker['close'])
    # 测试网名义价值门槛 -4164: ≥50 USDT — 按最新价向上取整到步长, 留缓冲至 60
    import math
    amt_min = float(market['limits']['amount']['min'] or 0.001)
    qty = args.qty
    if not qty:
        qty = math.ceil(60.0 / last / amt_min) * amt_min
        qty = max(qty, amt_min)
        qty = round(qty, 8)
    record('市场就绪', True, f'{args.symbol} last={last} qty={qty}')

    # 新版测试网余额在 v3 账户接口 (fetch_balance 的 v2 聚合会返回空)
    try:
        account = adapter.exchange.fapiPrivateV3GetAccount()
        usdt_total = float(account.get('totalWalletBalance') or 0)
    except Exception:
        balance = adapter.exchange.fetch_balance()
        usdt_total = (balance.get('total') or {}).get('USDT', 0)
    if float(usdt_total or 0) <= 0:
        record('测试网余额 (faucet 假钱)', False,
               '账户 0 USDT — 请登录测试网网页领取初始资金 (Assets 页 faucet/领币按钮) 后重跑')
        return 2
    record('测试网余额 (faucet 假钱)', True, f'{usdt_total} USDT')

    # ---- S1: 市价单 happy path ----
    order = Order(id=f'reh_{int(time.time())}', symbol=sym_unified,
                  direction=Direction.LONG, order_type=OrderType.MARKET,
                  quantity=qty, price=None, intent=None)
    adapter.submit_order(order)
    time.sleep(1.5)
    if order.status != OrderStatus.FILLED:
        adapter.exchange.cancel_all_orders(market['symbol'])
        record('S1 市价单 FILLED', False, f'status={order.status.name}')
        return 1
    record('S1 市价单 FILLED', True,
           f'px={order.filled_price} fee={order.fee} eid={str(order.exchange_order_id)[:16]}...')

    # ---- S2a: 自然重复提交 (信息性) — 测试网对市价单可能放行重复 clientOrderId,
    # 不强求触发 -4116; 权威见证在 S2b 用真实终态查询驱动引擎复查链。
    frozen = int(time.time())
    second = Order(id=order.id, symbol=sym_unified, direction=Direction.LONG,
                   order_type=OrderType.MARKET, quantity=qty, price=None, intent=None)
    with patch.object(exmod.time, 'time', lambda: float(frozen)):
        adapter.submit_order(second)
    dup_rejected = second.status != OrderStatus.FILLED
    record('S2a 自然重复提交', True,
           f'status={second.status.name} eid={str(second.exchange_order_id)[:12]} '
           f'({"测试网拒绝了重复" if dup_rejected else "测试网放行了重复市价单"})', warn=True)

    # 直接验证 fetch_order_by_client_id 本体 (指向第一单的已成交终态)
    found = adapter.fetch_order_by_client_id(sym_unified, order.client_order_id)
    record('S2b fetch_order_by_client_id 终态查询',
           isinstance(found, dict) and found.get('status') == 'closed',
           f"status={(found or {}).get('status')} id={str((found or {}).get('id'))[:14]}")

    # ---- S2c: P0 权威见证 — 复刻生产故障态 (SUBMITTED 且无 exchange_order_id),
    # 用真实交易所终态查询驱动引擎 _recheck_submitted_entries 迁移闭环。
    from trading.engine import TradingEngine
    from trading.order_manager import OrderManager
    probe = Order(id=order.id + 'p', symbol=sym_unified, direction=Direction.LONG,
                  order_type=OrderType.MARKET, quantity=qty, price=None, intent=None)
    probe.status = OrderStatus.SUBMITTED          # 故障态: 无 exchange_order_id
    probe.client_order_id = order.client_order_id  # 但 clientOrderId 指向已成交第一单

    shell = TradingEngine.__new__(TradingEngine)   # 跳过 __init__ (无网络/DB 副作用)
    shell.submitted_tracker = {sym_unified: 1}
    shell._recheck_misses = {}
    shell.order_mgr = OrderManager()
    shell.order_mgr.pending_orders = {sym_unified: probe}
    class _Alert:
        def error(self, m):
            print('  [alert]', str(m)[:70])
    shell.alert = _Alert()
    shell.exchange = adapter
    captured = []
    shell._finalize_filled_entry = lambda *a, **k: captured.append(a[0])
    try:
        TradingEngine._recheck_submitted_entries(shell, None, set(), {})
    except Exception as e:
        record('S2c 引擎复查链真数据闭环', False, f'{type(e).__name__}: {e}')
    else:
        record('S2c 引擎复查链真数据闭环 (P0 核心)',
               bool(captured) and probe.status == OrderStatus.FILLED,
               f'finalize_called={bool(captured)} status={probe.status.name} '
               f'eid={str(probe.exchange_order_id)[:14]}')

    # ---- S3: 止损条件单 ----
    sl_price = float(order.filled_price) * 0.97  # -3% 处挂 STOP_MARKET
    sid = adapter.submit_stop_loss(sym_unified, 'sell', order.filled_quantity or qty, sl_price)
    stops = adapter.exchange.fetch_open_orders(market['symbol'], params={'stop': True})
    record('S3 止损条件单挂出', bool(sid) and len(stops) > 0,
           f'algo_id={sid}')

    # ---- S3b: 止盈单 (2026-08-24 补) — 生产 _finalize_filled_entry 同时挂双保护;
    # 只验 SL 不够, TP 挂失败同属"保护单缺失"型静默缺陷。注意生产实现口径:
    # TP = reduceOnly LIMIT 挂单 (Maker 费率, 触及即成交), 不是条件单 —
    # 所以要在全部挂单里找 limit/sell 且价格 ≈ +3% 目标。
    tp_price = float(order.filled_price) * 1.03
    tid = adapter.submit_take_profit(sym_unified, 'sell', order.filled_quantity or qty, tp_price)
    all_open = adapter.exchange.fetch_open_orders(market['symbol'])
    tp_found = False
    for o in all_open:
        if str(o.get('type', '')).lower() == 'limit' and str(o.get('side', '')).lower() == 'sell':
            op = float(o.get('price') or 0)
            if tp_price > 0 and abs(op - tp_price) / tp_price < 0.002:
                tp_found = True
                break
    record('S3b 止盈单挂出 (reduceOnly LIMIT)', bool(tid) and tp_found,
           f'order_id={tid} 符号挂单总数={len(all_open)} (SL 条件单 + TP 限价单)')

    # ---- S4: 清场 (撤全部单 + reduceOnly 平掉本符号所有仓位) ----
    adapter.exchange.cancel_all_orders(market['symbol'])
    positions = adapter.get_positions()
    def _iter_pos(ps):
        if isinstance(ps, dict):
            for s, v in ps.items():
                q = float((v or {}).get('quantity') or v.get('contracts') or 0) if isinstance(v, dict) else 0
                side_now = str((v or {}).get('side', '')).lower() if isinstance(v, dict) else ''
                yield s, q, side_now
        elif isinstance(ps, list):
            for p in ps:
                yield p.get('symbol'), float(p.get('quantity') or 0), str(p.get('side', '')).lower()
    for s, q, side_now in list(_iter_pos(positions))[:10]:
        if not q or s != sym_unified:
            continue
        close_side = 'sell' if side_now in ('long', 'buy') else 'buy'
        try:
            adapter.exchange.create_order(symbol=s, type='market', side=close_side,
                                          amount=abs(q), price=None,
                                          params={'reduceOnly': True})
        except Exception as e:
            print(f'  [cleanup] {s} 平仓失败: {e}')
    time.sleep(1.5)
    positions = adapter.get_positions()
    left = [s for s, q, _ in _iter_pos(positions) if abs(q) > 0 and s == sym_unified]
    record('S4 清场 (撤单+平仓)', len(left) == 0,
           f'剩余仓位 {left}' if left else '')

    n_fail = sum(1 for _, ok in RESULTS if not ok)
    print('=' * 70)
    print(f'  RESULT: {len(RESULTS) - n_fail}/{len(RESULTS)} PASS'
          + ('  ✅ 确认链眼见为实' if not n_fail else f'  FAILED: {[n for n, ok in RESULTS if not ok]}'))
    print('=' * 70)
    return 1 if n_fail else 0


if __name__ == '__main__':
    sys.exit(main())
