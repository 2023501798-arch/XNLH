"""Hyperliquid Testnet 端到端演练 — 割接前全生命周期验证 (T-10)
====================================================================
在 **Hyperliquid Testnet** 上真实验证 HL Broker 适配层 (quant/hl/broker.py)
的开仓 → 止损 → 保本修改 → 平仓全链路。测试网与主网资产完全隔离。

本脚本铁律:
  1. 强制 testnet=True, base_url 必须含 'testnet' 标识, 否则拒绝执行任何写操作。
  2. Agent 私钥只从环境变量 HL_AGENT_PRIVATE_KEY 读取, 严禁硬编码/命令行传入。
  3. 绝不触碰生产库 trading_log.db / alpha_os.db — 本脚本零数据库写入。
  4. 任一步骤失败立即中止, 并 best-effort 清场 (撤单+平仓) 防测试单滞留。

场景 (对齐蓝本 quant/scripts/testnet_rehearsal.py 的 S0-S5 打印风格):
  S0  测试网连接确认: base_url 指向 testnet + Agent/Master 地址格式与授权校验
  S1  资产查询: broker.get_balance() 可用测试 USDC >= $20
  S2  市价开仓与 $10 门禁: ~$15 小额市价多单 → FILLED / 成交价 / szDecimals
      向下截断核对 (SymbolResolver.round_sz) / 128-bit Cloid 格式验证
  S3  条件止损挂单: broker.submit_stop_loss (reduce-only Trigger Market)
  S4  保本修改与撤单快照: 二次 submit_stop_loss 时旧条件单先撤、新单挂入的
      原子防线 (_cancel_existing_trigger_orders), 前后快照对比验证
  S5  清场平仓: Direction.FLAT reduce-only 市价平仓 → 持仓归零 + trade_info 对账单

用法:
  python quant/scripts/testnet_rehearsal_hl.py --dry-run            # 离线走查 (无需 SDK)
  python quant/scripts/testnet_rehearsal_hl.py --symbol XYZ-AAPL    # 真实测试网演练
  python quant/scripts/testnet_rehearsal_hl.py --symbol BTC --notional 15
"""
import argparse
import os
import re
import sys
import time
import uuid
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
QUANT_DIR = os.path.dirname(HERE)
PROJECT_ROOT = os.path.dirname(QUANT_DIR)
for _p in (QUANT_DIR, PROJECT_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# Hyperliquid Testnet 官方 API (与 hyperliquid.utils.constants.TESTNET_API_URL 同值,
# 此处硬编码仅为 dry-run 离线走查时也能核对 S0, 不构成任何秘密信息)
HL_TESTNET_API_URL = 'https://api.hyperliquid-testnet.xyz'

MIN_BALANCE_USD = 20.0     # S1 门禁: 可用测试 USDC 下限
MIN_NOTIONAL_USD = 10.0    # HL 协议层最小名义价值硬门禁
SL_OFFSET = 0.03           # S3 初始止损 -3%
BE_OFFSET = -0.015         # S4 动态止损上移测试 (-1.5%, 模拟止损抬升且低于市价不被立即触发)

ADDR_RE = re.compile(r'^0x[0-9a-fA-F]{40}$')
CLOID_RE = re.compile(r'^0x[0-9a-fA-F]{32}$')   # 128-bit Cloid: 0x + 32-hex

RESULTS = []
DRY = False


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')


def record(name, ok, detail='', warn=False):
    """与蓝本一致的 [PASS]/[FAIL]/[WARN] 记录器; dry-run 模式统一打 [DRY] 防伪造"""
    RESULTS.append((name, bool(ok) or bool(warn)))
    if ok and DRY:
        tag = 'DRY'
    else:
        tag = 'PASS' if ok else ('WARN' if warn else 'FAIL')
    print(f'  [{tag}] {name}' + (f' — {detail}' if detail else ''))


def dump_and_abort(broker, internal_sym, step, detail, response=None):
    """失败立即中止: 打印详细响应体 + best-effort 清场, 防测试单/测试仓滞留"""
    record(step, False, detail)
    if response is not None:
        print(f'  [abort] 详细响应体: {response!r}')
    if broker is not None and not DRY:
        print(f'  [cleanup] 失败中止前 best-effort 清场 {internal_sym} (撤单+FLAT 平仓)...')
        try:
            broker.cancel_all_orders(internal_sym)
        except Exception as e:
            print(f'  [cleanup] cancel_all_orders 失败: {type(e).__name__}: {e}')
        try:
            from trading.models import Order, OrderType, Direction
            flat = Order(id=f'reh_hl_abort_{int(time.time())}', symbol=internal_sym,
                         direction=Direction.FLAT, order_type=OrderType.MARKET,
                         quantity=0.0, price=None, intent=None)
            broker.submit_order(flat)
        except Exception as e:
            print(f'  [cleanup] FLAT 平仓失败: {type(e).__name__}: {e}')
    print('=' * 70)
    print(f'  RESULT: FAILED at {step} — {detail}')
    print('=' * 70)
    sys.exit(1)


# =====================================================================
#  Dry-run: 离线走查全流程逻辑 (不 import broker, 不发任何网络请求)
# =====================================================================
def dry_walkthrough(args, resolver) -> int:
    """在无 hyperliquid-python-sdk / eth-account 依赖时验证脚本结构与精度逻辑"""
    internal_sym = resolver.from_hl_symbol(args.symbol)
    hl_sym = resolver.to_hl_symbol(args.symbol)
    api_name = resolver.to_api_name(args.symbol)
    info = resolver.get_info(args.symbol)
    sim_px = args.dry_price

    print(f'\n-- S0 测试网连接确认 (dry-run 走查) --')
    record('S0 base_url 强制 testnet', 'testnet' in HL_TESTNET_API_URL,
           f'将以 HyperliquidBroker(testnet=True) 构造, base_url={HL_TESTNET_API_URL}')
    record('S0 私钥来源 = 环境变量 HL_AGENT_PRIVATE_KEY',
           not args.__dict__.get('private_key', False),
           f"env 已设置={bool(os.getenv('HL_AGENT_PRIVATE_KEY'))} (dry-run 不要求)")

    print(f'\n-- S1 资产查询 (dry-run 走查) --')
    print(f'  [DRY] 将调用 broker.get_balance() 并断言 free >= ${MIN_BALANCE_USD}')
    record('S1 get_balance() >= $20 USDC', True, '干跑跳过真实查询')

    print(f'\n-- S2 市价开仓与 $10 门禁 (dry-run 走查) --')
    print(f'  [DRY] 标的解析: {args.symbol} -> hl={hl_sym} api={api_name} 内部={internal_sym}')
    print(f'  [DRY] 精度元数据: szDecimals={info["szDecimals"]} '
          f'priceDecimals={info["price_decimals"]} step={info["step_size"]} min_cost=${info["min_cost"]}')
    qty_raw = args.notional / sim_px
    qty = resolver.round_sz(internal_sym, qty_raw)
    print(f'  [DRY] 模拟价格 {sim_px} -> 原始量 {qty_raw:.10f} '
          f'-> round_sz 向下截断 {qty} (format_sz={resolver.format_sz(internal_sym, qty_raw)})')
    record('S2 szDecimals 向下截断 (round_sz floor 语义)',
           qty > 0 and qty <= qty_raw,
           f'{qty_raw:.10f} -> {qty}')
    notional = qty * sim_px
    record(f'S2 $10 最小名义价值门禁', notional >= MIN_NOTIONAL_USD,
           f'截断后名义 ${notional:.2f} >= ${MIN_NOTIONAL_USD} '
           f'{"(通过, broker.submit_order 不会 REJECT)" if notional >= MIN_NOTIONAL_USD else "(不足, 真实模式会被 broker 拒单 — 请调高 --notional 或 --dry-price)"}')
    fake_cloid = f'0x{uuid.uuid4().hex}'
    record('S2 128-bit Cloid 格式 (0x+32hex)', bool(CLOID_RE.match(fake_cloid)),
           f'将随 Order(client_order_id=signer.generate_cloid()) 提交, 样例={fake_cloid}')
    print(f'  [DRY] 将提交: Order(id=reh_hl_*, symbol={internal_sym}, direction=Direction.LONG, '
          f'order_type=OrderType.MARKET, quantity={qty}, price=None, intent=None)')
    print(f'  [DRY] 将调用: broker.set_safe_leverage_and_margin_mode([{internal_sym!r}], leverage={args.leverage}) '
          f'+ broker.submit_order(order) -> 断言 FILLED/filled_price/filled_quantity')

    print(f'\n-- S3 条件止损挂单 (dry-run 走查) --')
    sl_px = resolver.round_px(internal_sym, sim_px * (1 - SL_OFFSET))
    print(f'  [DRY] 将调用 broker.submit_stop_loss({internal_sym!r}, "sell", {qty}, {sl_px})')
    print(f'  [DRY] broker 内部: _cancel_existing_trigger_orders(is_tp=False) -> '
          f'exchange.order(trigger/sl, reduce_only=True) -> 返回 resting oid')
    record('S3 止损参数已构造 (reduce-only trigger market)', True,
           f'sl_px={sl_px} (-{SL_OFFSET:.0%})')

    print(f'\n-- S4 保本修改与撤单快照 (dry-run 走查) --')
    be_px = resolver.round_px(internal_sym, sim_px * (1 + BE_OFFSET))
    print(f'  [DRY] 将二次调用 broker.submit_stop_loss({internal_sym!r}, "sell", {qty}, {be_px})')
    print(f'  [DRY] 原子防线: 二次调用内部先 _cancel_existing_trigger_orders 撤旧 SL, '
          f'再挂新单; 前后 fetch_open_orders(params={{"stop": True}}) 快照对比, '
          f'断言旧 oid 消失 + 新 oid 唯一 + triggerPx≈{be_px}')
    record('S4 保本线已构造 (旧撤新挂走 broker 内建防线)', True,
           f'breakeven_px={be_px} (+{BE_OFFSET:.1%})')

    print(f'\n-- S5 清场平仓 (dry-run 走查) --')
    print(f'  [DRY] 将调用 broker.cancel_all_orders({internal_sym!r}) 清掉全部残留条件单')
    print(f'  [DRY] 将提交: Order(direction=Direction.FLAT, order_type=OrderType.MARKET) '
          f'-> broker 自动转 reduce_only IOC 并对齐真实持仓量 -> 返回 trade_info 对账字典')
    print(f'  [DRY] 将调用 broker.get_positions() 断言 {internal_sym!r} 持仓归零')
    record('S5 FLAT reduce-only 平仓 + trade_info 对账单流程', True, '干跑跳过真实下单')

    n_fail = sum(1 for _, ok in RESULTS if not ok)
    print('=' * 70)
    print(f'  RESULT: DRY-RUN 走查完成 {len(RESULTS) - n_fail}/{len(RESULTS)} 项 '
          '(全部为离线模拟, 未发送任何真实订单)'
          + ('' if not n_fail else f'  FAILED: {[n for n, ok in RESULTS if not ok]}'))
    print('=' * 70)
    return 1 if n_fail else 0


# =====================================================================
#  Live: Hyperliquid Testnet 真实演练
# =====================================================================
def live_run(args, resolver) -> int:
    # ---- 延迟导入: SDK 依赖 (hyperliquid-python-sdk / eth_account) 仅真实模式需要 ----
    try:
        from trading.models import Order, OrderStatus, OrderType, Direction
        try:
            from quant.hl.broker import HyperliquidBroker
        except ModuleNotFoundError:
            from hl.broker import HyperliquidBroker
    except ImportError as e:
        print(f'FATAL: 依赖缺失无法真实演练: {type(e).__name__}: {e}')
        print('  请先安装: pip install hyperliquid-python-sdk eth_account  (看板 T-01)')
        print('  或使用 --dry-run 做离线结构走查。')
        return 2

    if not os.getenv('HL_AGENT_PRIVATE_KEY', '').strip():
        print('FATAL: 缺少 Agent 私钥 — 仅支持环境变量 HL_AGENT_PRIVATE_KEY 注入 (严禁硬编码)。')
        print('  Master 地址可选经 HL_ACCOUNT_ADDRESS 注入 (未设则 Master=Agent)。')
        return 2

    broker = None
    internal_sym = resolver.from_hl_symbol(args.symbol)

    # ---- S0: 测试网连接确认 ----
    print(f'\n-- S0 测试网连接确认 --')
    broker = HyperliquidBroker(testnet=True, base_url=args.base_url or None,
                               timeout=args.timeout)
    if not broker.is_testnet or 'testnet' not in str(broker.base_url).lower():
        dump_and_abort(broker, internal_sym, 'S0 沙箱指向 testnet',
                       f'base_url={broker.base_url!r} 不含 testnet 标识 — 拒绝执行任何写操作')
    record('S0 沙箱指向 testnet', True, f'base_url={broker.base_url}')
    if broker.info is None or broker.exchange is None:
        dump_and_abort(broker, internal_sym, 'S0 SDK 客户端初始化',
                       f'info={broker.info is not None} exchange={broker.exchange is not None} '
                       '— 客户端构造失败, 无法演练')
    record('S0 Info/Exchange 客户端就绪', True,
           f'perp_dexs={broker.perp_dexs}')

    agent_ok = bool(ADDR_RE.match(broker.agent_address or ''))
    master_ok = bool(ADDR_RE.match(broker.account_address or ''))
    if not (agent_ok and master_ok):
        dump_and_abort(broker, internal_sym, 'S0 钱包地址格式',
                       f'agent={broker.agent_address!r} master={broker.account_address!r} '
                       '不符合 0x+40hex 以太坊地址格式')
    record('S0 Agent/Master 地址格式有效', True,
           f'agent={broker.agent_address[:10]}... master={broker.account_address[:10]}... '
           f'ephemeral={getattr(broker.signer, "is_ephemeral", "?")}')

    # Agent 授权链上校验 (extraAgents, 只读)。测试网 API Wallet 授权不一定回显,
    # 校验失败按 WARN 处理, 真正的权威见证在 S2 下单能否被 L1 接受。
    same_wallet = broker.agent_address.lower() == broker.account_address.lower()
    try:
        try:
            from quant.hl.client import HyperliquidClient
        except ModuleNotFoundError:
            from hl.client import HyperliquidClient
        client = HyperliquidClient(base_url=broker.base_url)
        appr = client.check_agent_approval(broker.account_address, broker.agent_address)
        record('S0 check_agent_approval (Master->Agent 授权)',
               bool(appr.get('approved')),
               f"approved={appr.get('approved')} agents={len(appr.get('agents') or [])}"
               + (' (Master=Agent 同钱包, 无需授权)' if same_wallet else ''),
               warn=not appr.get('approved'))
    except Exception as e:
        record('S0 check_agent_approval (Master->Agent 授权)', True,
               f'只读校验异常 {type(e).__name__}: {str(e)[:80]} — 以 S2 实单为准',
               warn=True)

    # ---- S1: 资产查询 ----
    print(f'\n-- S1 资产查询 (get_balance) --')
    bal = broker.get_balance()
    if bal is None:
        dump_and_abort(broker, internal_sym, 'S1 get_balance',
                       '返回 None — Info 查询失败, 详见 broker 日志')
    free = float(bal.get('free') or 0.0)
    total = float(bal.get('total') or 0.0)
    if free < MIN_BALANCE_USD and total < MIN_BALANCE_USD:
        dump_and_abort(broker, internal_sym, f'S1 测试网余额 >= ${MIN_BALANCE_USD}',
                       f'free={free} total={total} — 请在 HL Testnet 领取测试 USDC 后重跑',
                       response=bal)
    record(f'S1 测试网余额 >= ${MIN_BALANCE_USD}', True,
           f'total={total:.2f} free={free:.2f} used={bal.get("used"):.2f} USDC')

    # ---- S2: 市价开仓与 $10 门禁 ----
    print(f'\n-- S2 市价开仓 (~${args.notional:.0f} LONG) 与 $10 门禁 --')
    if not broker.set_safe_leverage_and_margin_mode([internal_sym], leverage=args.leverage):
        record(f'S2 杠杆设置 {args.leverage}x Cross', True,
               'update_leverage 返回非 ok (测试网可能已预置) — 继续以实单为准', warn=True)
    else:
        record(f'S2 杠杆设置 {args.leverage}x Cross', True, internal_sym)

    try:
        last_px = broker.get_price(internal_sym)
    except Exception as e:
        dump_and_abort(broker, internal_sym, 'S2 get_price',
                       f'{type(e).__name__}: {e} — 测试网可能无 {internal_sym} 流动性, '
                       '尝试 --symbol BTC')
    qty_raw = args.notional / last_px
    qty = resolver.round_sz(internal_sym, qty_raw)
    if qty <= 0 or qty * last_px < MIN_NOTIONAL_USD:
        dump_and_abort(broker, internal_sym, 'S2 $10 最小名义价值门禁',
                       f'px={last_px} qty_raw={qty_raw:.10f} 截断后 qty={qty} '
                       f'名义 ${qty * last_px:.2f} < ${MIN_NOTIONAL_USD} — 调高 --notional')
    record('S2 szDecimals 向下截断核对 (round_sz)', qty <= qty_raw,
           f'px={last_px} {qty_raw:.10f} -> {qty} '
           f'(szDecimals={resolver.get_info(internal_sym)["szDecimals"]}) 名义=${qty * last_px:.2f}')

    entry = Order(id=f'reh_hl_{int(time.time())}', symbol=internal_sym,
                  direction=Direction.LONG, order_type=OrderType.MARKET,
                  quantity=qty, price=None, intent=None)
    broker.submit_order(entry)
    time.sleep(1.0)
    if entry.status != OrderStatus.FILLED:
        dump_and_abort(broker, internal_sym, 'S2 市价单 FILLED',
                       f'status={entry.status.name} qty={entry.quantity}',
                       response=entry.to_dict())
    record('S2 市价多单 FILLED', True,
           f'px={entry.filled_price} sz={entry.filled_quantity} fee={entry.fee:.6f} '
           f'oid={str(entry.exchange_order_id)[:16]}')
    filled_sz = float(entry.filled_quantity or 0)
    record('S2 成交量按 szDecimals 截断 (floor 复核)',
           filled_sz > 0 and abs(filled_sz - resolver.round_sz(internal_sym, filled_sz)) < 1e-12,
           f'filled_quantity={filled_sz} == round_sz({filled_sz})='
           f'{resolver.round_sz(internal_sym, filled_sz)}')
    cloid = str(entry.client_order_id or '')
    record('S2 128-bit Cloid 正确返回 (0x+32hex)', bool(CLOID_RE.match(cloid)), cloid)

    # 持仓落地见证
    pos_now = (broker.get_positions() or {}).get(internal_sym)
    if not pos_now or abs(float(pos_now.get('quantity') or 0)) < 1e-12:
        dump_and_abort(broker, internal_sym, 'S2 持仓落地 (get_positions)',
                       f'{internal_sym} 无持仓记录', response=pos_now)
    record('S2 持仓落地 get_positions', True,
           f"side={pos_now.get('side')} qty={pos_now.get('quantity')} "
           f"entry={pos_now.get('entry_price')} lev={pos_now.get('leverage')}x")

    pos_qty = float(pos_now.get('quantity') or filled_sz)
    fill_px = float(pos_now.get('entry_price') or entry.filled_price or last_px)

    # ---- S3: 条件止损挂单 ----
    print(f'\n-- S3 条件止损挂单 (reduce-only Trigger Market) --')
    sl_px = resolver.round_px(internal_sym, fill_px * (1 - SL_OFFSET))
    sl_oid = broker.submit_stop_loss(internal_sym, 'sell', pos_qty, sl_px)
    if not sl_oid:
        dump_and_abort(broker, internal_sym, 'S3 submit_stop_loss 返回 oid',
                       '返回 None — 条件单挂出失败, 仓位裸奔风险, 立即清场')
    stops = broker.fetch_open_orders(internal_sym, params={'stop': True})
    sl_seen = any(str(o.get('oid')) == str(sl_oid) for o in stops)
    if not sl_seen:
        dump_and_abort(broker, internal_sym, 'S3 止损单交易所可见',
                       f'oid={sl_oid} 不在 fetch_open_orders(stop=True) 快照中',
                       response=stops)
    record('S3 reduce-only 止损条件单挂出', True,
           f'oid={sl_oid} triggerPx={sl_px} (-{SL_OFFSET:.0%}) 条件单数={len(stops)}')

    # ---- S4: 保本修改与撤单快照 (旧撤新挂原子防线) ----
    print(f'\n-- S4 保本修改 (二次 submit_stop_loss: 旧撤 + 新挂) --')
    before = broker.fetch_open_orders(internal_sym, params={'stop': True})
    before_oids = {str(o.get('oid')) for o in before}
    be_px = resolver.round_px(internal_sym, fill_px * (1 + BE_OFFSET))
    be_oid = broker.submit_stop_loss(internal_sym, 'sell', pos_qty, be_px)
    if not be_oid:
        dump_and_abort(broker, internal_sym, 'S4 保本止损重新挂入',
                       f'新 SL (triggerPx={be_px}) 挂出失败 — 旧单可能已被撤, 仓位裸奔, 立即清场')
    time.sleep(1.0)
    after = broker.fetch_open_orders(internal_sym, params={'stop': True})
    after_oids = {str(o.get('oid')) for o in after}
    old_gone = str(sl_oid) not in after_oids
    new_live = str(be_oid) in after_oids
    sl_only = len([o for o in after
                   if 'sl' in str(o.get('orderType', '')).lower()
                   or 'trigger' in str(o.get('orderType', '')).lower()
                   or o.get('isTrigger')]) <= 1
    if not (old_gone and new_live):
        dump_and_abort(broker, internal_sym, 'S4 旧撤新挂原子防线',
                       f'old_oid={sl_oid} 已撤={old_gone}, new_oid={be_oid} 在挂={new_live}',
                       response={'before': sorted(before_oids), 'after': sorted(after_oids)})
    record('S4 旧条件单先撤 (撤单快照对比)', old_gone,
           f'before={sorted(before_oids)} after={sorted(after_oids)}')
    record('S4 新保本条件单挂入且无重复止损', new_live and sl_only,
           f'new_oid={be_oid} triggerPx={be_px} (+{BE_OFFSET:.1%}) SL类挂单唯一={sl_only}')

    # ---- S5: 清场平仓 (FLAT reduce-only + trade_info 对账单) ----
    print(f'\n-- S5 清场平仓 (cancel_all + Direction.FLAT reduce-only) --')
    broker.cancel_all_orders(internal_sym)
    leftover = broker.fetch_open_orders(internal_sym, params={'stop': True})
    record('S5 残留条件单全部撤销', len(leftover) == 0,
           f'剩余挂单={[(o.get("oid"), o.get("orderType")) for o in leftover]}')

    flat = Order(id=f'reh_hl_flat_{int(time.time())}', symbol=internal_sym,
                 direction=Direction.FLAT, order_type=OrderType.MARKET,
                 quantity=pos_qty, price=None, intent=None)
    trade_info = broker.submit_order(flat)
    time.sleep(1.0)
    if flat.status not in (OrderStatus.FILLED, OrderStatus.CANCELLED):
        dump_and_abort(broker, internal_sym, 'S5 FLAT 平仓单终态',
                       f'status={flat.status.name}', response=flat.to_dict())
    record('S5 FLAT reduce-only 平仓成交', flat.status == OrderStatus.FILLED,
           f'exit_px={flat.filled_price} sz={flat.filled_quantity} '
           f'fee={flat.fee:.6f} oid={str(flat.exchange_order_id)[:16]}')
    if isinstance(trade_info, dict):
        record('S5 同源对账单 trade_info 输出', True,
               ' | '.join(f'{k}={trade_info.get(k)}' for k in
                          ('symbol', 'side', 'quantity', 'entry_price',
                           'exit_price', 'pnl', 'pnl_pct', 'fee')))
    else:
        record('S5 同源对账单 trade_info 输出', True,
               f'FLAT 未返回 trade_info 字典 (实际={trade_info!r}) — 成交状态已另行见证',
               warn=True)

    broker._clear_cache()
    time.sleep(2.0)
    positions = broker.get_positions()
    left = positions.get(internal_sym) if isinstance(positions, dict) else None
    left_qty = abs(float((left or {}).get('quantity') or 0))
    if left_qty > 1e-12:
        dump_and_abort(broker, internal_sym, 'S5 持仓归零',
                       f'{internal_sym} 仍余 {left_qty}', response=positions)
    record('S5 持仓归零 (get_positions)', True, f'{internal_sym} 已无活跃头寸')

    n_fail = sum(1 for _, ok in RESULTS if not ok)
    print('=' * 70)
    print(f'  RESULT: {len(RESULTS) - n_fail}/{len(RESULTS)} PASS'
          + ('  HL Testnet 全生命周期眼见为实' if not n_fail
             else f'  FAILED: {[n for n, ok in RESULTS if not ok]}'))
    print('=' * 70)
    return 1 if n_fail else 0


def main() -> int:
    global DRY
    ap = argparse.ArgumentParser(
        description='Hyperliquid Testnet 端到端演练 (T-10): 开仓->止损->保本->平仓。'
                    '私钥仅从环境变量 HL_AGENT_PRIVATE_KEY 读取。')
    ap.add_argument('--symbol', default='XYZ-AAPL',
                    help='演练标的 (默认 XYZ-AAPL; 亦支持 BTC / AAPL 等 resolver 别名)')
    ap.add_argument('--notional', type=float, default=15.0,
                    help='S2 市价开仓目标名义价值 USD (默认 15, 须使截断后 >= $10 门禁)')
    ap.add_argument('--leverage', type=int, default=2,
                    help='演练杠杆 (默认 2x Cross, 与生产 set_safe_leverage 同口径)')
    ap.add_argument('--dry-run', action='store_true',
                    help='离线走查全流程逻辑, 不发任何真实订单 (无需 SDK/网络/私钥)')
    ap.add_argument('--dry-price', type=float, default=150.0,
                    help='dry-run 模式下的模拟价格 (默认 150.0)')
    ap.add_argument('--base-url', default=os.environ.get('HL_TESTNET_BASE_URL', ''),
                    help='显式 testnet base_url 覆盖 (必须含 testnet 标识, 否则 S0 拒绝执行)')
    ap.add_argument('--timeout', type=float, default=10.0, help='HTTP 超时秒数')
    args = ap.parse_args()
    DRY = bool(args.dry_run)

    print('=' * 70)
    print(f'  Hyperliquid Testnet 演练开始 — {_utc_now()}'
          + ('  [DRY-RUN 离线走查]' if DRY else ''))
    print(f'  symbol={args.symbol} notional=${args.notional} leverage={args.leverage}x')
    print('=' * 70)

    # SymbolResolver 为纯 stdlib 实现, dry/live 均可导入 (元数据缺失时有防御性默认值)
    try:
        try:
            from quant.hl.symbols import SymbolResolver
        except ModuleNotFoundError:
            from hl.symbols import SymbolResolver
        resolver = SymbolResolver()
    except Exception as e:
        print(f'FATAL: SymbolResolver 导入失败: {type(e).__name__}: {e}')
        return 2

    if args.base_url and 'testnet' not in args.base_url.lower():
        print(f'FATAL: --base-url {args.base_url!r} 不含 testnet 标识 — 本脚本仅限测试网, 拒绝执行。')
        return 2

    try:
        return dry_walkthrough(args, resolver) if DRY else live_run(args, resolver)
    except SystemExit:
        raise
    except KeyboardInterrupt:
        print('\nFATAL: 用户中断 — 请立即手工检查测试网是否有残留挂单/仓位!')
        return 130
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f'FATAL: 未预期异常 {type(e).__name__}: {e}')
        return 1


if __name__ == '__main__':
    sys.exit(main())
