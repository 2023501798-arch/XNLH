"""
DCA 定投引擎 — OKX 永续合约 (SPY)

流程:
  1. 检查 16h 内是否已买入
  2. 检查是否在美股时段
  3. 获取当前价格
  4. 限价 maker 下单 (post_only)
  5. 更新参考价
"""

import time
import math
import hmac
import hashlib
import base64
import json
import logging
import threading
import requests
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

try:
    from zoneinfo import ZoneInfo
except ImportError:
    from backports.zoneinfo import ZoneInfo

from config import (
    ASSETS, DAILY_NOTIONAL_USDT, DIP_NOTIONAL_USDT, DAILY_AMOUNT_RMB, DIP_AMOUNT_RMB,
    DAILY_QTY, DIP_QTY, LEVERAGE, STATE_FILE, RMB_USDT_RATE
)

logger = logging.getLogger('dca.engine')


class OKXClient:
    """精简版 OKX API 客户端"""

    BASE_URL = 'https://www.okx.com'

    def __init__(self, api_key: str, api_secret: str, passphrase: str,
                 proxy: str = None, demo: bool = False):
        self.api_key = api_key
        self.api_secret = api_secret
        self.passphrase = passphrase
        self.demo = demo
        self.session = requests.Session()
        self._lock = threading.Lock()
        if proxy:
            self.session.proxies = {'http': proxy, 'https': proxy}

    def _sign(self, timestamp: str, method: str, path: str, body: str = '') -> str:
        message = timestamp + method.upper() + path + body
        mac = hmac.new(self.api_secret.encode(), message.encode(), hashlib.sha256)
        return base64.b64encode(mac.digest()).decode()

    def _headers(self, method: str, path: str, body: str = '') -> dict:
        ts = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')[:-3] + 'Z'
        headers = {
            'OK-ACCESS-KEY': self.api_key,
            'OK-ACCESS-SIGN': self._sign(ts, method, path, body),
            'OK-ACCESS-TIMESTAMP': ts,
            'OK-ACCESS-PASSPHRASE': self.passphrase,
            'Content-Type': 'application/json',
        }
        if self.demo:
            headers['x-simulated-trading'] = '1'
        return headers

    def _request(self, method: str, path: str, params: dict = None, data: dict = None) -> dict:
        url = self.BASE_URL + path
        body = json.dumps(data) if data else ''
        if method == 'GET' and params:
            query = urlencode(params)
            path = f'{path}?{query}'
            url = f'{url}?{query}'
            body = ''

        headers = self._headers(method, path, body)
        with self._lock:
            resp = self.session.request(method, url, headers=headers,
                                         data=body if body else None, timeout=10)
        if resp.status_code != 200:
            raise Exception(f"OKX HTTP {resp.status_code}: {resp.text[:200]}")
        return resp.json()

    def get_ticker(self, inst_id: str) -> dict:
        """获取最新行情"""
        r = self._request('GET', '/api/v5/market/ticker', {'instId': inst_id})
        if r['code'] == '0' and r['data']:
            return r['data'][0]
        raise Exception(f"获取行情失败: {r}")

    def get_price(self, inst_id: str) -> float:
        """获取最新价格"""
        ticker = self.get_ticker(inst_id)
        return float(ticker['last'])

    def get_balance(self, currency: str = 'USDT') -> float:
        """获取余额"""
        r = self._request('GET', '/api/v5/account/balance', {'ccy': currency})
        if r['code'] == '0' and r['data']:
            for detail in r['data'][0].get('details', []):
                if detail['ccy'] == currency:
                    return float(detail['availBal'])
        return 0.0

    def get_position(self, inst_id: str) -> dict:
        """获取持仓"""
        r = self._request('GET', '/api/v5/account/positions', {'instId': inst_id})
        if r['code'] == '0' and r['data']:
            for pos in r['data']:
                if pos['instId'] == inst_id and float(pos.get('pos', '0')) != 0:
                    return {
                        'size': float(pos['pos']),
                        'avg_price': float(pos['avgPx']),
                        'upl': float(pos.get('upl', '0')),
                        'lever': pos.get('lever', '1'),
                    }
        return {'size': 0, 'avg_price': 0, 'upl': 0, 'lever': '1'}

    def get_funding_rate(self, inst_id: str) -> dict:
        """获取当前资金费率"""
        r = self._request('GET', '/api/v5/public/funding-rate', {'instId': inst_id})
        if r['code'] == '0' and r['data']:
            d = r['data'][0]
            return {
                'rate': float(d.get('fundingRate', '0')),
                'next_time': int(d.get('nextFundingTime', '0')),
            }
        return {'rate': 0, 'next_time': 0}

    def get_funding_history(self, inst_id: str, limit: int = 10) -> list:
        """获取历史资金费率结算记录"""
        r = self._request('GET', '/api/v5/public/funding-rate-history', {
            'instId': inst_id, 'limit': str(limit),
        })
        if r['code'] == '0':
            return r['data']
        return []

    def get_funding_bills(self, inst_id: str = '', limit: int = 100) -> list:
        """获取资金费用账单 (type=8 资金费)"""
        params = {'type': '8', 'limit': str(limit)}
        if inst_id:
            params['instId'] = inst_id
        r = self._request('GET', '/api/v5/account/bills', params)
        if r['code'] == '0':
            return r['data']
        return []

    def set_leverage(self, inst_id: str, lever: int, mgn_mode: str = 'cross'):
        """设置杠杆"""
        return self._request('POST', '/api/v5/account/set-leverage', data={
            'instId': inst_id,
            'lever': str(lever),
            'mgnMode': mgn_mode,
            'posSide': 'long',
        })

    def place_market_order(self, inst_id: str, side: str, size: float) -> dict:
        """市价下单 (按合约张数)"""
        return self._request('POST', '/api/v5/trade/order', data={
            'instId': inst_id,
            'tdMode': 'cross',
            'side': side,
            'ordType': 'market',
            'sz': str(round(size, 2)),
        })

    def place_market_order_usdt(self, inst_id: str, side: str, usdt_amount: float) -> dict:
        """市价下单 (按 USDT 金额，tgtCcy=quote_ccy)"""
        return self._request('POST', '/api/v5/trade/order', data={
            'instId': inst_id,
            'tdMode': 'cross',
            'side': side,
            'posSide': 'long' if side == 'buy' else 'short',
            'ordType': 'market',
            'sz': str(round(usdt_amount, 2)),
            'tgtCcy': 'quote_ccy',
        })

    def place_limit_maker(self, inst_id: str, side: str, usdt_amount: float,
                          price: float, tick_sz: float = 0.01, lot_sz: float = 0.001,
                          target_size: float = None) -> dict:
        """限价 maker 单 (post_only)"""
        # 限价: 买入时挂在当前价下方
        offset = tick_sz * 3  # 挂低 3 tick
        limit_price = round(price - offset, int(-math.log10(tick_sz))) if side == 'buy' else round(price + offset, int(-math.log10(tick_sz)))

        if target_size is not None:
            size = target_size
        else:
            # 合约张数 = USDT / 限价, 按 lot_sz 步长取整
            size = usdt_amount / limit_price
            decimals = max(int(-math.log10(lot_sz)), 0)
            size = max(round(size, decimals), lot_sz)

        return self._request('POST', '/api/v5/trade/order', data={
            'instId': inst_id,
            'tdMode': 'cross',
            'side': side,
            'posSide': 'long' if side == 'buy' else 'short',
            'ordType': 'post_only',
            'sz': str(size),
            'px': str(limit_price),
        }), limit_price, size

    def get_order(self, inst_id: str, order_id: str) -> dict:
        """查询订单状态"""
        r = self._request('GET', '/api/v5/trade/order', {'instId': inst_id, 'ordId': order_id})
        if r['code'] == '0' and r['data']:
            return r['data'][0]
        raise Exception(f"查询订单失败: {r}")

    def cancel_order(self, inst_id: str, order_id: str) -> dict:
        """撤单"""
        return self._request('POST', '/api/v5/trade/cancel-order', data={
            'instId': inst_id,
            'ordId': order_id,
        })


class DCAEngine:
    """DCA 定投引擎"""

    def __init__(self, client: OKXClient, state_file=None):
        self.client = client
        self.state_file = Path(state_file) if state_file else STATE_FILE
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self._state_lock = threading.Lock()
        self.state = self._load_state()

    def _load_state(self) -> dict:
        """加载状态 (带损坏恢复)"""
        if self.state_file.exists():
            try:
                with open(self.state_file, 'r') as f:
                    return json.load(f)
            except (json.JSONDecodeError, IOError) as e:
                # P2 修复 (2026-08-22 回炉): 备份名加时间戳 — 固定名 .corrupted 已存在时
                # rename 抛错被吞, 随后空状态覆盖原文件会永久丢账本且日志仍称"已备份"。
                backup = self.state_file.with_suffix(
                    '.' + datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S') + '.corrupted')
                try:
                    self.state_file.rename(backup)
                    logger.warning(f"损坏状态已备份到 {backup.name}")
                except Exception as be:
                    logger.error(f"状态文件备份失败 ({be}), 文件保留原位未覆盖: {e}")
                    raise  # 宁可不启动也不能静默清掉账本
                logger.warning(f"状态文件损坏，已备份并重置: {e}")
        return {
            'assets': {},
            'total_invested_rmb': 0,
            'total_buys': 0,
        }

    def _save_state(self):
        """保存状态 (原子写入，带错误处理)"""
        try:
            tmp = self.state_file.with_suffix('.tmp')
            with open(tmp, 'w') as f:
                json.dump(self.state, f, indent=2, ensure_ascii=False)
            tmp.replace(self.state_file)
        except Exception as e:
            logger.error(f"状态保存失败: {e}")

    def _get_asset_state(self, asset: str) -> dict:
        """获取单个资产的状态"""
        if asset not in self.state['assets']:
            self.state['assets'][asset] = {
                'ref_price': 0,          # 参考价格 (上次买入时的价格)
                'last_buy_ts': 0,        # 上次买入时间戳 (滚动16小时)
                'total_size': 0,         # 总持仓数量
                'total_cost_usdt': 0,    # 总成本 (USDT)
                'buy_count': 0,          # 买入次数
                'buys': [],              # 买入记录
            }
        # 兼容旧格式
        s = self.state['assets'][asset]
        if 'last_buy_date' in s and 'last_buy_ts' not in s:
            s['last_buy_ts'] = 0
        return s

    @staticmethod
    def _in_us_market_hours() -> bool:
        """是否在美股交易时段 (自动处理夏令时/冬令时并过滤周末)"""
        et = datetime.now(ZoneInfo('America/New_York'))
        
        # 过滤周六(5)和周日(6)
        if et.weekday() >= 5:
            return False
            
        h, m = et.hour, et.minute
        # 美东 9:30 ~ 16:00 (夏令时对应北京 21:30~04:00, 冬令时 22:30~05:00)
        if h < 9 or h >= 16:
            return False
        if h == 9 and m < 30:
            return False
        return True

    def check_and_buy(self, asset: str) -> dict | None:
        """
        美股时段策略:
        - 自动检测夏令时/冬令时
        - 跌了买 40，没跌买 30
        - 跌超 5% 熔断暂停
        """
        cfg = ASSETS[asset]
        inst_id = cfg['inst_id']
        asset_state = self._get_asset_state(asset)

        # 检查是否已买过 (滚动16小时，避免跨午夜重复买入)
        last_ts = asset_state.get('last_buy_ts', 0)
        if time.time() - last_ts < 16 * 3600:
            return None

        # 不在交易时段，跳过
        if not self._in_us_market_hours():
            return None

        # 获取当前价格
        price = self.client.get_price(inst_id)

        # 首次买入
        if asset_state['ref_price'] == 0:
            return self._execute_buy(asset, price, DAILY_NOTIONAL_USDT, DAILY_AMOUNT_RMB, 'initial', target_size=DAILY_QTY)

        # 熔断: 跌超 5% 暂停买入，等待企稳
        ref = asset_state['ref_price']
        drop = (ref - price) / ref
        if drop > 0.05:
            logger.warning(f"[熔断] {asset} 跌 {drop:.1%}，暂停买入 (ref=${ref:.2f} now=${price:.2f})")
            return None

        # 判断跌没跌
        is_dip = price < ref

        if is_dip:
            drop_pct = (ref - price) / ref
            return self._execute_buy(asset, price, DIP_NOTIONAL_USDT, DIP_AMOUNT_RMB, f'dip {drop_pct:.1%}', target_size=DIP_QTY)
        else:
            return self._execute_buy(asset, price, DAILY_NOTIONAL_USDT, DAILY_AMOUNT_RMB, 'daily', target_size=DAILY_QTY)

    def _execute_buy(self, asset: str, price: float, notional_usdt: float, cost_rmb: float, reason: str, target_size: float = None) -> dict:
        """执行买入 (限价 maker, post_only)"""
        from datetime import timezone, timedelta
        bj = timezone(timedelta(hours=8))
        cfg = ASSETS[asset]
        inst_id = cfg['inst_id']
        tick_sz = cfg.get('tick_sz', 0.01)
        lot_sz = cfg.get('lot_sz', 0.001)
        asset_state = self._get_asset_state(asset)

        # 如果指定了目标张数，则动态计算对应名义价值和保证金所折算的人民币成本
        if target_size is not None:
            notional_usdt = target_size * price
            cost_rmb = (notional_usdt / LEVERAGE) * RMB_USDT_RATE

        # 设置杠杆 (失败不中断，通常已设置过)
        try:
            self.client.set_leverage(inst_id, LEVERAGE)
        except Exception as e:
            logger.warning(f"set_leverage 失败 (可能已设置): {e}")

        # 限价 maker 下单，最多重试 5 次 (价格下移)
        result = None
        limit_price = price
        fill_size = target_size or 0  # 兜底：异常时保留目标张数
        for attempt in range(5):
            try:
                result, limit_price, fill_size = self.client.place_limit_maker(
                    inst_id, 'buy', notional_usdt, price, tick_sz, lot_sz, target_size=target_size
                )
            except Exception as e:
                logger.warning(f"下单重试 {attempt+1}/5 网络错误: {e}")
                time.sleep(2)
                continue
            if result.get('code') == '0':
                break
            # post_only 被拒 (会成为 taker)，价格下移再试
            err_msg = result.get('data', [{}])[0].get('sMsg', '') if result.get('data') else ''
            if 'post only' in err_msg.lower() or '51004' in str(result.get('data', [{}])[0].get('sCode', '')):
                price = price - tick_sz * 3  # 下移 3 tick
                continue
            break  # 其他错误，不重试

        if not result or result.get('code') != '0':
            return {
                'success': False,
                'asset': asset,
                'error': result.get('msg', str(result)) if result else 'unknown',
                'price': price,
            }

        order_data = result['data'][0]
        order_id = order_data.get('ordId', '')

        # 等待限价单成交 (先查一次，再每 30 秒轮询，最多等 5 分钟)
        fill_price = limit_price
        actual_fill_sz = 0.0
        for i in range(11):
            if i > 0:
                time.sleep(30)
            try:
                order_info = self.client.get_order(inst_id, order_id)
                state = order_info.get('state', '')
                actual_fill_sz = float(order_info.get('accFillSz', '0'))
                if state == 'filled':
                    fill_price = float(order_info.get('avgPx', str(limit_price)))
                    break
                if state == 'partially_filled' and actual_fill_sz > 0:
                    fill_price = float(order_info.get('avgPx', str(limit_price)))
                if state in ('canceled', 'mmp_canceled'):
                    logger.warning(f"订单 {order_id} 被取消 (state={state})")
                    break
            except Exception as e:
                logger.warning(f"查询订单状态失败: {e}")

        # 未成交或部分成交 → 撤单
        if actual_fill_sz == 0:
            try:
                self.client.cancel_order(inst_id, order_id)
                logger.info(f"订单 {order_id} 未成交，已撤单")
            except Exception as e:
                # P1 修复 (2026-08-22 回炉): 撤单失败可能是"查询后、撤单到达前已全部成交"。
                # 必须重查订单终态; 若已有成交量则更新 actual_fill_sz 走下方入账流程,
                # 否则真实买入不入账 → 持仓低估 + 下周期重复买入。
                logger.warning(f"订单 {order_id} 撤单失败, 重查终态: {e}")
                try:
                    info = self.client.get_order(inst_id, order_id)
                    acc = float(str(info.get('accFillSz', '0') or '0'))
                    state = str(info.get('state', ''))
                    if acc > 0 and state in ('filled', 'partially_filled'):
                        actual_fill_sz = min(acc, fill_size)
                        logger.warning(f"订单 {order_id} 撤单时已成交 {actual_fill_sz}/{fill_size}, 按实际量入账")
                    else:
                        logger.warning(f"订单 {order_id} 终态 state={state}, 维持未成交结论")
                except Exception as e2:
                    logger.error(f"订单 {order_id} 终态确认失败 ({e2}) — 请人工核对 {inst_id}")
            if actual_fill_sz == 0:
                return {
                    'success': False,
                    'asset': asset,
                    'error': f'限价单未成交，已撤单 (price={limit_price})',
                    'price': limit_price,
                    'order_id': order_id,
                }

        # 部分成交：撤掉剩余，用实际成交量更新
        if actual_fill_sz < fill_size:
            try:
                self.client.cancel_order(inst_id, order_id)
                logger.info(f"订单 {order_id} 部分成交 {actual_fill_sz}/{fill_size}，已撤剩余")
            except Exception:
                pass

        # 用实际成交数据更新状态
        cost_usdt = actual_fill_sz * fill_price
        # 按实际成交比例计算 RMB 成本
        actual_cost_rmb = cost_rmb * (actual_fill_sz / fill_size) if fill_size > 0 else cost_rmb

        with self._state_lock:
            asset_state['ref_price'] = fill_price
            asset_state['last_buy_ts'] = time.time()
            asset_state['total_size'] += actual_fill_sz
            asset_state['total_cost_usdt'] += cost_usdt
            asset_state['buy_count'] += 1
            asset_state['buys'].append({
                'time': datetime.now(bj).isoformat(),
                'price': fill_price,
                'size': actual_fill_sz,
                'cost_usdt': cost_usdt,
                'cost_rmb': actual_cost_rmb,
                'notional_usdt': notional_usdt,
                'reason': reason,
                'order_id': order_id,
            })
            asset_state['buys'] = asset_state['buys'][-500:]

            self.state['total_invested_rmb'] += actual_cost_rmb
            self.state['total_buys'] += 1
            self._save_state()

        return {
            'success': True,
            'asset': asset,
            'price': fill_price,
            'size': actual_fill_sz,
            'cost_usdt': cost_usdt,
            'cost_rmb': actual_cost_rmb,
            'notional_usdt': notional_usdt,
            'reason': reason,
            'order_id': order_id,
            'buy_count': asset_state['buy_count'],
        }

    def get_summary(self) -> dict:
        """获取持仓摘要。
        P2 修复 (2026-08-22 回炉): 锁内只拷贝状态快照, 价格/资金费网络请求移到锁外 —
        旧实现持锁期间每资产最多 2 次 HTTP(timeout=10s), 网络劣化时会阻塞主循环
        下单后的状态写入数十秒。"""
        with self._state_lock:
            snapshots = {}
            for asset in ASSETS:
                st = self._get_asset_state(asset)
                snapshots[asset] = {
                    'total_size': st['total_size'],
                    'total_cost_usdt': st['total_cost_usdt'],
                    'buy_count': st['buy_count'],
                    'ref_price': st.get('ref_price', 0),
                    'buys': list(st.get('buys', [])),
                    'total_funding_fee': st.get('total_funding_fee', 0),
                }

        summary = {}
        for asset in ASSETS:
            cfg = ASSETS[asset]
            asset_state = snapshots[asset]

            try:
                current_price = self.client.get_price(cfg['inst_id'])
            except Exception:
                current_price = asset_state.get('ref_price', 0)

            total_size = asset_state['total_size']
            total_cost = asset_state['total_cost_usdt']
            market_value = total_size * current_price
            pnl = market_value - total_cost if total_cost > 0 else 0
            pnl_pct = pnl / total_cost if total_cost > 0 else 0

            # 年化收益: 根据首次买入日期计算
            annualized_pct = 0.0
            days_held = 0
            buys = asset_state.get('buys', [])
            if buys and pnl_pct != 0:
                try:
                    first_buy_time = datetime.fromisoformat(buys[0]['time'])
                    days_held = max((datetime.now(first_buy_time.tzinfo) - first_buy_time).days, 1)
                    annualized_pct = (1 + pnl_pct) ** (365 / days_held) - 1
                except Exception:
                    pass

            # 资金费率
            funding_rate = 0.0
            try:
                fr = self.client.get_funding_rate(cfg['inst_id'])
                funding_rate = fr['rate']
            except Exception:
                pass

            summary[asset] = {
                'current_price': current_price,
                'total_size': total_size,
                'avg_price': total_cost / total_size if total_size > 0 else 0,
                'total_cost_usdt': total_cost,
                'market_value': market_value,
                'pnl_usdt': pnl,
                'pnl_pct': pnl_pct,
                'annualized_pct': annualized_pct,
                'days_held': days_held,
                'buy_count': asset_state['buy_count'],
                'ref_price': asset_state['ref_price'],
                'funding_rate': funding_rate,
                'total_funding_fee': asset_state.get('total_funding_fee', 0),
            }

        return summary

    def run_cycle(self) -> list:
        """运行一轮检查"""
        low_balance = False
        # 余额检查 (低于 50 USDT 告警，每日限通知一次)
        try:
            balance = self.client.get_balance('USDT')
            if balance < 50:
                low_balance = True
                today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
                # P1 修复 (2026-08-22): 旧逻辑在检测当天就预写"已通知"标记,
                # 导致 559 行条件恒真 → low_balance 永远不进 results →
                # run.py 的 Telegram CRITICAL 永远不发。现改为: 当天首次检测
                # 只发 logger.warning, 标记由下方通知分支在结果被消费后写入。
                logger.warning(f"[余额不足] USDT 余额: {balance:.2f}")
        except Exception as e:
            logger.error(f"余额查询失败: {e}")

        results = []
        if low_balance:
            today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
            if self.state.get('_last_low_balance_alert') == today:
                pass  # 今日已通知过 (通知已成功进入 results 后才标记)
            else:
                results.append({'success': False, 'asset': 'ALL', 'error': f'余额不足', 'low_balance': True})
                self.state['_last_low_balance_alert'] = today
                self._save_state()
        for asset in ASSETS:
            try:
                result = self.check_and_buy(asset)
                if result:
                    results.append(result)
                    if result['success']:
                        logger.info(f"[BUY] {asset} @ ${result['price']:.2f} "
                                    f"x {result['size']:.4f} = {result['cost_rmb']:.0f} RMB "
                                    f"(第{result['buy_count']}次, {result['reason']})")
                    else:
                        logger.error(f"[FAIL] {asset}: {result['error']}")
                else:
                    logger.debug(f"[SKIP] {asset} 16h内已买入")
            except Exception as e:
                logger.error(f"[ERROR] {asset}: {e}", exc_info=True)
        return results

    def verify_position(self) -> dict:
        """对比本地记录 vs OKX 实际持仓"""
        discrepancies = {}
        for asset in ASSETS:
            cfg = ASSETS[asset]
            inst_id = cfg['inst_id']
            asset_state = self._get_asset_state(asset)
            local_size = asset_state['total_size']

            try:
                exchange_pos = self.client.get_position(inst_id)
                exchange_size = exchange_pos['size']
            except Exception as e:
                discrepancies[asset] = {'error': str(e)}
                continue

            if abs(local_size - exchange_size) > 0.001:
                discrepancies[asset] = {
                    'local': local_size,
                    'exchange': exchange_size,
                    'diff': local_size - exchange_size,
                }
                logger.warning(f"[持仓不一致] {asset}: 本地={local_size}, 交易所={exchange_size}")

        return discrepancies

    def update_funding_fees(self):
        """查询 OKX 资金费账单，更新累计费用到 state"""
        for asset in ASSETS:
            cfg = ASSETS[asset]
            inst_id = cfg['inst_id']
            asset_state = self._get_asset_state(asset)

            try:
                bills = self.client.get_funding_bills(inst_id, limit=100)
                total_fee = 0
                for bill in bills:
                    # amt 是资金费金额，正数=收入，负数=支出
                    total_fee += float(bill.get('amt', '0'))
                asset_state['total_funding_fee'] = total_fee
                logger.info(f"[资金费] {asset}: 累计 {total_fee:.4f} USDT")
            except Exception as e:
                logger.warning(f"资金费查询失败 {asset}: {e}")

        self._save_state()

    def daily_verify(self) -> dict:
        """每日仓位校验，结果存入 state"""
        result = self.verify_position()
        self.state['last_verify'] = {
            'time': datetime.now(timezone.utc).isoformat(),
            'result': result,
            'ok': len(result) == 0,
        }
        self._save_state()
        if result:
            logger.warning(f"[仓位校验] 发现差异: {result}")
        else:
            logger.info("[仓位校验] 本地与交易所一致")
        return result
