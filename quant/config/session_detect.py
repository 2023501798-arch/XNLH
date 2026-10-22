"""交易时段自动识别 — 成交量指纹 (2026-08-24 执行线)
====================================================
背景: KR 股识别曾靠手写代码集合, 不随池更新 (2026-08-14 批量上市韩股
漏网被当美股时段处理的事故模式)。本模块用量价时段指纹自动判定:

  韩股 (KRX) 小时成交量集中于 KST 盘 = UTC 00-06;
  美股集中于 UTC 13-20。取近 30 天两窗口量能占比, 优势方 ≥60% 即判定。

判定优先级 (调用方 _is_korean_symbol 负责):
  1. 种子清单 (历史人工确认, 零回归保底)
  2. 美盘例外覆盖 (如 EWY: 原生韩盘但 v2.0 实测美盘表现更优, 冻结决策)
  3. 本模块成交量指纹 (新上市标的自动归类)

数据源: 显式文件 > 显式目录内 hyperliquid_1h/alpha > 兼容默认布局 (只读)。任何异常返回 None,
由调用方保守回退 — 本模块绝不抛断交易链路。
"""
import os
import sqlite3
from pathlib import Path

_KR_WIN = set(range(0, 7))      # UTC 0-6   (KST 09:00-15:30)
_US_WIN = set(range(13, 21))    # UTC 13-20 (US regular)
_DOMINANCE = 0.60               # 优势方占比门槛
_LOOKBACK_DAYS = 30
_MIN_VOLUME = 0.0               # 总量下限 (0 = 仅要求窗口和为正)

# 纯 Crypto 标的集合 (24/7 全天候交易，无 EOD 强制平仓)
CRYPTO_SYMBOLS = {
    'BTC', 'ETH', 'SOL', 'BNB', 'DOGE', 'XRP', '1000PEPE', 'NEAR', 'LINK',
    'ZEC', 'PUMP', 'HYPE', 'RED', 'EDEN', 'CYS', 'CLO', 'BTW', 'BSP', 'FWDI',
    'VVV', 'CRCL', 'BMNR', 'BNC', 'AVAX', 'SUI', 'APT', 'FET', 'TAO', 'RENDER',
    'BITO', '1000SHIB', '1000BONK', 'WIF', 'PEPE', 'FLOKI', 'SATS', 'PURR'
}

from datetime import datetime, timezone, timedelta
import time

_cache = {}


def _default_db():
    # An explicit directory is a boundary, including when its preferred files are absent.
    # Resolve it before config.paths: that module may have been imported under an older env.
    env = os.environ.get('XNLH_DATA_DIR')
    if env:
        directory = os.path.abspath(env)
        for name in ('hyperliquid_1h.db', 'alpha_os.db'):
            candidate = os.path.join(directory, name)
            if os.path.exists(candidate):
                return candidate
        return os.path.join(directory, 'hyperliquid_1h.db')
    try:
        from config.paths import DB_ALPHA_OS, get_db_path
        hl_db = get_db_path('hyperliquid_1h.db')
        if os.path.exists(hl_db):
            return hl_db
        if os.path.exists(DB_ALPHA_OS):
            return DB_ALPHA_OS
    except Exception:
        pass
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.dirname(here)
    for cand in (
        os.path.join(root, '..', 'data', 'hyperliquid_1h.db'),
        os.path.join(root, '..', 'data', 'alpha_os.db'),
        os.path.join(root, 'data', 'hyperliquid_1h.db'),
        os.path.join(root, 'data', 'alpha_os.db'),
    ):
        cand = os.path.abspath(cand)
        if os.path.exists(cand):
            return cand
    return os.path.join(root, 'data', 'alpha_os.db')


def _source_version(path):
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def detect_by_volume(base_symbol, db_path=None, lookback_days=_LOOKBACK_DAYS):
    """按小时成交量时段指纹判定原生市场。返回 'KR' / 'US' / None(不确定)。

    优先查现役行情库 (hyperliquid_1h.db / alpha_os.db 的 ohlcv_1h 表)，
    兼容旧版测试夹具 (ohlcv 表)。缓存绑定实际文件、回看参数和主库/WAL版本。
    """
    try:
        path = Path(db_path or _default_db()).resolve()
        wal = Path(str(path) + '-wal')
        version = (_source_version(path), _source_version(wal) if wal.exists() else None)
        key = (base_symbol, str(path), lookback_days)
        cached = _cache.get(key)
        if cached is not None and cached[0] == version:
            return cached[1]
    except Exception:
        return None

    result = None
    try:
        # Encode URI punctuation in real filenames; mode=ro must remain a query option.
        conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
        try:
            tables = [r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            rows = []
            if 'ohlcv_1h' in tables:
                since_str = (datetime.now(timezone.utc) - timedelta(days=lookback_days)).strftime('%Y-%m-%d %H:%M:%S')
                # 2026-09-20 修复: 原 `symbol LIKE '%{base}%'` 会把**包含该子串的其他标的**
                #   一并算进成交量指纹 —— 实测 MSTR 命中 HMSTR(5003 根), 污染后 KR 占比 70.3%,
                #   导致 MSTR(MicroStrategy, 美股)被误判为韩股, 用韩盘时段(入场 1-3 点)生成信号。
                #   改为精确匹配已知写法, 与 Rust signal_builder::symbol_candidates 的候选一致。
                rows = conn.execute(
                    "SELECT CAST(strftime('%H', ts) AS INT) AS h, "
                    "SUM(volume) AS v FROM ohlcv_1h "
                    "WHERE symbol IN (?, ?, ?) AND ts >= ? "
                    "GROUP BY h",
                    (base_symbol, f'XYZ-{base_symbol}', f'{base_symbol}USDT', since_str)
                ).fetchall()
            elif 'ohlcv' in tables:
                # 兼容旧库与单测夹具
                since_ms = int(time.time() * 1000) - lookback_days * 86400 * 1000
                rows = conn.execute(
                    "SELECT CAST(strftime('%H', ts / 1000.0, 'unixepoch') AS INT) AS h, "
                    "SUM(volume) AS v FROM ohlcv "
                    "WHERE (symbol = ? OR symbol = ?) AND (interval = '1h' OR interval IS NULL) AND ts >= ? "
                    "GROUP BY h",
                    (base_symbol + 'USDT', base_symbol, since_ms)
                ).fetchall()

            vol_by_hour = {int(h): float(v or 0) for h, v in rows if h is not None}
            kr_v = sum(vol_by_hour.get(h, 0.0) for h in _KR_WIN)
            us_v = sum(vol_by_hour.get(h, 0.0) for h in _US_WIN)
            total = kr_v + us_v
            if total > _MIN_VOLUME:
                if kr_v / total >= _DOMINANCE:
                    result = 'KR'
                elif us_v / total >= _DOMINANCE:
                    result = 'US'
        finally:
            conn.close()
    except Exception:
        result = None
    _cache[key] = (version, result)
    return result


def clear_cache():
    _cache.clear()
