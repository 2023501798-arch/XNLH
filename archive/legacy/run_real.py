"""
1H 开盘突破系统 (Mode B 纯突破) — Real 引擎入口 (选股桥接驱动)
============================================================
部署: 阿里云新加坡 8.219.7.110 /opt/xnlh/quant/ (systemd: xnlh-real)
标的: 启动时从 trading_log.db pool_symbols 装载 v2 选股桥接池
      (等权 Top5, 14 天轮换); 空池 fail-closed 拒绝启动,
      代码默认池 SNDK/SPCX 仅为引导兜底, 需显式 XNLH_ALLOW_DEFAULT_POOL=1
数据: 每周期直连 fapi.binance.com 拉活跃池最近 40 根 1H K线 (含未闭合 bar)
      upsert 到 alpha_os.db, 引擎从中读取; 拉取失败退回现有数据继续运行
      (fail-open, 连续 3 周期未满额推 Telegram — 见 _FETCH_FAIL_ALERT_AFTER)
说明: 服务器可直连币安, 无需 SSH 中继; 本机 (451 封锁) 仅作代码开发
"""
import sys
import os

cur_dir = os.path.dirname(os.path.abspath(__file__))
# cur_dir 必须排在 /opt/xnlh 之前 — 否则 import trading 会命中
# 顶层旧包 /opt/xnlh/trading 而不是本目录的 quant/trading
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, cur_dir)

from dotenv import load_dotenv
load_dotenv(os.path.join(cur_dir, '.env'))
load_dotenv('/opt/xnlh/.env')

if 'XNLH_DATA_DIR' not in os.environ:
    os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

# 引导兜底池 (双标的时代遗存): 仅当桥接池为空时作最后回退 — real 引擎
# 在空池且未显式放行时直接拒启 (见 __main__ fail-closed 分支)
SYMBOLS = ['SNDK', 'SPCX']
FAPI_KLINES = 'https://fapi.binance.com/fapi/v1/klines'
HL_INFO_URL = os.getenv('HL_INFO_URL') or (
    'https://api.hyperliquid-testnet.xyz/info'
    if os.getenv('HL_TESTNET', '').lower() in ('1', 'true', 'yes')
    else 'https://api.hyperliquid.xyz/info'
)

# P-obs (2026-08-29): 拉取失败退回旧数据是既定 fail-open 设计 (可用性优先,
# 迟到门 65min 兜底敞口), 但静默降级必须可见 — 任一周期未满额累加连续
# 失败计数, 连续达阈值推 Telegram 一次 (持续失败不刷屏), 满额自动复位。
# 只加观测, 不改任何信号/下单/出场行为。
_FETCH_FAIL_ALERT_AFTER = 3
_fetch_fail_streak = 0

_http_session = None


def _get_http_session():
    global _http_session
    if _http_session is None:
        import requests
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry
        _http_session = requests.Session()
        adapter = HTTPAdapter(
            pool_connections=10,
            pool_maxsize=10,
            max_retries=Retry(total=2, backoff_factor=0.2, status_forcelist=[500, 502, 503, 504])
        )
        _http_session.mount('https://', adapter)
        _http_session.mount('http://', adapter)
    return _http_session


def fetch_realtime_klines(limit=40, exchange_type=None):
    """并发拉取活跃池 1H K线 (含 forming bar), 批量 upsert 到 alpha_os.db。
    支持 Binance 与 Hyperliquid 双交易所数据源。
    ts 统一空格分隔规范格式 ('%Y-%m-%d %H:%M:%S', UTC) 与库内现有行一致, 保证字符串排序正确。
    采用 ThreadPoolExecutor + 连接复用, 将 5 标的串行网络耗时 (~3s) 压降为单次 RTT (~200ms)。
    失败不抛异常 — 引擎退回 alpha_os.db 现有数据继续运行 (fail-closed)。"""
    import concurrent.futures
    import time
    from datetime import datetime, timezone
    from data.market_store import upsert_klines
    from trading.strategy_config import UNIVERSE as _ACTIVE_POOL

    exchange = (exchange_type or os.getenv('EXCHANGE_TYPE') or 'binance').lower()
    db_path = os.path.join(os.environ['XNLH_DATA_DIR'], 'alpha_os.db')
    syms = list(_ACTIVE_POOL) or list(SYMBOLS)
    session = _get_http_session()

    resolver = None
    if exchange in ('hyperliquid', 'hl'):
        try:
            from quant.hl.symbols import get_symbol_resolver
            resolver = get_symbol_resolver()
        except Exception:
            try:
                from hl.symbols import get_symbol_resolver
                resolver = get_symbol_resolver()
            except Exception:
                resolver = None

    def _fetch_one_binance(sym):
        url = f'{FAPI_KLINES}?symbol={sym}USDT&interval=1h&limit={limit}'
        try:
            resp = session.get(url, timeout=(3, 10))
            rows = resp.json()
            if not isinstance(rows, list) or not rows:
                raise ValueError(f'bad response: {str(rows)[:80]}')

            recs = []
            for k in rows:
                ts = datetime.fromtimestamp(k[0] / 1000, tz=timezone.utc)
                recs.append((ts.strftime('%Y-%m-%d %H:%M:%S'), sym,
                             float(k[1]), float(k[2]), float(k[3]),
                             float(k[4]), float(k[5])))
            return sym, recs, None
        except Exception as e:
            return sym, None, e

    def _fetch_one_hl(sym):
        api_name = resolver.to_api_name(sym) if resolver else sym
        clean_sym = resolver.from_hl_symbol(sym) if resolver else sym
        now_ms = int(time.time() * 1000)
        start_ms = now_ms - (limit * 3600 * 1000)
        payload = {
            "type": "candleSnapshot",
            "req": {
                "coin": api_name,
                "interval": "1h",
                "startTime": start_ms,
                "endTime": now_ms,
            },
        }
        try:
            resp = session.post(HL_INFO_URL, json=payload, timeout=(3, 10))
            rows = resp.json()
            if not isinstance(rows, list) or not rows:
                raise ValueError(f'bad response: {str(rows)[:80]}')

            recs = []
            for c in rows:
                open_ms = int(c.get('t', 0))
                ts = datetime.fromtimestamp(open_ms / 1000, tz=timezone.utc)
                recs.append((ts.strftime('%Y-%m-%d %H:%M:%S'), clean_sym,
                             float(c.get('o', 0.0)), float(c.get('h', 0.0)),
                             float(c.get('l', 0.0)), float(c.get('c', 0.0)),
                             float(c.get('v', 0.0))))
            return sym, recs, None
        except Exception as e:
            return sym, None, e

    _fetch_one = _fetch_one_hl if exchange in ('hyperliquid', 'hl') else _fetch_one_binance
    all_recs = []
    ok = 0
    failed_syms = []
    workers = min(len(syms), 10) or 5
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(_fetch_one, sym) for sym in syms]
        for f in concurrent.futures.as_completed(futures):
            sym, recs, err = f.result()
            if recs:
                all_recs.extend(recs)
                ok += 1
            else:
                failed_syms.append(sym)
                print(f'[realtime] {sym} FAILED ({type(err).__name__}: {str(err)[:70]}) — fallback existing data')

    if all_recs:
        upsert_klines(db_path, '1h', all_recs)

    if ok:
        print(f'[realtime] {ok}/{len(syms)} symbols updated (limit={limit}, concurrent, exchange={exchange})')

    # fail-open 可见性: 连续未满额达阈值 → Telegram 告警一次, 满额复位
    global _fetch_fail_streak
    if ok == len(syms):
        _fetch_fail_streak = 0
    else:
        _fetch_fail_streak += 1
        if _fetch_fail_streak == _FETCH_FAIL_ALERT_AFTER:
            target_name = 'api.hyperliquid.xyz' if exchange in ('hyperliquid', 'hl') else 'fapi.binance.com'
            _msg = (f'[data] K线拉取连续 {_fetch_fail_streak} 周期未满额 '
                    f'({ok}/{len(syms)}, 失败: {",".join(failed_syms) or "?"}) — '
                    f'引擎已退回旧数据运行 (fail-open, 65min 迟到门兜底); '
                    f'请检查服务器到 {target_name} 链路')
            print(f'[realtime] ALERT: {_msg}')
            try:
                from trading.alert import TelegramAlert
                TelegramAlert().error(_msg)
            except Exception:
                pass
    return ok


_last_fetch_ts = 0.0


def cycle_hook():
    global _last_fetch_ts
    import time
    now = time.time()
    # 限制 1H K 线增量拉取最小间隔 45 秒，避免 10s 盲循环频繁刷爆 API 导致 429
    if now - _last_fetch_ts >= 45:
        fetch_realtime_klines(limit=40)
        _last_fetch_ts = now


if __name__ == '__main__':
    # ---------------------------------------------------------
    # 进程锁：确保 Real 引擎单例运行，防止重复启动导致双倍仓位
    # ---------------------------------------------------------
    lock_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'real_engine.lock')
    try:
        lock_fd = open(lock_file_path, 'w')
        if os.name == 'posix':
            import fcntl
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            import msvcrt
            msvcrt.locking(lock_fd.fileno(), msvcrt.LK_NBLCK, 1)
    except Exception as e:
        print(f"CRITICAL: 另一个 Real 引擎进程正在运行中！获取进程锁失败: {e}")
        sys.exit(1)

    from trading.engine import TradingEngine

    exchange_type = (os.getenv('EXCHANGE_TYPE') or 'binance').lower()

    if exchange_type in ('hyperliquid', 'hl'):
        agent_key = os.getenv('HL_AGENT_PRIVATE_KEY')
        master_addr = os.getenv('HL_MASTER_ADDRESS')
        if not agent_key or not master_addr:
            print("CRITICAL: HL_AGENT_PRIVATE_KEY or HL_MASTER_ADDRESS not found in environment!")
            sys.exit(1)
        api_key = ''
        api_secret = ''
    else:
        api_key = os.getenv('BINANCE_API_KEY')
        api_secret = os.getenv('BINANCE_API_SECRET')
        if not api_key or not api_secret:
            print("CRITICAL: BINANCE_API_KEY or BINANCE_API_SECRET not found in environment!")
            sys.exit(1)

    # C-wire 修复 (2026-08-22 验收打回#1): 启动时装载桥接池配置 —
    # 0 行 = 代码默认池 (SNDK/SPCX); N 行 = v2 桥接池。
    # 打印生效池让运维看得见, 不允许静默不生效。
    from trading.strategy_config import load_pool_overrides, UNIVERSE as _ACTIVE_POOL
    _n_loaded = load_pool_overrides()
    print(f"[pool] load_pool_overrides -> {_n_loaded} 标的 "
          f"({'v2 桥接池' if _n_loaded else '代码默认池'}): {list(_ACTIVE_POOL)}")

    # T-31: hl_meta.json 解析失败会被 SymbolResolver 静默降级 (默认精度/非法 coin 寻址,
    # 哨兵空转且零日志) — HL 路径启动时对池内符号逐一校验寻址, 任何失败拒绝启动
    if exchange_type in ('hyperliquid', 'hl'):
        try:
            from quant.hl.symbols import get_symbol_resolver as _get_resolver
        except ModuleNotFoundError:
            from hl.symbols import get_symbol_resolver as _get_resolver
        _resolver = _get_resolver()
        _unresolved = [s for s in _ACTIVE_POOL if not _resolver.has_symbol(s)]
        if _unresolved:
            print(f"CRITICAL: hl_meta.json 加载失败或缺少池内符号寻址: {_unresolved} — "
                  f"拒绝启动 (否则精度与哨兵将静默错乱)")
            sys.exit(1)

    # 2026-08-23 审计修复 (P1): 装载结果推送 Telegram — 让"本进程实际交易哪个池"
    # 成为推送可见事实, 不再只躺在日志里; 与面板 /api/pool 形成人工核对锚点。
    try:
        from trading.alert import TelegramAlert
        TelegramAlert().send(
            f"[pool] real 引擎装载 {_n_loaded} 标的: "
            f"{', '.join(list(_ACTIVE_POOL)) or '默认'}")
    except Exception:
        pass

    # 2026-08-23 审计修复 (P1 fail-closed): pool_symbols 空 = DB 重建/迁移丢失,
    # 静默回退弃用池 SNDK/SPCX 属资金路径风险 — real 模式拒绝启动, 除非运维
    # 显式导出 XNLH_ALLOW_DEFAULT_POOL=1 确认要用默认池。
    if _n_loaded == 0 and os.environ.get('XNLH_ALLOW_DEFAULT_POOL', '') != '1':
        print("CRITICAL: pool_symbols 表为空且未设 XNLH_ALLOW_DEFAULT_POOL=1 — "
              "拒绝以弃用默认池 SNDK/SPCX 启动 real 引擎。"
              "确认要用默认池请显式导出该环境变量后重启。")
        try:
            from trading.alert import TelegramAlert
            TelegramAlert().error('[pool] real 引擎拒绝启动: 无桥接池 (fail-closed)')
        except Exception:
            pass
        sys.exit(1)

    # 启动即回填 200 根 (~8天), 之后每周期增量刷新 40 根
    fetch_realtime_klines(limit=200)

    # P-perf (2026-08-25): BarWatch in-flight 流水线哨兵 —
    #   哨兵标的持续在途轻量查询(limit=2, weight≈2), 新闭合bar出现在返回
    #   payload 的瞬间置位唤醒主循环 — 延迟下限=单次RTT(~100ms),
    #   替代「10秒盲睡相位差 + REST串行拉取」的 1~10s 随机延迟。
    #   注: fapi WebSocket(fstream.binance.com) 数据面在本服务器实测不可达
    #   (三种订阅姿势x四类流全零推送, spot对照正常), 故采用 REST 流水线方案。
    #   异常短退避不崩; gate 带 timeout 兜底, 行为退化等价旧轮询。
    from trading.bar_watch import BarWatch

    def _on_bar_closed(closed_open_ms):
        global _last_fetch_ts
        _last_fetch_ts = 0.0
        fetch_realtime_klines(limit=40)

    _bar_watch = BarWatch(
        sentinel_symbol=list(_ACTIVE_POOL)[0],
        exchange_type=exchange_type,
        on_new_bar=_on_bar_closed,
    )
    _bar_watch.start()
    print(f"[bar-watch] started: sentinel={_bar_watch.sentinel} (exchange={exchange_type})")

    print(f"Starting REAL Trading Engine ({exchange_type.upper()}, momentum_breakout)...")
    engine = TradingEngine(mode='real', exchange=exchange_type, api_key=api_key, api_secret=api_secret)
    engine.pre_cycle_hook = cycle_hook
    engine.bar_gate = _bar_watch.wait_gate
    engine.run(interval=10)  # 兜底轮询周期 — 哨兵见新闭合bar时被提前唤醒
