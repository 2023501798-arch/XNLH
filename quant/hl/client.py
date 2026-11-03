"""Hyperliquid 官方 Info API 统一交互客户端 (只读层)
=====================================================
XNLH Hyperliquid 接入层的统一入口。主网所有信息交互均为 POST /info,
JSON payload 形如 {"type": "<request_type>", ...}。

本模块职责 (阶段一工单):
  1. get_meta / build_meta_records — 全市场永续元数据与精度 (szDecimals/价格精度/
     最大杠杆), 区分原生 Crypto 与 HIP-2 (XYZ-*) 创新区标的, 持久化至 hl_meta.json
  2. get_clearinghouse_state      — 账户净值/保证金占用/持仓列表解析
  3. get_funding_history / get_l2_book — 资金费历史与 L2 盘口深度
  4. check_agent_approval         — Master→Agent 授权校验 (extraAgents),
     为 signer.py EIP-712 链下签名预留接口

安全与铁律:
  - 本模块只读, 不持有任何私钥; 私钥仅经环境变量注入且属于 signer.py (阶段二)
  - 出站 URL 仅允许 http/https, 请求前校验 host 并拒绝 localhost/环回/私有/保留地址
  - 内置指数退避自动重试 (网络错误与 5xx/429), 其余 4xx 直接定性失败
  - 全程 UTC; 异常分级可捕获, 顶层 main 禁止裸 crash

用法:
  python -m quant.hl.client   # 无私钥直连主网自检 (拉元数据/盘口并存快照)
"""

import ipaddress
import json
import os
import random
import socket
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests

# 路径自举 (与 rolling_backtest/data_refresh 同款): quant/config/__init__.py 有
# `from config.settings import *` 裸导入, 依赖 quant/ 与项目根在 sys.path
_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)

if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)
if _PROJECT_DIR not in sys.path:
    sys.path.insert(0, _PROJECT_DIR)

from quant.config.paths import DATA_DIR

DEFAULT_BASE_URL = 'https://api.hyperliquid.xyz'
INFO_ENDPOINT = '/info'
DEFAULT_TIMEOUT_S = 10.0
DEFAULT_MAX_RETRIES = 3
BACKOFF_BASE_S = 1.0
BACKOFF_CAP_S = 15.0
HIP2_PREFIX = 'XYZ-'
PRICE_MAX_DECIMALS = 6        # HL Perp 价格小数 = 6 - szDecimals (官方规则)
META_SNAPSHOT_NAME = 'hl_meta.json'


class HyperliquidAPIError(Exception):
    """Hyperliquid 交互基类异常 (业务定性失败, 不重试)"""


class HyperliquidNetworkError(HyperliquidAPIError):
    """网络/限频类异常 (可重试, 重试耗尽后抛出)"""


class HyperliquidConfigError(HyperliquidAPIError):
    """本地配置/参数错误 (URL 非法、地址格式错误等)"""


_FAKE_IP_NET = ipaddress.ip_network('198.18.0.0/15')


def _is_forbidden_ip(ip: ipaddress._BaseAddress) -> bool:
    # 放行透明代理/TUN 模式分配的 Fake-IP 网段 (RFC 2544: 198.18.0.0/15)
    if isinstance(ip, ipaddress.IPv4Address) and ip in _FAKE_IP_NET:
        return False
    return (ip.is_loopback or ip.is_private or ip.is_link_local
            or ip.is_reserved or ip.is_multicast or ip.is_unspecified
            or not ip.is_global)


def validate_url(url: str) -> str:
    """出站 URL 校验: 仅 http/https; 拒绝 localhost/环回/私有/保留地址。

    对域名做 DNS 全量解析校验 (A/AAAA), 防止以域名绕过内网地址黑名单。
    """
    parsed = urlparse(url)
    if parsed.scheme not in ('http', 'https'):
        raise HyperliquidConfigError(f'仅允许 http/https, 实际 scheme: {parsed.scheme!r}')
    host = parsed.hostname
    if not host:
        raise HyperliquidConfigError(f'URL 缺少 host: {url!r}')
    if host.lower() == 'localhost' or host.lower().endswith('.localhost'):
        raise HyperliquidConfigError(f'禁止 localhost 目标: {host}')
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, None)
        except OSError as e:
            raise HyperliquidConfigError(f'host 无法解析: {host} ({e})')
        resolved = {info[4][0] for info in infos}
        for raw in resolved:
            if _is_forbidden_ip(ipaddress.ip_address(raw)):
                raise HyperliquidConfigError(
                    f'host {host} 解析到保留/内网地址 {raw}, 已拦截')
        return url
    if _is_forbidden_ip(ip):
        raise HyperliquidConfigError(f'禁止指向内网/保留地址: {host}')
    return url


def _ms_to_utc(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).strftime(
        '%Y-%m-%dT%H:%M:%SZ')


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _f(value, default=0.0) -> float:
    """HL 数值字段一律为字符串, 容忍 None/空串"""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


class HyperliquidClient:
    """Hyperliquid 主网 Info API 客户端 (只读, 无私钥依赖)"""

    def __init__(self, base_url: str = DEFAULT_BASE_URL,
                 timeout_s: float = DEFAULT_TIMEOUT_S,
                 max_retries: int = DEFAULT_MAX_RETRIES, request_limiter=None):
        self.base_url = validate_url(base_url).rstrip('/')
        self.timeout_s = float(timeout_s)
        self.max_retries = max(1, int(max_retries))
        self.request_limiter = request_limiter
        self.http_429_count = 0
        self._session = requests.Session()
        self._session.headers['Content-Type'] = 'application/json'

    # ---- 传输层 ----

    def _post_info(self, payload: dict, *, weight=2):
        """POST /info, 网络错误与 5xx/429 指数退避重试, 其余直接定性"""
        url = self.base_url + INFO_ENDPOINT
        last_err = None
        for attempt in range(self.max_retries):
            try:
                if self.request_limiter is not None:
                    self.request_limiter.acquire(weight)
                resp = self._session.post(url, json=payload,
                                          timeout=self.timeout_s)
                if resp.status_code == 429:
                    self.http_429_count += 1
                if resp.status_code == 200:
                    return resp.json()
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_err = HyperliquidNetworkError(
                        f'HTTP {resp.status_code}: {resp.text[:120]}')
                else:
                    raise HyperliquidAPIError(
                        f'HTTP {resp.status_code} (type={payload.get("type")}): '
                        f'{resp.text[:200]}')
            except (requests.Timeout, requests.ConnectionError) as e:
                last_err = HyperliquidNetworkError(
                    f'网络异常 (type={payload.get("type")}): '
                    f'{type(e).__name__}: {e}')
            if attempt < self.max_retries - 1:
                delay = min(BACKOFF_BASE_S * (2 ** attempt), BACKOFF_CAP_S)
                delay *= (1.0 + random.SystemRandom().uniform(0, 0.5))
                time.sleep(delay)
        raise last_err

    # ---- 1. 全市场元数据与精度 ----

    def get_perp_dexs(self) -> list:
        """{"type":"perpDexs"} — 返回原始 DEX 注册表。

        列表首元素为 null (主 DEX, 原生 Crypto 永续), 其余为 builder 部署 DEX;
        HIP-2 股票/商品/指数永续全部挂在 'xyz' DEX 下, 裸 meta 查询拿不到。
        """
        return self._post_info({'type': 'perpDexs'}) or []

    @staticmethod
    def dex_names(raw_dexs: list) -> list:
        """perpDexs 原始返回 → dex 名列表 ('main' 代表 null 主 DEX)"""
        return [d.get('name') if isinstance(d, dict) else 'main'
                for d in raw_dexs]

    def get_meta(self, dex: str = None) -> dict:
        """{"type":"meta"} — universe: 标的名/szDecimals/最大杠杆"""
        payload = {'type': 'meta'}
        if dex is not None:
            payload['dex'] = dex
        return self._post_info(payload)

    def get_candle_snapshot(self, native_coin: str, start_ms: int, end_ms: int):
        """Exact native coin; caller validates closed bars and bounds. No XYZ alias fallback."""
        from .instruments import native_key, integer, require
        require(isinstance(native_coin, str), 'native coin must be text')
        dex = native_coin.split(':', 1)[0] if ':' in native_coin else 'main'
        native_key(dex, native_coin)
        require(integer(start_ms, maximum=2**53) and integer(end_ms, maximum=2**53)
                and start_ms <= end_ms, 'invalid candle bounds')
        count_bound = min(5000, (end_ms-start_ms)//3_600_000 + 1)
        return self._post_info({'type': 'candleSnapshot', 'req': {
            'coin': native_coin, 'interval': '1h', 'startTime': start_ms, 'endTime': end_ms}},
            weight=20 + (count_bound+59)//60)

    def get_meta_context_snapshot(self, dex: str = None):
        """Return public meta/context including collateral and margin tables."""
        payload = {'type': 'metaAndAssetCtxs'}
        if dex is not None:
            payload['dex'] = dex
        return self._post_info(payload)

    def get_meta_and_asset_ctxs(self, dex: str = None) -> tuple:
        """{"type":"metaAndAssetCtxs"} — (universe, 实时市场上下文) 按下标配对"""
        res = self.get_meta_context_snapshot(dex)
        if not (isinstance(res, list) and len(res) == 2):
            raise HyperliquidAPIError(f'metaAndAssetCtxs 返回结构异常: '
                                      f'{type(res).__name__}')
        universe, ctxs = res[0].get('universe', []), res[1]
        if len(universe) != len(ctxs):
            raise HyperliquidAPIError(
                f'universe ({len(universe)}) 与 ctxs ({len(ctxs)}) 长度不齐')
        return universe, ctxs

    @staticmethod
    def internal_symbol(dex: str, api_name: str) -> str:
        """API 标的名 → XNLH 内部标准名 (与 Rust hl-sync 管道同口径)。

        主 DEX: 'BTC' → 'BTC'; builder DEX: 'xyz:NVDA' → 'XYZ-NVDA'
        """
        if dex == 'main':
            return api_name
        tail = api_name.split(':')[-1] if ':' in api_name else api_name
        return f'{dex.upper()}-{tail.upper()}'

    @staticmethod
    def build_meta_records(dex_universes: list, oi_caps: dict = None) -> list:
        """元数据展开 (纯函数)。

        dex_universes: [(dex, universe, ctxs), ...] — 每个DEX 的 universe 与
        上下文按下标配对; oi_caps: {'xyz:NVDA': cap} 流动性 OI 上限 (可选)。
        """
        oi_caps = oi_caps or {}
        records = []
        for dex, universe, ctxs in dex_universes:
            for u, c in zip(universe, ctxs):
                sz_dec = int(u.get('szDecimals', 0))
                api_name = u.get('name', '')
                records.append({
                    'name': HyperliquidClient.internal_symbol(dex, api_name),
                    'api_name': api_name,
                    'dex': dex,
                    'category': ('crypto' if dex == 'main'
                                 else ('hip2_stock' if dex == 'xyz'
                                       else 'builder_dex')),
                    'sz_decimals': sz_dec,
                    'price_decimals': max(0, PRICE_MAX_DECIMALS - sz_dec),
                    'max_leverage': u.get('maxLeverage'),
                    'margin_table_id': u.get('marginTableId'),
                    'only_isolated': bool(u.get('onlyIsolated', False)),
                    'is_delisted': bool(u.get('isDelisted', False)),
                    'deployer_fee_scale': u.get('deployerFeeScale'),
                    'streaming_oi_cap': _f(oi_caps.get(api_name),
                                           default=0.0) or None,
                    'funding_rate': _f(c.get('funding')),
                    'mark_px': _f(c.get('markPx')),
                    'oracle_px': _f(c.get('oraclePx')),
                    'prev_day_px': _f(c.get('prevDayPx')),
                    'day_ntl_vlm': _f(c.get('dayNtlVlm')),
                    'open_interest': _f(c.get('openInterest')),
                })
        return records

    def build_full_meta(self) -> tuple:
        """枚举全部 DEX 并拉取元数据, 返回 (records, summary)"""
        raw_dexs = self.get_perp_dexs()
        oi_caps = {}
        for d in raw_dexs:
            if isinstance(d, dict):
                for asset, cap in d.get('assetToStreamingOiCap') or []:
                    oi_caps[f'{d.get("name")}:{asset}'] = cap
        dex_universes = []
        for dex in self.dex_names(raw_dexs):
            universe, ctxs = self.get_meta_and_asset_ctxs(
                dex=None if dex == 'main' else dex)
            dex_universes.append((dex, universe, ctxs))
        records = self.build_meta_records(dex_universes, oi_caps)
        summary = {
            'dexes': self.dex_names(raw_dexs),
            'total_perps': len(records),
            'crypto_count': sum(r['category'] == 'crypto' for r in records),
            'hip2_count': sum(r['category'] == 'hip2_stock' for r in records),
            'builder_dex_count': sum(r['category'] == 'builder_dex'
                                     for r in records),
        }
        return records, summary

    def save_meta_snapshot(self, output_path: Path) -> dict:
        """全市场元数据持久化至 hl_meta.json, 返回摘要"""
        records, summary = self.build_full_meta()
        payload = {
            'exchange': 'hyperliquid',
            'snapshot_utc': _now_utc(),
            'source': self.base_url + INFO_ENDPOINT,
            **summary,
            'symbols': {r['name']: r for r in records},
        }
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + '\n',
            encoding='utf-8')
        return {**summary, 'snapshot_utc': payload['snapshot_utc']}

    # ---- 2. 账户持仓与资产 ----

    def get_clearinghouse_state(self, user: str, dex: str = None) -> dict:
        """{"type":"clearinghouseState"} — 净值/保证金占用/持仓列表 (只读)

        `dex`: HIP-3 builder-deployed DEX 名 (如 'xyz')。省略 = 主 DEX。

        ⚠️ 每个 perp DEX 是**独立保证金账户** — 主 DEX 与 xyz 的 marginSummary
        完全分开 (实测: 主 DEX accountValue=0.0 而 xyz 有持仓)。
        只查主 DEX 会**漏掉 xyz 的全部持仓**, 这是 P0 事故的根因之一。
        多 DEX 聚合请遍历 MAINNET_ORDER_DEXS 后合并。
        """
        user = self._require_address(user)
        payload = {'type': 'clearinghouseState', 'user': user}
        if dex:
            payload['dex'] = dex
        raw = self._post_info(payload)
        margin = raw.get('marginSummary', {})
        positions = []
        for ap in raw.get('assetPositions', []) or []:
            p = ap.get('position', {}) or {}
            szi = _f(p.get('szi'))
            entry = p.get('entryPx')
            liq = p.get('liquidationPx')
            positions.append({
                'coin': p.get('coin'),
                'szi': szi,
                'side': 'long' if szi > 0 else ('short' if szi < 0 else 'flat'),
                'entry_px': _f(entry) if entry is not None else None,
                'position_value': _f(p.get('positionValue')),
                'unrealized_pnl': _f(p.get('unrealizedPnl')),
                'liquidation_px': _f(liq) if liq is not None else None,
                'leverage': p.get('leverage', {}),
                'dex': dex or 'main',
            })
        return {
            'user': user,
            'dex': dex or 'main',
            'account_value': _f(margin.get('accountValue')),
            'total_margin_used': _f(margin.get('totalMarginUsed')),
            'total_ntl_pos': _f(margin.get('totalNtlPos')),
            'withdrawable': _f(raw.get('withdrawable')),
            'positions': positions,
        }

    def get_spot_clearinghouse_state(self, user: str) -> dict:
        """{"type":"spotClearinghouseState"} — Spot 账户余额 (只读)"""
        user = self._require_address(user)
        return self._post_info({'type': 'spotClearinghouseState', 'user': user})

    # ---- 3. 资金费率与市场深度 ----

    def get_funding_history(self, coin: str, start_time_ms: int,
                            end_time_ms: int = None) -> list:
        """{"type":"fundingHistory"} — 逐小时资金费率历史 (UTC 归一)"""
        payload = {'type': 'fundingHistory', 'coin': coin,
                   'startTime': int(start_time_ms)}
        if end_time_ms is not None:
            payload['endTime'] = int(end_time_ms)
        raw = self._post_info(payload)
        return [{
            'coin': r.get('coin'),
            'time_ms': r.get('time'),
            'time_utc': _ms_to_utc(r['time']) if r.get('time') else None,
            'funding_rate': _f(r.get('fundingRate')),
            'premium': _f(r.get('premium')),
        } for r in raw or []]

    def get_l2_book(self, coin: str, depth_levels: int = 10) -> dict:
        """{"type":"l2Book"} — 盘口买卖一档与 top-N 深度量"""
        raw = self._post_info({'type': 'l2Book', 'coin': coin})
        levels = raw.get('levels') or [[], []]
        bids = [( _f(l.get('px')), _f(l.get('sz'))) for l in levels[0][:depth_levels]]
        asks = [( _f(l.get('px')), _f(l.get('sz'))) for l in levels[1][:depth_levels]]
        best_bid = bids[0][0] if bids else None
        best_ask = asks[0][0] if asks else None
        spread_pct = None
        if best_bid and best_ask and (best_bid + best_ask) / 2 > 0:
            spread_pct = ((best_ask - best_bid)
                          / ((best_bid + best_ask) / 2) * 100.0)
        return {
            'coin': raw.get('coin', coin),
            'event_time': raw.get('time'),
            'time_utc': _ms_to_utc(raw['time']) if raw.get('time') else None,
            'best_bid': best_bid, 'best_ask': best_ask,
            'best_bid_sz': bids[0][1] if bids else 0.0,
            'best_ask_sz': asks[0][1] if asks else 0.0,
            'spread_pct': spread_pct,
            'bid_depth_top': round(sum(sz for _, sz in bids), 6),
            'ask_depth_top': round(sum(sz for _, sz in asks), 6),
            'bids': bids, 'asks': asks,
        }

    # ---- 4. Agent 授权检查桩 (signer.py 预留) ----

    @staticmethod
    def _require_address(addr: str) -> str:
        addr = (addr or '').strip()
        if not (addr.startswith('0x') and len(addr) == 42
                and all(c in '0123456789abcdefABCDEF' for c in addr[2:])):
            raise HyperliquidConfigError(
                f'钱包地址格式非法 (期望 0x + 40 位十六进制): {addr[:12]!r}...')
        return addr

    def check_agent_approval(self, master_address: str,
                             agent_address: str) -> dict:
        """校验 Master 是否已授权指定 Agent (读取 extraAgents 字段)。

        只读查询, 不涉及签名; 返回 {'approved': bool, 'agents': [...]}。
        """
        master = self._require_address(master_address)
        agent = self._require_address(agent_address)
        res = self._post_info({'type': 'extraAgents', 'user': master})
        agents = res.get('extraAgents', res) if isinstance(res, dict) else res
        agents = agents or []
        approved = [a for a in agents
                    if str(a.get('address', a.get('user', ''))).lower() == agent.lower()]
        return {
            'master': master,
            'agent': agent,
            'approved': bool(approved),
            'agents': agents,
        }


# ---- 自检入口 (无私钥, 直连主网) ----

def _demo() -> int:
    client = HyperliquidClient()
    print(f'== Hyperliquid 主网自检 == {client.base_url}')

    records, summary = client.build_full_meta()
    live = [r for r in records if not r['is_delisted']]
    n_hip2 = sum(r['category'] == 'hip2_stock' for r in live)
    n_bld = sum(r['category'] == 'builder_dex' for r in live)
    n_crypto = sum(r['category'] == 'crypto' for r in live)
    print(f'DEX ({len(summary["dexes"])}): {summary["dexes"]} | '
          f'全市场永续: {summary["total_perps"]} | 在市: {len(live)} '
          f'(Crypto {n_crypto} / HIP-2 {n_hip2} / 其他Builder {n_bld})')

    print('\n-- 前 5 标的 (主 DEX): 精度 / 杠杆 / 当前资金费 --')
    main_live = [r for r in live if r['dex'] == 'main']
    for r in main_live[:5]:
        print(f'{r["name"]:<8} szDecimals={r["sz_decimals"]} '
              f'priceDecimals={r["price_decimals"]} '
              f'maxLev={r["max_leverage"]}x '
              f'funding={r["funding_rate"]:.6%}/h')

    hip2_live = [r for r in live if r['category'] == 'hip2_stock']
    if hip2_live:
        print(f'\n-- HIP-2 样例 ({len(hip2_live)} 只在市, 依 24h 成交额取前 5) --')
        for r in sorted(hip2_live, key=lambda x: -x['day_ntl_vlm'])[:5]:
            print(f'{r["name"]:<14} szDecimals={r["sz_decimals"]} '
                  f'priceDecimals={r["price_decimals"]} '
                  f'maxLev={r["max_leverage"]}x '
                  f'24hVlm=${r["day_ntl_vlm"]:,.0f}')

    for coin in ('BTC', 'ETH'):
        book = client.get_l2_book(coin, depth_levels=5)
        print(f'\n-- {coin} 盘口 ({book["time_utc"]}) --')
        print(f'  买一 {book["best_bid"]} x {book["best_bid_sz"]} | '
              f'卖一 {book["best_ask"]} x {book["best_ask_sz"]} | '
              f'点差 {book["spread_pct"]:.4f}% | '
              f'top5 深度 bid {book["bid_depth_top"]} / ask {book["ask_depth_top"]}')

    wallet = os.environ.get('HL_WALLET_ADDRESS', '').strip()
    if wallet:
        state = client.get_clearinghouse_state(wallet)
        print(f'\n-- 账户 {state["user"][:10]}... --')
        print(f'  净值 ${state["account_value"]:,.2f} | '
              f'占用保证金 ${state["total_margin_used"]:,.2f} | '
              f'可提 ${state["withdrawable"]:,.2f} | 持仓 {len(state["positions"])} 笔')
        for p in state['positions']:
            print(f'  {p["coin"]} {p["side"]} {p["szi"]} @ {p["entry_px"]} '
                  f'uPnL {p["unrealized_pnl"]}')
    else:
        print('\n(未设置 HL_WALLET_ADDRESS 环境变量, 跳过账户持仓只读查询)')

    path = Path(DATA_DIR) / META_SNAPSHOT_NAME
    summary = client.save_meta_snapshot(path)
    print(f'\n元数据快照已写入: {path}')
    print(f'  {summary}')
    return 0


def main(argv=None) -> int:
    try:
        args = sys.argv[1:] if argv is None else argv
        if args:
            from quant.hl.instruments import run_cli
            return run_cli(args, HyperliquidClient)
        return _demo()
    except HyperliquidAPIError as e:
        print(f'FATAL: Hyperliquid 交互失败: {e}')
        return 1
    except Exception as e:
        print(f'FATAL: 未预期异常 {type(e).__name__}: {e}')
        return 1


if __name__ == '__main__':
    sys.exit(main())
