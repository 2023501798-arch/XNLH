"""
Exchange Adapter — Interface to exchange API.
=============================================
Abstracts exchange-specific logic.
Swap this file to switch exchanges (Binance → OKX).
"""
import ccxt
import time
from typing import Optional

from trading.models import Order, OrderStatus, OrderType, Direction


class ExchangeAdapter:
    """
    Exchange Adapter v1 — Binance Futures.
    """

    def __init__(self, api_key: str = '', api_secret: str = '',
                 testnet: bool = True, proxy: str = None):
        config = {
            'enableRateLimit': True,
            'timeout': 10000,  # 10秒超时，防止API断线时hang住
            'options': {'defaultType': 'future'},
        }

        if api_key and api_secret:
            config['apiKey'] = api_key
            config['secret'] = api_secret

        if testnet:
            config['sandbox'] = True

        if proxy:
            config['proxies'] = {
                'http': proxy,
                'https': proxy,
            }

        self.exchange = ccxt.binance(config)
        self.fee_taker = 0.0005  # Binance USDT-M VIP0 taker fee (0.05%)
        self.fee_maker = 0.0002  # Binance USDT-M VIP0 maker fee (0.02%)

    def _ccxt_symbol(self, symbol: str) -> str:
        """Convert a base symbol to CCXT symbol format: 'SNDK' → 'SNDK/USDT:USDT'."""
        if '/' not in symbol:
            return f'{symbol}/USDT:USDT'
        return symbol

    def set_safe_leverage_and_margin_mode(self, symbols: list, leverage: int = 1) -> bool:
        """Set margin mode to CROSS and leverage to 1x for all trading symbols on Binance Futures."""
        success = True
        for symbol in symbols:
            ccxt_symbol = self._ccxt_symbol(symbol)
            try:
                # Set Margin Mode (CROSS)
                try:
                    self.exchange.set_margin_mode('CROSS', ccxt_symbol)
                    print(f'  {symbol}: Margin mode set to CROSS successfully.')
                except Exception as e:
                    # Ignore "No need to change margin type" errors
                    if 'No need to change margin type' not in str(e) and 'No change' not in str(e):
                        print(f'  {symbol}: Margin mode set failed: {e}')
                        success = False
                    else:
                        print(f'  {symbol}: Margin mode is already CROSS.')

                # Set Leverage
                # ccxt 4.5.x: float leverage 会被 binance 端丢弃 (-1102), 必须 int
                try:
                    lev_int = int(leverage)
                    self.exchange.set_leverage(lev_int, ccxt_symbol)
                    print(f'  {symbol}: Leverage set to {lev_int}x successfully.')
                except Exception as e:
                    print(f'  {symbol}: Leverage set failed: {e}')
                    success = False

            except Exception as e:
                print(f'  {symbol}: Leverage and Margin setup failed: {e}')
                success = False
        return success

    def submit_order(self, order: Order, max_retries: int = 3) -> Optional[dict]:
        """Submit order to exchange with retry logic.
        
        Returns trade_info dict if position closed, else None.
        Retries up to max_retries times on transient failures (1s delay between attempts).
        """
        side = 'buy' if order.direction.value == 1 else 'sell'
        ccxt_symbol = self._ccxt_symbol(order.symbol)

        # Determine side for FLAT exits (only need to do this once, not per retry)
        pos_side = 'long'
        entry_price = 0.0
        entry_time = ''
        is_reduce_only = False
        if order.direction == Direction.FLAT:
            is_reduce_only = True
            # P0-6: Validate against actual exchange position first to prevent wrong-direction orders
            try:
                exchange_positions = self.get_positions()
                if order.symbol in exchange_positions:
                    actual_pos = exchange_positions[order.symbol]
                    pos_side = actual_pos.get('side', 'long')
                    entry_price = actual_pos.get('entry_price', 0)
                    # Use actual position quantity to avoid over-filling
                    actual_qty = actual_pos.get('quantity', 0)
                    if actual_qty > 0:
                        order.quantity = actual_qty
                else:
                    # No position on exchange — reduceOnly order will be rejected, which is safe
                    print(f"  [Exchange] No open position for {order.symbol} on exchange, FLAT order will be reduce-only (rejected if no position)")
            except Exception as pos_err:
                print(f"  [Exchange] Warning: Failed to verify exchange position for FLAT exit: {pos_err}")
                # Fallback to event_log lookup — only use unclosed positions
                try:
                    from trading.db import get_connection
                    import json
                    with get_connection("trading_log.db") as conn:
                        row = conn.execute(
                            "SELECT trade_id, data, created_at FROM event_log WHERE symbol=? AND event_type='position_opened' AND trade_id NOT IN (SELECT trade_id FROM event_log WHERE event_type='position_closed') ORDER BY created_at DESC LIMIT 1",
                            (order.symbol,)
                        ).fetchone()
                        if row:
                            evt_data = json.loads(row[1])
                            pos_side = 'long' if evt_data.get('direction', 'LONG').upper() == 'LONG' else 'short'
                            entry_price = evt_data.get('entry_price', 0)
                            entry_time = row[2]
                except Exception as e2:
                    print(f"  [Exchange] Warning fetching active trade for exit: {e2}")
            
            side = 'sell' if pos_side == 'long' else 'buy'

        # P0-5: Generate deterministic clientOrderId ONCE before retry loop (prevents duplicate orders on retry)
        # P0-补强 (2026-08-24 测试网演练发现): 官方限制 clientOrderId ≤36 字符且仅允许
        # [A-Za-z0-9_-]; 旧格式含符号路径(AAOI/USDT:USDT 的 / 与 :)必超限被 -4015 拒收。
        # 改为确定性摘要式: 同订单重试恒同值 (幂等语义不变), 长度恒 ≤32。
        import hashlib as _hashlib
        import re as _re
        _oid_raw = f'{order.symbol}|{order.direction.name}|{int(time.time())}|{order.id}'
        _oid_digest = _hashlib.md5(_oid_raw.encode()).hexdigest()[:12]
        _oid_tail = _re.sub(r'[^A-Za-z0-9]', '', str(order.id))[-18:]
        client_oid = f'x{_oid_digest}{_oid_tail}'
        order.client_order_id = client_oid  # P0 (2026-08-24): 暴露给 engine 复查链路按 clientOrderId 重查终态

        # === Retry Loop ===
        last_error = None
        for attempt in range(1, max_retries + 1):
            try:
                if order.order_type.value == 'market' or order.direction == Direction.FLAT:
                    # P0-4: FLAT orders must be reduceOnly to prevent opening reverse positions
                    params = {'newClientOrderId': client_oid}
                    if is_reduce_only:
                        params['reduceOnly'] = True
                    result = self.exchange.create_market_order(
                        symbol=ccxt_symbol,
                        side=side,
                        amount=order.quantity,
                        params=params,
                    )
                else:
                    result = self.exchange.create_limit_order(
                        symbol=ccxt_symbol,
                        side=side,
                        amount=order.quantity,
                        price=order.price,
                    )

                order.exchange_order_id = result.get('id')
                
                # Check if order is closed/filled immediately (market fills)
                status = result.get('status', '')
                if status == 'closed':
                    order.status = OrderStatus.FILLED
                    filled_price = result.get('average', result.get('price'))
                    
                    # Fetch order from exchange if average is None (common for Binance Futures market orders)
                    if (filled_price is None or filled_price == 0) and order.exchange_order_id:
                        try:
                            fetched_order = self.exchange.fetch_order(order.exchange_order_id, ccxt_symbol)
                            if fetched_order:
                                result = fetched_order
                                filled_price = result.get('average', result.get('price'))
                        except Exception as fetch_err:
                            print(f"  [Exchange] Warning fetching order details: {fetch_err}")
                    
                    # Fallback to current ticker price if still None
                    if filled_price is None or filled_price == 0:
                        filled_price = self.get_price(order.symbol)
                        
                    order.filled_price = filled_price
                    order.filled_quantity = result.get('filled', order.quantity)
                    fee_info = result.get('fee')
                    order.fee = fee_info.get('cost', 0) if isinstance(fee_info, dict) else 0
                    
                    # If this was a FLAT exit order, construct and return trade_info to match ShadowExchange
                    if order.direction == Direction.FLAT:
                        exit_price = order.filled_price
                        qty = order.filled_quantity
                        fee_exit = order.fee

                        # P0-FIX #1: 补扣 entry 侧手续费
                        # 旧代码只扣了 exit fee (pnl -= fee)，漏扣 entry fee
                        fee_entry = entry_price * qty * 0.0005  # 0.05% taker fee
                        fee_total = fee_entry + fee_exit

                        if entry_price > 0:
                            if pos_side == 'long':
                                pnl = (exit_price - entry_price) * qty
                            else:
                                pnl = (entry_price - exit_price) * qty
                            pnl_pct = pnl / (entry_price * qty)
                        else:
                            pnl = 0.0
                            pnl_pct = 0.0

                        pnl -= fee_total

                        return {
                            'symbol': order.symbol,
                            'side': pos_side,
                            'quantity': qty,
                            'entry_price': entry_price if entry_price > 0 else exit_price,
                            'exit_price': exit_price,
                            'pnl': pnl,
                            'pnl_pct': pnl_pct,
                            'entry_time': entry_time,
                            'fee': fee_total
                        }

                    # Successfully filled — return
                    return None
                else:
                    # Market order returned non-'closed' status (e.g. 'open', 'new')
                    # This is unusual for market orders; retry after brief delay
                    if attempt < max_retries:
                        print(f'  [Exchange] Order status={status} (not filled) for {order.symbol}, retry {attempt}/{max_retries}...')
                        time.sleep(1)
                        continue
                    else:
                        print(f'  [Exchange] Order status={status} after {max_retries} attempts for {order.symbol}')
                        order.status = OrderStatus.SUBMITTED
                        return None

            except Exception as e:
                last_error = e
                # P2 (2026-08-16): 网络超时但交易所已受理时, 重试同 clientOrderId
                # 会被 -4116 (duplicate) 拒绝 — 说明首单大概率已落地, 不得标 REJECTED
                # (否则下周期重新生成新 order.id → 新 clientOrderId → 重复开仓)。
                # 按 clientOrderId 找回; 市价单通常瞬时成交不在挂单里, 保守置 SUBMITTED,
                # 交给下一周期持仓对账 + _verify_stop_orders (5min) 补挂 SL 兜底。
                if '-4116' in str(e) or 'duplicate' in str(e).lower():
                    try:
                        for o in self.exchange.fetch_open_orders(ccxt_symbol):
                            if o.get('clientOrderId') == client_oid:
                                order.exchange_order_id = o.get('id')
                                o_status = o.get('status', 'open')
                                order.status = OrderStatus.FILLED if o_status == 'closed' else OrderStatus.SUBMITTED
                                if order.status == OrderStatus.FILLED:
                                    order.filled_price = o.get('average') or o.get('price')
                                    order.filled_quantity = o.get('filled', order.quantity)
                                print(f'  [Exchange] Duplicate clientOrderId resolved: order {o.get("id")} found on exchange ({o_status})')
                                return None
                        # P0 (2026-08-24): 不在挂单列表 ≠ 未成交 — 已成交市价单
                        # 立即离开 open orders。置 SUBMITTED 前先按 clientOrderId
                        # 查终态: FILLED 则完成迁移并赋 exchange_order_id, 让 engine
                        # 的 SUBMITTED→FILLED 确认链路 (update_order 前置校验) 可用;
                        # 查不到保留 SUBMITTED 但尽力带上 exchange_order_id。
                        final_state = self.fetch_order_by_client_id(order.symbol, client_oid)
                        if isinstance(final_state, dict):
                            final_status = final_state.get('status', '')
                            if final_status == 'closed':
                                order.status = OrderStatus.FILLED
                                order.exchange_order_id = final_state.get('id') or order.exchange_order_id
                                recovered_price = final_state.get('average') or final_state.get('price')
                                if not recovered_price:
                                    try:
                                        recovered_price = self.get_price(order.symbol)
                                    except Exception:
                                        recovered_price = None
                                if recovered_price:
                                    order.filled_price = recovered_price
                                order.filled_quantity = final_state.get('filled', order.quantity)
                                recovered_fee = final_state.get('fee')
                                order.fee = recovered_fee.get('cost', 0) if isinstance(recovered_fee, dict) else 0
                                print(f'  [Exchange] Duplicate clientOrderId {client_oid} resolved via terminal-state query: FILLED @ {order.filled_price}')
                                return None
                            if final_state.get('id'):
                                order.exchange_order_id = final_state.get('id')
                        order.status = OrderStatus.SUBMITTED
                        print(f'  [Exchange] Duplicate clientOrderId {client_oid} not in open orders — assumed submitted, reconciliation will verify')
                        return None
                    except Exception as recover_err:
                        print(f'  [Exchange] Duplicate-id recovery failed, falling back to retry: {recover_err}')
                if attempt < max_retries:
                    print(f'  [Exchange] Order attempt {attempt}/{max_retries} failed for {order.symbol}: {e} — retrying in 1s...')
                    time.sleep(1)
                else:
                    print(f'  ORDER FAILED after {max_retries} attempts for {order.symbol}: {e}')
                    order.status = OrderStatus.REJECTED
                    return None

        # Should not reach here, but safety fallback
        print(f'  ORDER FAILED: exhausted retries for {order.symbol}')
        order.status = OrderStatus.REJECTED
        return None

    def submit_stop_loss(self, symbol: str, side: str, amount: float, stop_price: float) -> Optional[str]:
        """Submit a reduce-only STOP_MARKET order on the exchange with correct price rounding."""
        try:
            ccxt_symbol = self._ccxt_symbol(symbol)

            from trading.strategy_config import get_price_precision
            rounded_stop = round(stop_price, get_price_precision(symbol))

            # P1 (2026-08-16): 下单前先快照旧条件单 ID, 新单挂成功后只撤快照内的旧单。
            # 旧逻辑挂新单后才 fetch, 用 algoId != str(new_order_id) 排除自己 —
            # 但 create 返回的 id 与列表里的 algoId 不保证同格式, 一旦不一致
            # 会把刚挂的新 SL 自己撤掉 (仓位裸奔)。快照法在结构上排除该可能性。
            old_algo_ids = []
            try:
                existing_orders = self.exchange.fetch_open_orders(ccxt_symbol, params={"stop": True})
                old_algo_ids = [o["info"].get("algoId") for o in existing_orders
                                if o["info"].get("orderType") == "STOP_MARKET"]
            except Exception as snap_err:
                print(f'    Warning: Failed to snapshot existing stop orders: {snap_err}')

            params = {
                'stopPrice': rounded_stop,
                'reduceOnly': True
            }
            result = self.exchange.create_order(
                symbol=ccxt_symbol,
                type='STOP_MARKET',
                side=side,
                amount=amount,
                price=None,
                params=params
            )
            new_order_id = result.get('id')

            # 新止损单挂成功后，取消快照里的旧止损单
            if new_order_id:
                for algo_id in old_algo_ids:
                    if not algo_id:
                        continue
                    try:
                        self.exchange.cancel_order(algo_id, ccxt_symbol, params={"stop": True})
                        print(f'    Cancelled old stop loss: {algo_id}')
                    except Exception as e:
                        print(f'    Warning: Failed to cancel old stop {algo_id}: {e}')

            return new_order_id
        except Exception as e:
            print(f'  STOP LOSS SUBMISSION FAILED for {symbol}: {e}')
            return None

    def submit_take_profit(self, symbol: str, side: str, amount: float, target_price: float) -> Optional[str]:
        """Submit a reduce-only LIMIT take profit order on the exchange (Maker fee)."""
        try:
            ccxt_symbol = self._ccxt_symbol(symbol)

            # 先取消现有的止盈单
            try:
                existing_orders = self.exchange.fetch_open_orders(ccxt_symbol)
                for order in existing_orders:
                    if str(order.get("type", "")).lower() == "limit" and order["side"] == side:
                        try:
                            self.exchange.cancel_order(order["id"], ccxt_symbol)
                            print(f'    Cancelled existing take profit: {order["id"]}')
                        except Exception as e:
                            print(f'    Failed to cancel take profit {order["id"]}: {e}')
            except Exception as e:
                print(f'    Warning: Failed to cancel existing take profit: {e}')

            from trading.strategy_config import get_price_precision
            rounded_tp = round(target_price, get_price_precision(symbol))

            params = {
                'reduceOnly': True
            }
            try:
                result = self.exchange.create_order(
                    symbol=ccxt_symbol,
                    type='LIMIT',
                    side=side,
                    amount=amount,
                    price=rounded_tp,
                    params=params
                )
                return result.get('id')
            except Exception as e_inner:
                if 'ReduceOnly' in str(e_inner) or '-2022' in str(e_inner):
                    # P1-6: 不再降级为非 reduceOnly 限价单——仓位可能已被止损平掉，
                    # 非 reduceOnly 挂单触及后会开立新头寸。返回 None，让引擎知道 TP 未挂上。
                    print(f'  TAKE PROFIT ReduceOnly rejected for {symbol} (position may already be closed by SL). Not retrying without reduceOnly.')
                    return None
                else:
                    raise e_inner
        except Exception as e:
            print(f'  TAKE PROFIT SUBMISSION FAILED for {symbol}: {e}')
            return None


    def cancel_all_orders(self, symbol: str) -> bool:
        """Cancel all open orders for a symbol (including conditional orders)."""
        try:
            ccxt_symbol = self._ccxt_symbol(symbol)

            # 1. 取消普通订单
            try:
                self.exchange.cancel_all_orders(ccxt_symbol)
                print(f'    Cancelled regular orders for {symbol}')
            except Exception as e:
                print(f'    Cancel regular orders failed: {e}')

            # 2. 取消条件单（STOP_MARKET, TAKE_PROFIT_MARKET等）
            #    Binance Futures的条件单需要用 params={"stop": True} 获取
            try:
                stop_orders = self.exchange.fetch_open_orders(ccxt_symbol, params={"stop": True})
                for order in stop_orders:
                    algo_id = order["info"].get("algoId")
                    if algo_id:
                        try:
                            self.exchange.cancel_order(algo_id, ccxt_symbol, params={"stop": True})
                            print(f'    Cancelled conditional order: {algo_id}')
                        except Exception as e:
                            print(f'    Failed to cancel conditional order {algo_id}: {e}')
            except Exception as e:
                print(f'    Failed to fetch conditional orders: {e}')

            return True
        except Exception as e:
            print(f'  CANCEL ALL ORDERS FAILED for {symbol}: {e}')
            return False

    def fetch_order_by_client_id(self, symbol: str, client_oid: str) -> Optional[dict]:
        """P0 (2026-08-24): 按 clientOrderId 查询订单(含终态)。
        市价单通常瞬时成交, 终态订单不在挂单列表里 — fetch_open_orders 找不到
        不代表未成交; 而 update_order 依赖 exchange_order_id, -4116 恢复分支
        可能没有该单号。返回归一化订单 dict, 查询失败/查不到返回 None。

        2026-08-24 演练修正: 走原生 fapiPrivateGetOrder(origClientOrderId) —
        ccxt 的 fetch_order 会把非数字 id 塞进 orderId 必被 -1102 拒。
        返回统一键: id/status/average/filled/fee (调用方迁移逻辑零改动)。"""
        if not client_oid:
            return None
        try:
            ccxt_symbol = self._ccxt_symbol(symbol)
            # 原生端点要求交易所原始 id (BTCUSDT), 非 ccxt 统一符号 (BTC/USDT:USDT)
            raw_symbol = self.exchange.market(ccxt_symbol)['id']
            try:
                raw = self.exchange.fapiPrivateGetOrder(
                    {'symbol': raw_symbol, 'origClientOrderId': client_oid})
                if isinstance(raw, dict) and raw.get('orderId'):
                    status = str(raw.get('status', '')).lower()
                    avg = raw.get('avgPrice')
                    return {
                        'id': str(raw.get('orderId')),
                        'status': 'closed' if status == 'filled'
                                  else ('canceled' if status in ('canceled', 'cancelled', 'expired', 'rejected')
                                        else status),
                        'average': float(avg) if avg and float(avg) > 0 else None,
                        'filled': float(raw.get('executedQty') or 0),
                        'fee': None,
                    }
                return None
            except Exception as inner_err:
                print(f'  [Exchange] client-id query miss ({client_oid[:24]}...): {str(inner_err)[:80]}')
                return None
        except Exception as e:
            print(f'  [Exchange] fetch_order_by_client_id failed for {symbol} ({client_oid}): {e}')
            return None

    def cancel_by_client_id(self, symbol: str, client_oid: str) -> bool:
        """P0 复查超时兜底 (2026-08-24 复审): 按 origClientOrderId 向交易所真撤单。
        本地盲删 pending 会造成"交易所已成交但引擎永久失明"。"""
        if not client_oid:
            return False
        try:
            ccxt_symbol = self._ccxt_symbol(symbol)
            raw_symbol = self.exchange.market(ccxt_symbol)['id']
            self.exchange.fapiPrivateDeleteOrder(
                {'symbol': raw_symbol, 'origClientOrderId': client_oid})
            return True
        except Exception as e:
            print(f'  [Exchange] cancel_by_client_id failed for {symbol} ({client_oid}): {str(e)[:100]}')
            return False

    def update_order(self, order: Order) -> bool:
        """Update order status from exchange."""
        if not order.exchange_order_id:
            return False

        try:
            ccxt_symbol = self._ccxt_symbol(order.symbol)
            result = self.exchange.fetch_order(order.exchange_order_id, ccxt_symbol)
            status = result.get('status', '')

            if status == 'closed':
                order.status = OrderStatus.FILLED
                filled_price = result.get('average', result.get('price'))
                if filled_price is None or filled_price == 0:
                    filled_price = self.get_price(order.symbol)
                order.filled_price = filled_price
                order.filled_quantity = result.get('filled', order.quantity)
                fee_info = result.get('fee')
                order.fee = fee_info.get('cost', 0) if isinstance(fee_info, dict) else 0
            elif status == 'open':
                order.status = OrderStatus.SUBMITTED
            elif status == 'canceled':
                order.status = OrderStatus.CANCELLED

            return True

        except Exception as e:
            print(f'  UPDATE FAILED: {e}')
            return False

    def cancel_order(self, order: Order) -> bool:
        """Cancel an order. Handles both regular (LIMIT) and stop (STOP_MARKET) orders."""
        if not order.exchange_order_id:
            return False

        try:
            ccxt_symbol = self._ccxt_symbol(order.symbol)
            # Try regular cancel first (works for LIMIT orders)
            try:
                self.exchange.cancel_order(order.exchange_order_id, ccxt_symbol)
            except Exception:
                # If regular cancel fails, try with stop params (for STOP_MARKET orders)
                self.exchange.cancel_order(order.exchange_order_id, ccxt_symbol, params={"stop": True})
            order.status = OrderStatus.CANCELLED
            return True
        except Exception as e:
            print(f'  CANCEL FAILED: {e}')
            return False

    def cancel_order_by_id(self, symbol: str, order_id: str) -> bool:
        """Cancel an order by ID. Handles both regular (LIMIT) and stop (STOP_MARKET) orders."""
        try:
            ccxt_symbol = self._ccxt_symbol(symbol)
            # Try regular cancel first (works for LIMIT orders)
            try:
                self.exchange.cancel_order(order_id, ccxt_symbol)
                print(f'    Cancelled order: {order_id}')
                return True
            except Exception as regular_err:
                # If regular cancel fails, try with stop params (for STOP_MARKET orders)
                try:
                    self.exchange.cancel_order(order_id, ccxt_symbol, params={"stop": True})
                    print(f'    Cancelled stop order: {order_id}')
                    return True
                except Exception:
                    # Both attempts failed — re-raise the original error
                    raise regular_err
        except Exception as e:
            print(f'    Failed to cancel order {order_id}: {e}')
            return False

    def fetch_open_orders(self, symbol: str, params: dict = None) -> list:
        """Fetch all open orders for a symbol."""
        try:
            ccxt_symbol = self._ccxt_symbol(symbol)
            if params:
                return self.exchange.fetch_open_orders(ccxt_symbol, params=params)
            return self.exchange.fetch_open_orders(ccxt_symbol)
        except Exception as e:
            print(f'    Failed to fetch open orders for {symbol}: {e}')
            return []

    def get_balance(self) -> dict:
        """Get account balance."""
        try:
            balance = self.exchange.fetch_balance()
            
            # Extract raw walletBalance (without unrealized PnL)
            wallet_balance = 0.0
            if 'info' in balance and 'assets' in balance['info']:
                for asset in balance['info']['assets']:
                    if asset.get('asset') == 'USDT':
                        wallet_balance = float(asset.get('walletBalance', 0))
                        break
            if wallet_balance == 0.0:
                wallet_balance = balance.get('total', {}).get('USDT', 0)
                
            margin_balance = balance.get('total', {}).get('USDT', 0)
            
            return {
                'total': wallet_balance,       # 不含未实现盈亏的 Wallet Balance
                'margin': margin_balance,     # 包含未实现盈亏的 Margin Balance (实时总权益)
                'free': balance.get('free', {}).get('USDT', 0),
                'used': balance.get('used', {}).get('USDT', 0),
            }
        except Exception as e:
            print(f'  BALANCE FAILED: {e}')
            return None

    def get_positions(self) -> dict:
        """Get current positions, normalized by base symbol (e.g. 'SNDK' instead of 'SNDK/USDT:USDT')."""
        try:
            positions = self.exchange.fetch_positions()
            result = {}
            for pos in positions:
                # P1-5: 单条持仓异常不应导致全部持仓消失
                try:
                    contracts = pos.get('contracts')
                    if contracts is None:
                        continue
                    qty = float(contracts)
                    if qty > 0:
                        ccxt_symbol = pos['symbol']
                        base_symbol = ccxt_symbol.split('/')[0]
                        result[base_symbol] = {
                            'side': pos.get('side', ''),
                            'quantity': qty,
                            'entry_price': float(pos.get('entryPrice', 0)),
                            'unrealized_pnl': float(pos.get('unrealizedPnl', 0)),
                            # C-ts 修复 (2026-08-22 验收): ccxt 'timestamp' 是 updateTime —
                            # 资金费结算/部分成交都会刷新, 拿它当 entry_time 会低估持有时长,
                            # 3h 超时被静默拉长。置 None 强制消费方走事实源
                            # (event_log / 本地持仓表); EOD 20:00 UTC 硬平仓兜底无限持仓。
                            'entry_time': None,
                        }
                except (ValueError, TypeError, KeyError) as pos_err:
                    print(f'  [Exchange] Warning: Skipped malformed position entry: {pos_err}')
                    continue
            return result
        except Exception as e:
            print(f'  POSITIONS FAILED: {e}')
            # P0-12: 返回 None 而非 {}，使引擎的 `if positions is None` 保护生效
            # {} 会被引擎误判为"空仓"→ 撤销所有 SL/TP → 重复开仓
            return None

    def fetch_funding_rate_history(self, symbol: str, start_ms: int, end_ms: int) -> list:
        """Fetch funding rate history between start_ms and end_ms.
        Binance USDT-M funding settles every 8h at 00:00/08:00/16:00 UTC.
        Returns list of dicts with timestamp and fundingRate.
        """
        try:
            ccxt_symbol = self._ccxt_symbol(symbol)
            all_rates = []
            cur = start_ms
            while cur < end_ms:
                rates = self.exchange.fetch_funding_rate_history(ccxt_symbol, since=cur, limit=1000)
                if not rates: break
                all_rates.extend(rates)
                last_ts = rates[-1].get('timestamp', cur)
                if last_ts <= cur: break
                cur = last_ts + 1
            return all_rates
        except Exception as e:
            print(f'  FUNDING_RATE_FAILED: {e}')
            return []

    def get_price(self, symbol: str) -> Optional[float]:
        """Get current price."""
        try:
            ccxt_symbol = self._ccxt_symbol(symbol)
            ticker = self.exchange.fetch_ticker(ccxt_symbol)
            return ticker.get('last')
        except Exception:
            return None
