"""
Hyperliquid 标的与精度映射器 (Symbols & Precision Resolver)
============================================================
负责 XNLH 内部标准化标的代码 (如 AAPL, TSLA, BTC) 与 Hyperliquid L1 标的代号
(如 XYZ-AAPL, XYZ-TSLA, BTC) 之间的双向映射与精度格式化。

核心规范 (基于 Hyperliquid 官方 L1 规则与 hl_meta.json):
  1. HIP-2 创新区标的 (美股/韩股/外汇) 统一以 'XYZ-' 为前缀; 原生 Crypto (BTC, ETH) 无前缀。
  2. 数量精度 (szDecimals): 最小数量 step_size = 10^(-szDecimals), min_sz = step_size。
  3. 价格精度: 官方规则 price_decimals = max(0, 6 - szDecimals)。
  4. 最小下单金额: 交易所硬门禁 min_cost = 10.0 USD。
"""

import os
import json
import math
import logging
from typing import Dict, Any, Optional, List
from pathlib import Path

from quant.config.paths import DATA_DIR

logger = logging.getLogger(__name__)

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_SEED_META_PATH = os.path.join(_HERE, 'hl_meta.json')
_RUNTIME_META_PATH = os.path.join(str(DATA_DIR), 'hl_meta.json')

# Static aliases have one author; metadata still owns dynamic precision.
_IDENTITY_RULES_PATH = Path(__file__).resolve().parents[2] / 'contracts/asset-identity.rules.json'


def _load_identity_rules():
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f'duplicate asset identity key: {key}')
            result[key] = value
        return result
    rules = json.loads(_IDENTITY_RULES_PATH.read_bytes(), object_pairs_hook=unique)
    if type(rules.get('schema')) is not int or rules['schema'] != 1:
        raise ValueError('unsupported asset identity schema')
    if rules.get('venue') != 'hyperliquid' or rules.get('default_dex') != 'xyz':
        raise ValueError('unsupported asset identity venue/default DEX')
    if rules.get('main_dex') != 'main' or rules.get('legacy_prefix') != 'XYZ-' or rules.get('quote_suffix') != 'USDT':
        raise ValueError('unsupported asset identity syntax')
    routes = rules.get('main_route_symbols')
    if not isinstance(routes, list) or not routes or any(not isinstance(v, str) or not v for v in routes):
        raise ValueError('invalid main route symbols')
    if len(set(routes)) != len(routes):
        raise ValueError('duplicate main route symbols')
    groups = rules.get('alias_groups')
    if not isinstance(groups, list) or not groups:
        raise ValueError('alias groups required')
    seen, natives, canonicals = set(), set(), set()
    for group in groups:
        if not isinstance(group, dict) or group.get('dex') != rules['default_dex']:
            raise ValueError('aliases must be scoped to xyz')
        canonical, native, aliases = group.get('canonical'), group.get('native'), group.get('aliases')
        if not isinstance(canonical, str) or not canonical or not isinstance(native, str) or not native:
            raise ValueError('invalid native/canonical asset name')
        if canonical in canonicals or native in natives:
            raise ValueError('duplicate native/canonical asset')
        canonicals.add(canonical)
        natives.add(native)
        if not isinstance(aliases, list) or canonical not in aliases or native not in aliases:
            raise ValueError('missing canonical/native aliases')
        for alias in aliases:
            if not isinstance(alias, str) or not alias or alias != alias.upper() or alias in seen or alias in routes:
                raise ValueError('invalid or ambiguous asset alias')
            seen.add(alias)
    return rules


_IDENTITY_RULES = _load_identity_rules()
KNOWN_CROSS_ALIASES = {
    alias: _IDENTITY_RULES['legacy_prefix'] + group['native']
    for group in _IDENTITY_RULES['alias_groups'] for alias in group['aliases']
}
REVERSE_CROSS_ALIASES = {
    alias: group['canonical']
    for group in _IDENTITY_RULES['alias_groups']
    for alias in [*group['aliases'], _IDENTITY_RULES['legacy_prefix'] + group['native'],
                  _IDENTITY_RULES['default_dex'].upper() + ':' + group['native']]
}


_CANONICAL_ALIASES = {alias: group['canonical'] for group in _IDENTITY_RULES['alias_groups'] for alias in group['aliases']}

def _canonical_symbol(symbol):
    s = symbol.strip().upper()
    prefix = _IDENTITY_RULES['legacy_prefix']
    quote = _IDENTITY_RULES['quote_suffix']
    namespace = _IDENTITY_RULES['default_dex'].upper()
    routes = _IDENTITY_RULES['main_route_symbols']
    head, separator, tail = s.partition(':')
    if separator:
        if tail == quote and (head in routes or head.startswith(prefix)):
            return _canonical_symbol(head)
        if head != namespace or ':' in tail:
            return s
        value = _CANONICAL_ALIASES.get(tail, tail)
        if value in routes or value.startswith(prefix) or value.endswith(quote):
            return namespace + ':' + value
        return value
    value = s.removeprefix(prefix).removesuffix(quote)
    value = _CANONICAL_ALIASES.get(value, value)
    if s.startswith(prefix) and (value in routes or value.startswith(prefix) or value.endswith(quote)):
        return namespace + ':' + value
    return value


class SymbolResolver:
    """Hyperliquid 标的与精度转换器"""

    def __init__(self, meta_path: Optional[str] = None):
        if meta_path:
            self.meta_path = meta_path
        elif os.path.exists(_RUNTIME_META_PATH):
            self.meta_path = _RUNTIME_META_PATH
        else:
            self.meta_path = _SEED_META_PATH
        self._meta_cache: Dict[str, Dict[str, Any]] = {}
        self._alias_map: Dict[str, str] = {}
        self.load_meta()

    def load_meta(self, path: Optional[str] = None) -> bool:
        """从 JSON 文件装载元数据快照"""
        target = path or self.meta_path
        if not os.path.exists(target):
            return False

        try:
            with open(target, 'r', encoding='utf-8') as f:
                data = json.load(f)
            raw_symbols = data.get('symbols', {})
            if isinstance(raw_symbols, dict) and raw_symbols:
                records = list(raw_symbols.values())
            else:
                records = data.get('records', [])

            self._meta_cache.clear()
            self._alias_map.clear()

            for rec in records:
                name = rec.get('name', '')
                if not name:
                    continue
                sz_dec = int(rec.get('sz_decimals', rec.get('szDecimals', 0)))
                price_dec = int(rec.get('price_decimals', max(0, 6 - sz_dec)))
                max_lev = float(rec.get('max_leverage', rec.get('maxLeverage', 20.0)))
                step = 10.0 ** (-sz_dec)
                tick = 10.0 ** (-price_dec)
                api_name = rec.get('api_name', name)
                dex = rec.get('dex', 'main')
                is_hip2 = bool(rec.get('is_hip2', name.startswith('XYZ-') or dex != 'main'))
                category = rec.get('category', 'stock' if is_hip2 else 'crypto')

                info = {
                    'name': name,
                    'api_name': api_name,
                    'dex': dex,
                    'szDecimals': sz_dec,
                    'price_decimals': price_dec,
                    'step_size': step,
                    'tick_size': tick,
                    'min_sz': step,
                    'min_cost': 10.0,
                    'max_leverage': max_lev,
                    'is_hip2': is_hip2,
                    'category': category,
                }
                self._meta_cache[name] = info

                # 建立别名映射: AAPL -> XYZ-AAPL, AAPLUSDT -> XYZ-AAPL, XYZ-AAPL -> XYZ-AAPL
                clean = name.replace('XYZ-', '').replace('USDT', '')
                self._alias_map[name.upper()] = name
                self._alias_map[clean.upper()] = name
                self._alias_map[f"{clean}USDT".upper()] = name
                if api_name:
                    self._alias_map[api_name.upper()] = name

            # 注入跨交易所已知别名 (如 SAMSUNG -> XYZ-SMSN)
            for alias, target in KNOWN_CROSS_ALIASES.items():
                if target in self._meta_cache:
                    self._alias_map[alias.upper()] = target

            return True
        except Exception as meta_err:
            # T-31: 加载失败绝不可静默 — 否则全部符号退化为默认精度/非法 coin 寻址,
            # 哨兵空转、订单 tick 不合规, 且全程零日志 (实盘最危险的失效模式)
            logger.error(f"[SymbolResolver] hl_meta.json 加载失败: {meta_err} — "
                         f"全部符号将退化为默认精度, run_real 将 fail-closed 拒绝启动")
            return False

    def has_symbol(self, symbol: str) -> bool:
        """检查标的是否在 Hyperliquid 元数据快照中收录"""
        sym_clean = symbol.strip().upper()
        if sym_clean in self._alias_map:
            return True
        hl_sym = self.to_hl_symbol(symbol)
        return hl_sym in self._meta_cache

    def to_hl_symbol(self, symbol: str) -> str:
        """内部符号 -> Hyperliquid 官方标的代码"""
        sym_clean = symbol.strip().upper()
        if sym_clean in self._alias_map:
            return self._alias_map[sym_clean]
        if sym_clean in KNOWN_CROSS_ALIASES:
            target = KNOWN_CROSS_ALIASES[sym_clean]
            if target in self._meta_cache:
                return target
        if sym_clean.startswith('XYZ-'):
            return sym_clean
        # 默认假设美股/TradFi 走 HIP-2 前缀
        return f"XYZ-{sym_clean.replace('USDT', '')}"

    def from_hl_symbol(self, hl_symbol: str) -> str:
        """Hyperliquid 官方标的代码 -> 内部统一清洁代码。

        契约与转换规则:
        1. 静态别名来自 contracts/asset-identity.rules.json，仅适用于 xyz。
        2. 非 xyz 命名空间完整保留；不以显示名判断两个 DEX 合约相同。
        3. XYZ-/USDT 仅用于旧调用标签兼容；显式 wire 原生名字不随意删前后缀。
        4. 可能与主 DEX 或旧标签歧义的 xyz 名称保留显式命名空间。
        """
        return _canonical_symbol(hl_symbol) if hl_symbol else ""

    def to_api_name(self, symbol: str) -> str:
        """获取 Hyperliquid SDK / API 识别的 coin 名称 (如 xyz:AAPL 或 BTC)"""
        info = self.get_info(symbol)
        return info.get('api_name', info['name'])

    def get_info(self, symbol: str) -> Dict[str, Any]:
        """获取标的精度与交易规则"""
        hl_sym = self.to_hl_symbol(symbol)
        if hl_sym in self._meta_cache:
            return self._meta_cache[hl_sym]

        # 未收录标的的防御性默认值
        is_hip2 = hl_sym.startswith('XYZ-')
        return {
            'name': hl_sym,
            'szDecimals': 2,
            'price_decimals': 4,
            'step_size': 0.01,
            'tick_size': 0.0001,
            'min_sz': 0.01,
            'min_cost': 10.0,
            'max_leverage': 20.0,
            'is_hip2': is_hip2,
            'category': 'stock' if is_hip2 else 'crypto',
        }

    def get_category(self, symbol: str) -> str:
        """返回标的分类: 'stock' (股票/TradFi HIP-2) 或 'crypto' (加密资产)"""
        info = self.get_info(symbol)
        cat = str(info.get('category', '')).lower()
        if 'stock' in cat or info.get('is_hip2'):
            return 'stock'
        return 'crypto'

    def list_hip2_symbols(self) -> List[str]:
        """列出元数据快照中全部 HIP-2 创新区标的 (清洁内部代码, 排序)。

        用于全宇宙批量回填 (--universe) 与管线扫描; 过滤: is_hip2=True 且 XYZ- 前缀
        (原生 Crypto 如 BTC 无前缀, 不入选)。
        """
        out = set()
        for name, info in self._meta_cache.items():
            if info.get('is_hip2') and str(name).startswith('XYZ-'):
                out.add(str(name).replace('XYZ-', '').replace('USDT', ''))
        return sorted(out)

    def is_stock(self, symbol: str) -> bool:
        """是否为股票/传统金融 HIP-2 标的"""
        return self.get_category(symbol) == 'stock'

    def is_crypto(self, symbol: str) -> bool:
        """是否为原生加密标的 (BTC, ETH 等)"""
        return self.get_category(symbol) == 'crypto'

    def filter_symbols(self, symbols: List[str], category: str = 'stock') -> List[str]:
        """按类别严格筛选标的列表，实现股票与代币的强物理隔离"""
        cat_norm = 'stock' if 'stock' in category.lower() else 'crypto'
        return [s for s in symbols if self.get_category(s) == cat_norm]

    def round_sz(self, symbol: str, sz: float) -> float:
        """根据 szDecimals 向下截断订单数量 (floor 语义防穿仓)"""
        info = self.get_info(symbol)
        step = info['step_size']
        sz_dec = info['szDecimals']
        if step <= 0:
            return sz
        # T-30: IEEE 浮点使 sz/step 商可落在整数下方 (实测 1.13/0.01 = 112.999...),
        # floor 前加随商放大的相对容差, 防止平仓多丢一档留残仓; 容差远小于 1 档, 永不向上越界
        q = sz / step
        floored = math.floor(q + 1e-9 * max(1.0, abs(q))) * step
        return round(floored, sz_dec)

    def round_px(self, symbol: str, px: float) -> float:
        """根据 price_decimals 与 5 位有效数字规范四舍五入订单价格"""
        info = self.get_info(symbol)
        p_dec = info.get('price_decimals', 4)
        if px <= 0:
            return round(px, p_dec)
        try:
            # Hyperliquid 协议规范: 价格至多 5 位有效数字且不超过 price_decimals
            magnitude = math.floor(math.log10(abs(px)))
            sig_fig_dec = max(0, 5 - magnitude - 1)
            final_dec = min(p_dec, sig_fig_dec)
            res = round(px, final_dec)
            return int(res) if final_dec == 0 else res
        except Exception:
            return round(px, p_dec)

    def format_sz(self, symbol: str, sz: float) -> str:
        """输出交易所标准字符串格式的订单数量"""
        info = self.get_info(symbol)
        rounded = self.round_sz(symbol, sz)
        sz_dec = info['szDecimals']
        if sz_dec == 0:
            return str(int(rounded))
        return f"{rounded:.{sz_dec}f}"

    def format_px(self, symbol: str, px: float) -> str:
        """输出交易所标准字符串格式的订单价格"""
        info = self.get_info(symbol)
        p_dec = info['price_decimals']
        rounded = self.round_px(symbol, px)
        if p_dec == 0:
            return str(int(rounded))
        return f"{rounded:.{p_dec}f}"


# 单例实例
_GLOBAL_RESOLVER = SymbolResolver()

def get_symbol_resolver() -> SymbolResolver:
    return _GLOBAL_RESOLVER
