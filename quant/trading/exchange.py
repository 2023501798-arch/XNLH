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

    def _ccxt_symbol(self, symbol: str) -> str:
        """Convert a base symbol like 'BTC' to CCXT symbol format like 'BTC/USDT:USDT'."""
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
        client_oid = f"xnlh_{order.symbol}_{order.direction.name}_{int(time.time())}_{order.id}"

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

            # P0-FIX: make-before-break — 先挂新止损单，成功后再取消旧的
            # 旧逻辑是先取消旧止损再挂新的，如果挂单失败则仓位裸奔无保护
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

            # 新止损单挂成功后，取消旧的止损单
            if new_order_id:
                try:
                    existing_orders = self.exchange.fetch_open_orders(ccxt_symbol, params={"stop": True})
                    for order in existing_orders:
                        if order["info"].get("orderType") == "STOP_MARKET":
                            algo_id = order["info"].get("algoId")
                            # 跳过刚挂的新单
                            if algo_id and algo_id != str(new_order_id):
                                self.exchange.cancel_order(algo_id, ccxt_symbol, params={"stop": True})
                                print(f'    Cancelled old stop loss: {algo_id}')
                except Exception as e:
                    print(f'    Warning: Failed to cancel old stop orders after new one placed: {e}')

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
        """Get current positions, normalized by base symbol (e.g. 'BTC' instead of 'BTC/USDT:USDT')."""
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
                            # P1-5: 包含 entry_time 以便 risk.py timeout 检查 (CCXT 提供 timestamp)
                            'entry_time': pos.get('timestamp'),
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

    def get_price(self, symbol: str) -> Optional[float]:
        """Get current price."""
        try:
            ccxt_symbol = self._ccxt_symbol(symbol)
            ticker = self.exchange.fetch_ticker(ccxt_symbol)
            return ticker.get('last')
        except Exception:
            return None
