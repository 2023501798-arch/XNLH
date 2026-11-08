"""Which market hours a Hyperliquid symbol trades in. Shared by the recorders, the calendar and the panel."""
from datetime import date, timedelta


def is_us_daylight_saving(d: date) -> bool:
    """判断指定 UTC 日期是否处于美股夏令时 (3月第二个周日 ~ 11月第一个周日)"""
    year = d.year
    march_first = date(year, 3, 1)
    days_to_first_sun = (7 - (march_first.weekday() + 1) % 7) % 7
    second_sunday_march = march_first + timedelta(days=days_to_first_sun + 7)

    nov_first = date(year, 11, 1)
    days_to_nov_sun = (7 - (nov_first.weekday() + 1) % 7) % 7
    first_sunday_nov = nov_first + timedelta(days=days_to_nov_sun)

    return second_sunday_march <= d < first_sunday_nov


# 韩股标的种子清单: 历史人工确认的保底集合 (2026-08-14 批量上市韩股曾漏网)
# 2026-08-24 执行线: 判定升级为三级 — 种子清单 → 美盘例外 → 成交量时段指纹
# (config/session_detect.py), 新上市韩股不再依赖手工补录。
KR_STOCK_CODES = {'SAMSUNG', 'SKHYNIX', 'SKHY', 'KORU', 'DRAM',
                  'HANMI', 'LGELECTRONICS', 'NAVER', 'KODEX200', 'HYUNDAI',
                  'SAMSUNGEM', 'SMSN', 'SKHX', 'KR200'}
# 冻结决策覆盖 (优先级高于指纹): EWY/EWJ 原生韩盘但流动性在美盘,
# v2.0 实测美盘信号表现更优 (90D Exp +0.56% vs +0.05%) — 维持美股时段。
US_SESSION_OVERRIDE = {'EWY', 'EWJ'}

# 日股标的种子清单 (T-FIX-13, 2026-09-29 收口; 与 Rust `JP_STOCK_CODES` 同源)。
# 收录动因: HL xyz DEX 上的日股以公司名上架 (非东证代码), KIOXIA 进生产池前
# 该表缺失, `classify_session` 落 Default=Us, 引擎 is_eod 完全反置 (T-42)。
# 本表另解 T-FIX-13: 日股此前只靠成交量指纹落 KR 同时窗, KIOXIA 实测 KR 窗
# 占比 61.15% (14 日回看 55.77%), 距 60% 门槛极近 — 指纹一旦 None 信号窗即
# 静默翻美股, 与 is_eod/东证假日割裂。显式收录用结构性保证替代"恰好落对"。
# TSE 与 KRX 交易窗同为 UTC 0..6, 收益口径与修复前一致。
JP_STOCK_CODES = {'KIOXIA', 'SOFTBANK', 'IBIDEN'}


# 纯 Crypto 标的集合 (24/7 全天候交易，无 EOD 强制平仓)
CRYPTO_SYMBOLS = {
    'BTC', 'ETH', 'SOL', 'BNB', 'DOGE', 'XRP', '1000PEPE', 'NEAR', 'LINK',
    'ZEC', 'PUMP', 'HYPE', 'RED', 'EDEN', 'CYS', 'CLO', 'BTW', 'BSP', 'FWDI',
    'VVV', 'CRCL', 'BMNR', 'BNC', 'AVAX', 'SUI', 'APT', 'FET', 'TAO', 'RENDER',
    'BITO', '1000SHIB', '1000BONK', 'WIF', 'PEPE', 'FLOKI', 'SATS', 'PURR'
}


def classify_session(sym: str) -> str:
    """分类标的交易时段属性 (解耦非韩即美二元假设):
    - 'KR': 韩国股票 (KST 09:00-15:30 = UTC 00:00-06:00, 06:00 UTC EOD)
      —— 亦覆盖日股 (TSE 同为 UTC 00:00-06:00, T-FIX-13 显式映射, 见 JP_STOCK_CODES)
    - 'CRYPTO': 24/7 全天候加密货币 (全天候交易，豁免 EOD 强制清仓)
    - 'US': 美股股票代币 (UTC 13:00-20:00, 20:00 UTC EOD)
    """
    base = sym.replace('XYZ-', '').replace('USDT', '')
    if base in KR_STOCK_CODES:
        return 'KR'
    if base in US_SESSION_OVERRIDE:
        return 'US'
    if base in CRYPTO_SYMBOLS:
        return 'CRYPTO'
    # T-FIX-13: 日股显式映射到 KR 同时窗 (TSE/KRX 同为 UTC 0..6), 不依赖指纹。
    if base in JP_STOCK_CODES:
        return 'KR'
    try:
        from quant.config.session_detect import detect_by_volume
        v_res = detect_by_volume(base)
        if v_res == 'KR':
            return 'KR'
        elif v_res == 'US':
            return 'US'
    except Exception:
        pass
    return 'US'


def _is_korean_symbol(sym: str) -> bool:
    """判断是否为韩股标的 (向后兼容委托 classify_session)"""
    return classify_session(sym) == 'KR'


def is_crypto_symbol(sym: str) -> bool:
    """判断是否为 24/7 全天候加密资产"""
    return classify_session(sym) == 'CRYPTO'
