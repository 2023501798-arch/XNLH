"""
DCA 定投启动脚本 — SPY 永续合约

用法:
  python run.py              # 单次检查
  python run.py --loop       # 持续运行 (每5分钟, systemd 模式)
  python run.py --status     # 查看持仓
  python run.py --backtest   # 回测近300天
"""

import sys
import os

# ---------------------------------------------------------
# 进程锁：确保 DCA 引擎单例运行，防止重复启动导致双重定投
# ---------------------------------------------------------
lock_file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'dca_engine.lock')
try:
    lock_fd = open(lock_file_path, 'w')
    if os.name == 'posix':
        import fcntl
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    else:
        import msvcrt
        msvcrt.locking(lock_fd.fileno(), msvcrt.LK_NBLCK, 1)
except Exception as e:
    print(f"CRITICAL: 另一个 DCA 引擎进程正在运行中！获取进程锁失败: {e}")
    sys.exit(1)

import signal
import argparse
import time
import logging
import threading
from pathlib import Path
from datetime import datetime, timezone
from dotenv import load_dotenv
from logging.handlers import RotatingFileHandler

# 加载 .env (同目录)
env_path = Path(__file__).parent / '.env'
if not env_path.exists():
    env_path = Path(__file__).parent.parent / '.env'
load_dotenv(env_path)

sys.path.insert(0, str(Path(__file__).parent))

from config import (
    ASSETS, DAILY_AMOUNT_RMB, DIP_AMOUNT_RMB, DAILY_NOTIONAL_USDT, DIP_NOTIONAL_USDT,
    DAILY_QTY, DIP_QTY, LEVERAGE,
    SCAN_INTERVAL, DASHBOARD_PORT, LOG_DIR, STATE_DIR, RMB_USDT_RATE,
)
from dca_engine import OKXClient, DCAEngine
from notifier import get_notifier, AlertLevel
from equity_tracker import EquityTracker


# ── 日志设置 ──────────────────────────────────────

def setup_logging():
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        '%(asctime)s [%(name)s] %(levelname)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    # 控制台日志 (systemd 会捕获 stdout 写入 dca.log，无需重复添加 file handler)
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    root_logger = logging.getLogger('dca')
    root_logger.setLevel(getattr(logging, os.getenv('LOG_LEVEL', 'INFO')))
    root_logger.addHandler(console_handler)

    return root_logger


# ── OKX 客户端 ────────────────────────────────────

def create_client() -> OKXClient:
    key = os.getenv('OKX_API_KEY', '')
    secret = os.getenv('OKX_API_SECRET', '')
    phrase = os.getenv('OKX_PASSPHRASE', '')
    if not all([key, secret, phrase]):
        raise SystemExit("ERROR: OKX API 凭证未配置。请在 .env 中设置 OKX_API_KEY, OKX_API_SECRET, OKX_PASSPHRASE")
    return OKXClient(
        api_key=key,
        api_secret=secret,
        passphrase=phrase,
        proxy=os.getenv('HTTP_PROXY'),
        demo=os.getenv('OKX_USE_DEMO', 'false').lower() == 'true',
    )


# ── 命令: 单次运行 ────────────────────────────────

def cmd_run(engine: DCAEngine, notifier):
    """单次检查"""
    logger = logging.getLogger('dca.run')
    logger.info("开始检查...")
    results = engine.run_cycle()

    for r in results:
        if r.get('low_balance'):
            notifier.send(AlertLevel.CRITICAL, "余额不足", f"{r['error']}\n请尽快充值！")
        elif r['success']:
            notifier.notify_buy(
                r['asset'], r['price'], r['size'],
                r['cost_rmb'], r['buy_count'], r['reason']
            )
        else:
            notifier.notify_buy_failed(r['asset'], r['error'])

    if not results:
        logger.info("无触发")
    return results


# ── 命令: 持续循环 ────────────────────────────────

def cmd_loop(engine: DCAEngine, notifier, tracker: EquityTracker):
    """持续运行 (systemd 模式)"""
    logger = logging.getLogger('dca.loop')
    _shutdown = threading.Event()

    def handle_signal(sig, frame):
        logger.info(f"收到信号 {sig}，正在停止...")
        _shutdown.set()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    # 启动组件
    notifier.notify_system_start()
    tracker.start()

    # 启动 Dashboard (daemon 线程)
    def start_dashboard():
        from dashboard_server import set_engine, set_tracker, run_dashboard
        set_engine(engine)
        set_tracker(tracker)
        # P1 修复 (2026-08-22 回炉): 默认只绑本机回环; 公网暴露需显式
        # DASHBOARD_PUBLIC=1 (且应同时配置 DASHBOARD_API_KEY, 否则接口零鉴权)。
        _host = '0.0.0.0' if os.getenv('DASHBOARD_PUBLIC', '') == '1' else '127.0.0.1'
        run_dashboard(host=_host, port=DASHBOARD_PORT)

    dashboard_thread = threading.Thread(target=start_dashboard, daemon=True, name='dashboard')
    dashboard_thread.start()
    logger.info(f"Dashboard 已启动: http://127.0.0.1:{DASHBOARD_PORT}")

    # 主循环
    logger.info(f"主循环启动: 间隔 {SCAN_INTERVAL}s, 标的 {list(ASSETS.keys())}")
    last_daily_report_date = engine.state.get('last_daily_report_date', '')
    while not _shutdown.is_set():
        # 检查暂停标志
        paused_flag = STATE_DIR / 'paused'
        if paused_flag.exists():
            logger.debug("引擎已暂停，等待恢复...")
        else:
            try:
                cmd_run(engine, notifier)
            except Exception as e:
                logger.error(f"运行错误: {e}", exc_info=True)
                try:
                    notifier.notify_error(str(e))
                except Exception:
                    pass

        # 每天 UTC 01:00 (美股收盘后/北京时间 09:00) 发送一次持仓报告 + 资金费更新 + 仓位校验
        now_utc = datetime.now(timezone.utc)
        today = now_utc.strftime('%Y-%m-%d')
        if today != last_daily_report_date and now_utc.hour == 1:
            try:
                # 更新资金费
                engine.update_funding_fees()
                # 仓位校验
                engine.daily_verify()
                # 发送报告
                summary = engine.get_summary()
                notifier.notify_daily_summary(summary)
                last_daily_report_date = today
                engine.state['last_daily_report_date'] = today
                engine._save_state()
                logger.info("每日电报报告已发送")
            except Exception as e:
                logger.error(f"每日报告发送失败: {e}")

        _shutdown.wait(SCAN_INTERVAL)

    # 清理
    tracker.stop()
    notifier.notify_system_stop()
    logger.info("系统已停止")


# ── 命令: 持仓查看 ────────────────────────────────

def cmd_status(engine: DCAEngine):
    """查看持仓"""
    summary = engine.get_summary()

    print("=" * 60)
    print("  DCA 持仓摘要")
    print("=" * 60)

    total_cost = 0
    total_value = 0

    for asset, s in summary.items():
        ref = engine.state['assets'].get(asset, {}).get('ref_price', 0)
        next_trigger = ref * 0.99 if ref > 0 else 0

        print(f"\n  {asset}:")
        print(f"    当前价格:  ${s['current_price']:.2f}")
        print(f"    持仓数量:  {s['total_size']:.4f}")
        print(f"    均价:      ${s['avg_price']:.2f}")
        print(f"    成本:      ${s['total_cost_usdt']:.2f} USDT")
        print(f"    市值:      ${s['market_value']:.2f} USDT")
        print(f"    盈亏:      ${s['pnl_usdt']:.2f} ({s['pnl_pct']:+.2%})")
        print(f"    年化:      {s.get('annualized_pct', 0):+.2%}")
        print(f"    持仓天数:  {s.get('days_held', 0)}")
        print(f"    买入次数:  {s['buy_count']}")
        print(f"    参考价格:  ${ref:.2f}")
        print(f"    下次触发:  ${next_trigger:.2f} (跌1%)")
        total_cost += s['total_cost_usdt']
        total_value += s['market_value']

    pnl = total_value - total_cost
    pnl_pct = pnl / total_cost if total_cost > 0 else 0

    print(f"\n  {'─' * 50}")
    print(f"  总成本:  ${total_cost:.2f} USDT")
    print(f"  总市值:  ${total_value:.2f} USDT")
    print(f"  总盈亏:  ${pnl:.2f} ({pnl_pct:+.2%})")
    print(f"  已投入:  {engine.state.get('total_invested_rmb', 0):.0f} RMB")
    print(f"  总买入:  {engine.state.get('total_buys', 0)} 次")
    print("=" * 60)


# ── 命令: 回测 ────────────────────────────────────

def cmd_backtest():
    """回测"""
    import requests as req

    print("=" * 60)
    print("  DCA 回测 — SPY 组合策略 (按固定合约数量)")
    print(f"  每天: {DAILY_QTY} 张 (当前约 {DAILY_QTY*730:.2f} USDT / 保证金约 {DAILY_QTY*730/LEVERAGE*RMB_USDT_RATE:.1f} RMB)")
    print(f"  跌了: {DIP_QTY} 张 (当前约 {DIP_QTY*730:.2f} USDT / 保证金约 {DIP_QTY*730/LEVERAGE*RMB_USDT_RATE:.1f} RMB)")
    print(f"  杠杆: {LEVERAGE}x")
    print("=" * 60)

    proxy = os.getenv('HTTP_PROXY')
    proxies = {'http': proxy, 'https': proxy} if proxy else None

    for asset, cfg in ASSETS.items():
        inst_id = cfg['inst_id']

        r = req.get(
            'https://www.okx.com/api/v5/market/candles',
            params={'instId': inst_id, 'bar': '1D', 'limit': '300'},
            proxies=proxies, timeout=15,
        )
        data = r.json()
        if data.get('code') != '0':
            print(f"  {asset}: 获取数据失败")
            continue

        candles = sorted(data['data'], key=lambda x: int(x[0]))
        closes = [float(c[4]) for c in candles]
        timestamps = [int(c[0]) for c in candles]

        ref_price = 0
        total_size = 0
        total_cost = 0
        buy_count = 0
        buys = []

        for i, price in enumerate(closes):
            ts = datetime.fromtimestamp(timestamps[i] / 1000).strftime('%Y-%m-%d')

            if ref_price == 0:
                ref_price = price
                size = DAILY_QTY
                cost_usdt = size * price
                cost_rmb = (cost_usdt / LEVERAGE) * RMB_USDT_RATE
                total_size += size
                total_cost += cost_usdt
                buy_count += 1
                buys.append((ts, price, size, cost_rmb))
                continue

            is_dip = price < ref_price
            if is_dip:
                size = DIP_QTY
                cost_usdt = size * price
                cost_rmb = (cost_usdt / LEVERAGE) * RMB_USDT_RATE
                total_size += size
                total_cost += cost_usdt
                buy_count += 1
                buys.append((ts, price, size, cost_rmb))
            else:
                size = DAILY_QTY
                cost_usdt = size * price
                cost_rmb = (cost_usdt / LEVERAGE) * RMB_USDT_RATE
                total_size += size
                total_cost += cost_usdt
                buy_count += 1
                buys.append((ts, price, size, cost_rmb))
            ref_price = price

        current_price = closes[-1]
        market_value = total_size * current_price
        pnl = market_value - total_cost
        pnl_pct = pnl / total_cost if total_cost > 0 else 0
        avg_price = total_cost / total_size if total_size > 0 else 0

        print(f"\n  {asset} ({len(closes)} 天):")
        print(f"    当前价格:  ${current_price:.2f}")
        print(f"    持仓:      {total_size:.4f} @ ${avg_price:.2f}")
        print(f"    成本:      ${total_cost:.2f} USDT ({total_cost*RMB_USDT_RATE/LEVERAGE:.0f} RMB)")
        print(f"    市值:      ${market_value:.2f} USDT")
        print(f"    盈亏:      ${pnl:.2f} ({pnl_pct:+.2%})")
        print(f"    买入次数:  {buy_count}")

        for ts, price, size, rmb in buys:
            print(f"      {ts}  ${price:.2f}  x{size:.4f}  {rmb:.1f} RMB")

    print("=" * 60)


# ── 主入口 ────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description='DCA 定投 — SPY')
    parser.add_argument('--loop', action='store_true', help='持续运行')
    parser.add_argument('--status', action='store_true', help='查看持仓')
    parser.add_argument('--backtest', action='store_true', help='回测')
    args = parser.parse_args()

    if args.backtest:
        cmd_backtest()
        return

    setup_logging()
    logger = logging.getLogger('dca.main')

    client = create_client()
    engine = DCAEngine(client)
    notifier = get_notifier()
    tracker = EquityTracker(engine)

    if args.status:
        cmd_status(engine)
    elif args.loop:
        logger.info("启动 DCA 系统 (loop 模式)")
        cmd_loop(engine, notifier, tracker)
    else:
        cmd_run(engine, notifier)


if __name__ == '__main__':
    main()
