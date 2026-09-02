"""新鲜度门槛 (--full 部署, 2026-08-23 验收打回项)
====================================================
背景: --full 上传的本地 alpha_os.db 停在 2026-08-18, 若不在服务器侧补新并校验,
200 根信号窗口会含 ~3 天空洞, EMA/ATR/信号静默出错且无告警。

规则: 交易池标的 (代码默认 SNDK/SPCX ∪ universe.db PRODUCTION 池) 的 ohlcv_1h
MAX(ts) 必须 ≥ 当前 UTC 时间 - 24h。任一不满足 exit 1 (deploy 中止重启)。

时间戳兼容: 'T' 分隔与空格分隔并存时按空格归一后字符串比较 (同为 UTC 字典序)。
"""
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

# env 覆盖仅用于本地自测; 服务器上走默认路径
ALPHA_DB = os.environ.get('XNLH_ALPHA_DB', '/opt/xnlh/data/alpha_os.db')
UNIVERSE_DB = os.environ.get('XNLH_UNIVERSE_DB', '/opt/xnlh/quant/universe/universe.db')
TRADING_DB = os.environ.get('XNLH_TRADING_DB', '/opt/xnlh/data/trading_log.db')
MAX_AGE_HOURS = 24


def _resolve_pool():
    """交易池动态解析 (2026-08-23 审计修复 P1): 旧实现硬编码 SNDK/SPCX 并集 —
    换池后旧标的停更必然误报, 会把合法 --full 部署的新鲜度门槛卡死。
    现优先 trading_log.db pool_symbols 表 (与引擎装载同源), 回退 universe.db
    PRODUCTION; 两处皆空 = 不知道在交易什么 → fail-closed 拒绝放行。"""
    import json
    syms = []
    try:
        conn = sqlite3.connect(TRADING_DB)
        try:
            for s, c in conn.execute(
                    'SELECT symbol, config FROM pool_symbols').fetchall():
                try:
                    if not (json.loads(c) or {}).get('active', True):
                        continue
                except Exception:
                    pass
                if s not in syms:
                    syms.append(s)
        finally:
            conn.close()
    except Exception:
        pass
    if not syms:
        try:
            conn = sqlite3.connect(UNIVERSE_DB)
            try:
                syms = [r[0] for r in conn.execute(
                    'SELECT base_asset FROM symbols WHERE state = ?',
                    ('PRODUCTION',)).fetchall() if r[0]]
            finally:
                conn.close()
        except Exception:
            pass
    return sorted(set(syms))


def main():
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS)
              ).strftime('%Y-%m-%d %H:%M:%S')

    symbols = _resolve_pool()
    if not symbols:
        print('[gate] FATAL: 无法解析活跃交易池 (pool_symbols 与 PRODUCTION 均空) '
              '— 拒绝在不知道交易池的情况下放行重启')
        return 1

    conn = sqlite3.connect(ALPHA_DB)
    stale = []
    for sym in sorted(symbols):
        row = conn.execute(
            'SELECT MAX(ts) FROM ohlcv_1h WHERE symbol=?', (sym,)).fetchone()
        mx = row[0] if row else None
        if mx is None or str(mx).replace('T', ' ') < cutoff:
            stale.append((sym, mx))
    conn.close()

    if stale:
        print(f'STALE {len(stale)}/{len(symbols)} (cutoff={cutoff}):')
        for sym, mx in stale:
            print(f'  {sym}: max_ts={mx}')
        return 1
    print(f'FRESH: {len(symbols)} 个交易池标的 1H 数据均 ≤{MAX_AGE_HOURS}h (cutoff={cutoff})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
