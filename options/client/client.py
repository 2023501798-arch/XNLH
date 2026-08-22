"""
币安欧式期权 API 客户端
======================
封装 eapi.binance.com 公开 + 认证端点。
公开端点 (无需 API Key): exchangeInfo, mark, ticker, depth, klines
认证端点 (需 API Key): order, position, account

示例:
    from options.client import BinanceOptionsClient
    client = BinanceOptionsClient()
    chain = client.get_option_chain('BTCUSDT')
    marks = client.get_mark_prices('BTCUSDT')
"""
import time
import hmac
import hashlib
import logging  # P10 修复 (2026-08-22 回炉): 静默 except 改为记录告警日志
import requests
import pandas as pd
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from options.config import (
    EAPI_BASE, BINANCE_API_KEY, BINANCE_API_SECRET,
    REQUEST_TIMEOUT, REQUEST_RETRIES,
)


class BinanceOptionsClient:
    """币安欧式期权 API 客户端"""

    def __init__(self, api_key: str = '', api_secret: str = ''):
        self.api_key = api_key or BINANCE_API_KEY
        self.api_secret = api_secret or BINANCE_API_SECRET
        self.base_url = EAPI_BASE
        self.session = requests.Session()
        self.session.headers.update({'Accept': 'application/json'})

    # ─── 内部工具 ───

    def _get(self, path: str, params: dict = None, signed: bool = False) -> Any:
        """GET 请求 (带重试 + 签名)"""
        url = f'{self.base_url}{path}'
        params = params or {}

        if signed:
            if not self.api_key or not self.api_secret:
                raise ValueError('Signed endpoint requires API key and secret')
            params['timestamp'] = int(time.time() * 1000)
            query = '&'.join(f'{k}={v}' for k, v in sorted(params.items()))
            signature = hmac.new(
                self.api_secret.encode(), query.encode(), hashlib.sha256
            ).hexdigest()
            params['signature'] = signature
            self.session.headers['X-MBX-APIKEY'] = self.api_key

        for attempt in range(1, REQUEST_RETRIES + 1):
            try:
                resp = self.session.get(url, params=params, timeout=REQUEST_TIMEOUT)
                if resp.status_code == 200:
                    return resp.json()
                else:
                    error_msg = f'HTTP {resp.status_code}: {resp.text[:200]}'
                    if resp.status_code == 400:
                        # 400 通常是参数错误，不重试
                        raise ValueError(error_msg)
                    if attempt < REQUEST_RETRIES:
                        time.sleep(1 * attempt)
                        continue
                    raise Exception(error_msg)
            except requests.exceptions.Timeout:
                if attempt < REQUEST_RETRIES:
                    time.sleep(1 * attempt)
                    continue
                raise
            except requests.exceptions.ConnectionError:
                if attempt < REQUEST_RETRIES:
                    time.sleep(2 * attempt)
                    continue
                raise

    # ─── 公开端点 (无需认证) ───

    def get_exchange_info(self) -> List[Dict]:
        """获取全部期权合约信息

        Returns:
            合约列表，每个合约含:
            - symbol: 'BTC-260925-145000-C'
            - underlying: 'BTCUSDT'
            - side: 'CALL' / 'PUT'
            - strikePrice: '145000.000'
            - expiryDate: 毫秒时间戳
            - status: 'TRADING' / etc
            - filters: 价格/数量限制
            - initialMargin, maintenanceMargin: 保证金比例
        """
        data = self._get('/exchangeInfo')
        return data.get('optionSymbols', [])

    def get_option_chain(self, underlying: str = 'BTCUSDT',
                         expiry: Optional[str] = None) -> pd.DataFrame:
        """获取期权链 (整理为 DataFrame)

        Args:
            underlying: 标的 (BTCUSDT, ETHUSDT, etc.)
            expiry: 到期日过滤 (YYMMDD 格式, 如 '260925')

        Returns:
            DataFrame with columns:
            symbol, underlying, side(CALL/PUT), strike, expiry_date,
            status, min_qty, max_qty, step_size, min_price, max_price
        """
        symbols = self.get_exchange_info()
        rows = []
        for s in symbols:
            if s.get('underlying') != underlying:
                continue
            if s.get('status') != 'TRADING':
                continue

            exp_ts = s.get('expiryDate', 0)
            exp_date = datetime.fromtimestamp(exp_ts / 1000, tz=timezone.utc).strftime('%y%m%d') if exp_ts else ''

            if expiry and exp_date != expiry:
                continue

            filters = {f['filterType']: f for f in s.get('filters', [])}
            price_filter = filters.get('PRICE_FILTER', {})
            lot_size = filters.get('LOT_SIZE', {})

            rows.append({
                'symbol': s['symbol'],
                'underlying': underlying,
                'side': s.get('side', ''),
                'strike': float(s.get('strikePrice', 0)),
                'expiry_date': exp_date,
                'expiry_ts': exp_ts,
                'status': s.get('status', ''),
                'min_qty': float(lot_size.get('minQty', 0)),
                'max_qty': float(lot_size.get('maxQty', 0)),
                'step_size': float(lot_size.get('stepSize', 0)),
                'min_price': float(price_filter.get('minPrice', 0)),
                'max_price': float(price_filter.get('maxPrice', 0)),
                'tick_size': float(price_filter.get('tickSize', 0)),
                'initial_margin': float(s.get('initialMargin', 0)),
                'maintenance_margin': float(s.get('maintenanceMargin', 0)),
                'quote_asset': s.get('quoteAsset', 'USDT'),
            })

        df = pd.DataFrame(rows)
        if not df.empty:
            df = df.sort_values(['expiry_date', 'side', 'strike']).reset_index(drop=True)
        return df

    def get_mark_prices(self, underlying: str = 'BTCUSDT') -> pd.DataFrame:
        """获取标记价格 + IV + Greeks

        Returns:
            DataFrame with columns:
            symbol, mark_price, mark_iv, bid_iv, ask_iv,
            delta, gamma, theta, vega, high_price_limit, low_price_limit,
            risk_free_interest
        """
        data = self._get('/mark')
        rows = []
        for m in data:
            sym = m.get('symbol', '')
            # 过滤标的
            parts = sym.split('-')
            if len(parts) < 1:
                continue
            ul = parts[0] + 'USDT'  # 'BTC' -> 'BTCUSDT'
            if ul != underlying:
                continue

            rows.append({
                'symbol': sym,
                'mark_price': float(m.get('markPrice', 0)),
                'mark_iv': float(m.get('markIV', 0)),
                'bid_iv': float(m.get('bidIV', -1)),
                'ask_iv': float(m.get('askIV', -1)),
                'delta': float(m.get('delta', 0)),
                'gamma': float(m.get('gamma', 0)),
                'theta': float(m.get('theta', 0)),
                'vega': float(m.get('vega', 0)),
                'high_price_limit': float(m.get('highPriceLimit', 0)),
                'low_price_limit': float(m.get('lowPriceLimit', 0)),
                'risk_free_rate': float(m.get('riskFreeInterest', 0)),
            })

        df = pd.DataFrame(rows)
        return df

    def get_ticker(self, symbol: str) -> Dict:
        """获取单个合约的最新成交价"""
        data = self._get('/ticker', {'symbol': symbol})
        if isinstance(data, list) and data:
            return data[0]
        return data

    def get_tickers(self, underlying: Optional[str] = None) -> pd.DataFrame:
        """获取全部/按标的过滤的最新成交价"""
        params = {}
        if underlying:
            params['underlying'] = underlying
        data = self._get('/ticker', params)
        if not isinstance(data, list):
            data = [data] if data else []
        return pd.DataFrame(data)

    def get_depth(self, symbol: str, limit: int = 10) -> Dict:
        """获取订单簿深度

        Returns:
            {'bids': [[price, qty], ...], 'asks': [[price, qty], ...]}
        """
        return self._get('/depth', {'symbol': symbol, 'limit': limit})

    # P11 修复 (2026-08-22 回炉): 币安期权 K 线周期枚举为小写 1d/1h/4h/1w/1M, 默认值与 docstring 同步更正
    def get_klines(self, symbol: str, interval: str = '1d',
                   limit: int = 100) -> pd.DataFrame:
        """获取历史 K 线

        Args:
            symbol: 期权合约符号
            interval: K线周期 (1m, 5m, 15m, 30m, 1h, 4h, 1d, 1w, 1M)
            limit: 条数 (最多 1000)

        Returns:
            DataFrame with columns: time, open, high, low, close, volume, amount
        """
        data = self._get('/klines', {
            'symbol': symbol, 'interval': interval, 'limit': limit
        })
        if not isinstance(data, list):
            return pd.DataFrame()

        rows = []
        for k in data:
            rows.append({
                'time': pd.to_datetime(k[0], unit='ms', utc=True),
                'open': float(k[1]),
                'high': float(k[2]),
                'low': float(k[3]),
                'close': float(k[4]),
                'volume': float(k[5]),
                'amount': float(k[6]) if len(k) > 6 else 0,
            })
        return pd.DataFrame(rows).sort_values('time').reset_index(drop=True)

    def get_underlying_price(self, underlying: str = 'BTCUSDT') -> Optional[float]:
        """获取标的现货最新价格 (从期权交易所的 underlying 端点)"""
        try:
            data = self._get('/index', {'underlying': underlying})
            if isinstance(data, list) and data:
                return float(data[0].get('indexPrice', 0))
            elif isinstance(data, dict):
                return float(data.get('indexPrice', 0))
        except Exception as e:
            logging.warning("underlying price fetch failed: %s", type(e).__name__)  # P10 修复 (2026-08-22 回炉): 只记异常类型名, 不打完整异常文本(可能含带 token 的 URL)
        # Fallback: 从 ticker 推断
        try:
            tickers = self.get_tickers(underlying)
            if not tickers.empty and 'exercisePrice' in tickers.columns:
                val = tickers['exercisePrice'].dropna()
                if not val.empty:
                    return float(val.iloc[0])
        except Exception as e:
            logging.warning("underlying price fetch failed: %s", type(e).__name__)  # P10 修复 (2026-08-22 回炉): 只记异常类型名, 不打完整异常文本(可能含带 token 的 URL)
        return None

    # ─── 组合查询 (高层 API) ───

    def get_full_chain(self, underlying: str = 'BTCUSDT',
                       expiry: Optional[str] = None) -> pd.DataFrame:
        """获取完整期权链: 合约信息 + Greeks + IV

        合并 exchangeInfo 和 mark 数据，返回一个完整的期权链 DataFrame。
        """
        chain = self.get_option_chain(underlying, expiry)
        marks = self.get_mark_prices(underlying)

        if chain.empty or marks.empty:
            return chain

        merged = chain.merge(marks, on='symbol', how='left')

        # 添加到期剩余天数
        now_ms = int(time.time() * 1000)
        merged['dte'] = (merged['expiry_ts'] - now_ms) / (1000 * 60 * 60 * 24)
        merged['dte'] = merged['dte'].clip(lower=0)

        # 标记实值/虚值
        spot = self.get_underlying_price(underlying)
        if spot:
            merged['spot'] = spot
            merged['moneyness'] = merged['strike'] / spot
            merged['itm'] = ((merged['side'] == 'CALL') & (merged['strike'] < spot)) | \
                            ((merged['side'] == 'PUT') & (merged['strike'] > spot))

        return merged

    # ─── 认证端点 (需 API Key + 期权权限) ───

    def place_order(self, symbol: str, side: str, order_type: str,
                    quantity: float, price: Optional[float] = None,
                    reduce_only: bool = False) -> Dict:
        """下期权订单

        Args:
            symbol: 合约符号 'BTC-260925-145000-C'
            side: 'BUY' / 'SELL'
            order_type: 'LIMIT' / 'MARKET'
            quantity: 合约数量 (min 0.01)
            price: 限价单价格 (USDT)
            reduce_only: 仅减仓
        """
        params = {
            'symbol': symbol,
            'side': side,
            'type': order_type,
            'quantity': quantity,
        }
        if price:
            params['price'] = price
        if reduce_only:
            params['reduceOnly'] = 'true'

        return self._get('/order', params, signed=True)

    def get_positions(self, underlying: Optional[str] = None) -> pd.DataFrame:
        """查询期权持仓"""
        params = {}
        if underlying:
            params['underlying'] = underlying
        data = self._get('/position', params, signed=True)
        if not isinstance(data, list):
            data = [data] if data else []
        return pd.DataFrame(data)

    def get_account(self) -> Dict:
        """查询账户余额"""
        return self._get('/account', signed=True)

    def get_order_history(self, symbol: Optional[str] = None,
                          limit: int = 50) -> pd.DataFrame:
        """查询历史订单"""
        params = {'limit': limit}
        if symbol:
            params['symbol'] = symbol
        data = self._get('/historyOrders', params, signed=True)
        if not isinstance(data, list):
            data = [data] if data else []
        return pd.DataFrame(data)
