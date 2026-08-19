# -*- coding: utf-8 -*-
"""
美股宏观行业轮动 5D 波段系统 — 实盘 / 影子运行主入口 (v3.0)
=============================================================================
部署架构规范 (严格遵守实盘六大铁律):
1. [铁律 1] 进程锁: 第一行永远获取排他进程锁，无锁立即终止，杜绝多进程冲突双倍下单
2. [铁律 2] 单一时区: 内部统一使用 UTC 时区，禁止一切本地偏移混入数据库
3. [铁律 3] 信号同源: 实盘与回测 100% 共享 signal_builder 与 execution_filter
4. [铁律 4] 内存易失: 任何关键状态 (开平仓、极值更新、资金流水) 变动后下一行立即持久化到数据库
5. [铁律 5] 防接盘执行: 严格执行 AntiTrapFilter (平开直接进、温和高开看 15M VWAP、超高开放弃)
6. [铁律 6] MAE / MFE: 每笔交易全生命周期记录最大浮亏 (MAE) 与最大浮盈 (MFE)

启动方式:
  python run_real.py --mode shadow --capital 10000   # 影子模式 (7-10 天验证)
  python run_real.py --mode real --capital 525        # 实盘模式 (小资金)
"""

import sys
import os

# =====================================================================
# 铁律 1: 进程锁 — 确保系统单例运行
# =====================================================================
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
    print(f"CRITICAL: 另一个实盘/影子引擎正在运行中！无法获取进程锁: {e}")
    sys.exit(1)

import time
import argparse
import sqlite3
from datetime import datetime, timezone, timedelta
import pandas as pd
import numpy as np

# =====================================================================
# 路径设置 — 兼容本地开发和服务器部署
# =====================================================================
cur_dir = os.path.dirname(os.path.abspath(__file__))
quant_dir = os.path.dirname(cur_dir)  # d:/XNLH or /opt/xnlh
if cur_dir not in sys.path:
    sys.path.insert(0, cur_dir)
if quant_dir not in sys.path:
    sys.path.insert(0, quant_dir)

# 导入管道引擎 (兼容两种寻径)
try:
    from trading.shadow_pipeline_engine import ShadowPipelineEngine
except ImportError:
    from quant.trading.shadow_pipeline_engine import ShadowPipelineEngine

# 导入选股器 (可选 — 数据库不存在时跳过)
try:
    try:
        from selection.universe_selector import UniverseSelector
    except ImportError:
        from quant.selection.universe_selector import UniverseSelector
    HAS_SELECTOR = True
except ImportError:
    HAS_SELECTOR = False

# 导入交易所适配器 (可选 — real 模式需要)
try:
    try:
        from trading.exchange import ExchangeAdapter
    except ImportError:
        from quant.trading.exchange import ExchangeAdapter
    HAS_EXCHANGE = True
except ImportError:
    HAS_EXCHANGE = False


def _get_current_prices(engine, exchange=None, db_path=None):
    """
    获取所有活跃持仓的当前价格。
    real 模式: 通过交易所 API 拉取实时 ticker
    shadow 模式: 从 market_universe_4m.db 读取最近 1H K 线的 high/low/close
    """
    prices = {}
    if not engine.positions:
        return prices

    if engine.mode == 'real' and exchange:
        # 实盘: 交易所 API
        for sym in engine.positions:
            p = exchange.get_price(sym)
            if p and p > 0:
                prices[sym] = {'high': p, 'low': p, 'close': p}
    else:
        # shadow: 从 market_universe_4m.db 读取最近 1H bar (60 个标的全覆盖)
        try:
            data_dir = os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data')
            binance_db = os.path.join(data_dir, 'market_universe_4m.db')
            conn = sqlite3.connect(binance_db, timeout=5)
            for sym in engine.positions:
                row = conn.execute(
                    "SELECT high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 1",
                    (sym,)
                ).fetchone()
                if row:
                    prices[sym] = {'high': row[0], 'low': row[1], 'close': row[2]}
            conn.close()
        except Exception as e:
            print(f"  [PriceFeed] Error reading market_universe_4m.db: {e}")

    return prices


def _get_prev_closes(symbols, db_path=None):
    """从 market_universe_4m.db 获取昨日收盘价 (用于 AntiTrap 跳空判定)"""
    prev_closes = {}
    try:
        data_dir = db_path or os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data')
        binance_db = os.path.join(data_dir, 'market_universe_4m.db')
        conn = sqlite3.connect(binance_db, timeout=5)
        for sym in symbols:
            row = conn.execute(
                "SELECT close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 2",
                (sym,)
            ).fetchall()
            if len(row) >= 2:
                prev_closes[sym] = row[-2][0]  # 倒数第二根 = 上一根已闭合 bar
        conn.close()
    except Exception as e:
        print(f"  [PrevClose] Error: {e}")
    return prev_closes


def main():
    parser = argparse.ArgumentParser(description="XNLH 5D Swing Engine v3.0")
    parser.add_argument('--mode', choices=['shadow', 'real'], default='shadow',
                        help="Execution mode (default: shadow, 7-10 day validation)")
    parser.add_argument('--capital', type=float, default=None,
                        help="Initial portfolio capital (default: shadow=10000, real=525)")
    parser.add_argument('--poll-interval', type=int, default=60,
                        help="Polling interval in seconds (default: 60)")
    args = parser.parse_args()

    # 默认资金
    if args.capital is None:
        args.capital = 10000.0 if args.mode == 'shadow' else 525.0

    # =================================================================
    # 铁律 2: UTC 时区校验
    # =================================================================
    now_utc = datetime.now(timezone.utc)
    print("=" * 100)
    print(f"  XNLH 5D SWING ENGINE v3.0 STARTUP")
    print(f"  Mode: {args.mode.upper()}  |  Capital: ${args.capital:,.2f}  |  UTC: {now_utc.isoformat()}")
    print("=" * 100)
    print(f"  [1] Process Lock:        ACQUIRED (single-instance guaranteed)")
    print(f"  [2] Timezone:            UTC enforced (no local offset leakage)")
    print(f"  [3] Position Sizing:     Aggressive Stepped (40/30/20, 5 Slots Full Sizing)")
    print(f"  [4] Execution Filter:    Anti-Trap 3-Tier Gap + 15M VWAP Confirmation")
    print(f"  [5] MAE/MFE Tracking:    Full lifecycle excursion recording")
    print(f"  [6] Trailing SL:         3.5% from peak (core profit lock)")
    print(f"  [7] Fixed SL:            5.0% from entry (hard stop backstop)")
    print(f"  [8] Time Exit:           5 trading days (hard exit)")
    print(f"  [9] Universe Selector:   {'AVAILABLE' if HAS_SELECTOR else 'SKIP (DB not found)'}")
    print(f" [10] Exchange Adapter:    {'AVAILABLE' if HAS_EXCHANGE else 'SKIP (no ccxt)'}")
    print("=" * 100)

    # =================================================================
    # 初始化管道引擎
    # =================================================================
    engine = ShadowPipelineEngine(
        db_path=None,  # 默认 trading_log.db
        taxonomy_path=os.path.join(cur_dir, 'data', 'expanded_100_taxonomy.json'),
        initial_capital=args.capital,
        mode=args.mode
    )

    # 实盘模式初始化交易所适配器
    exchange = None
    if args.mode == 'real' and HAS_EXCHANGE:
        try:
            exchange = ExchangeAdapter(testnet=False)
            print(f"  [Exchange] Initialized (Binance Futures, LIVE)")
        except Exception as e:
            print(f"  [Exchange] FAILED: {e} — falling back to DB price feed")

    # 打印当前状态
    summary = engine.get_portfolio_summary()
    print(f"\n  Current State:")
    print(f"    NAV:           ${summary['total_nav']:,.2f}")
    print(f"    Cash:          ${summary['cash']:,.2f}")
    print(f"    Active Pos:    {summary['active_positions']}")
    print(f"    Consec. Losses: {summary['consecutive_losses']}")
    print(f"    Kill Switch:   {'ACTIVE' if summary['kill_switch'] else 'OFF'}")

    if summary['positions']:
        print(f"\n    Open Positions:")
        for sym, pos in summary['positions'].items():
            print(f"      {sym}: Entry ${pos['entry_price']:.2f} | Peak ${pos['highest_price']:.2f} | "
                  f"MFE {pos['mfe_pct']:+.2f}% | MAE {pos['mae_pct']:+.2f}% | Days: {pos['hold_days']}")
    else:
        print(f"\n    No active positions.")

    print(f"\n  [Engine Ready] Entering polling loop (interval={args.poll_interval}s, Ctrl+C to stop)...")
    print("=" * 100)

    # =================================================================
    # 主循环
    # =================================================================
    # P0-3 修复: last_eod_date 守卫, 确保每日只递增一次 hold_days
    last_eod_date = None
    # 选股守卫: 每天只选一次
    last_selection_date = None

    try:
        while True:
            now = datetime.now(timezone.utc)
            hour_utc = now.hour
            date_str = now.strftime('%Y-%m-%d')
            ts_str = now.isoformat()

            # 熔断检查
            if engine.check_kill_switch():
                print(f"\n  [{ts_str}] KILL SWITCH ACTIVE — pausing all trading. Use reset to continue.")
                time.sleep(args.poll_interval)
                continue

            # ── 非美股时段: 仍检查止损 (gap 风险) ──
            if hour_utc < 13 or hour_utc >= 21:
                if engine.positions:
                    # 尝试获取最新价格 (shadow 从 DB, real 从交易所)
                    cur_prices = _get_current_prices(engine, exchange)
                    if cur_prices:
                        engine.update_intraday_prices(cur_prices, ts_str)
                        # 检查是否有持仓被平仓
                        new_summary = engine.get_portfolio_summary()
                        if new_summary['active_positions'] < summary['active_positions']:
                            print(f"  [{ts_str}] Position closed outside market hours. Active: {new_summary['active_positions']}")
                            summary = new_summary
                time.sleep(args.poll_interval)
                continue

            # ── 美股时段 (13:00-21:00 UTC) ──
            print(f"\n  [{ts_str}] Market session active (UTC hour={hour_utc})")

            # 1. 盘前选股 + 开仓 (13:00 UTC, 每天只执行一次)
            if hour_utc == 13 and HAS_SELECTOR and last_selection_date != date_str:
                last_selection_date = date_str
                current_summary = engine.get_portfolio_summary()
                if current_summary['active_positions'] < engine.MAX_POSITIONS:
                    try:
                        selector = UniverseSelector()
                        today = now.date()
                        # P0-2 修复: sizing_mode='aggressive_stepped' (不是 'stepped')
                        result = selector.select_for_date(today, top_k_stocks=3, sizing_mode='aggressive_stepped')
                        if result.get('picks'):
                            picks = result['picks']
                            print(f"  [Selection] {len(picks)} candidates: {[p['symbol'] for p in picks]}")

                            # 获取昨日收盘价 (AntiTrap 跳空判定需要)
                            pick_syms = [p['symbol'] for p in picks]
                            prev_closes = _get_prev_closes(pick_syms)

                            # 获取开盘价 (shadow 从 DB, real 从交易所)
                            open_quotes = {}
                            for sym in pick_syms:
                                if sym in prev_closes and prev_closes[sym] > 0:
                                    if engine.mode == 'real' and exchange:
                                        p = exchange.get_price(sym)
                                        if p and p > 0:
                                            open_quotes[sym] = p
                                    else:
                                        # shadow: 用最新 1H bar 的 open 作为开盘价
                                        try:
                                            data_dir = os.environ.get('XNLH_DATA_DIR', '/opt/xnlh/data')
                                            binance_db = os.path.join(data_dir, 'market_universe_4m.db')
                                            conn = sqlite3.connect(binance_db, timeout=5)
                                            row = conn.execute(
                                                "SELECT open FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 1",
                                                (sym,)
                                            ).fetchone()
                                            conn.close()
                                            if row and row[0] > 0:
                                                open_quotes[sym] = row[0]
                                        except Exception:
                                            pass

                            # 为每个 pick 补充 prev_close
                            for p in picks:
                                p['prev_close'] = prev_closes.get(p['symbol'], 0.0)

                            # 执行入场
                            if open_quotes:
                                engine.execute_premarket_signals(picks, open_quotes, cur_utc_str=ts_str)
                                summary = engine.get_portfolio_summary()
                                print(f"  [Entry] Active positions: {summary['active_positions']}/{engine.MAX_POSITIONS} | Cash: ${summary['cash']:,.2f}")
                    except Exception as e:
                        print(f"  [Selection] Error: {e}")

            # 2. 盘中更新持仓极值 + 止损检查 (每轮循环)
            if engine.positions:
                cur_prices = _get_current_prices(engine, exchange)
                if cur_prices:
                    engine.update_intraday_prices(cur_prices, ts_str)
                    new_summary = engine.get_portfolio_summary()
                    if new_summary['active_positions'] != summary['active_positions']:
                        print(f"  [{ts_str}] Position update. Active: {new_summary['active_positions']} | NAV: ${new_summary['total_nav']:,.2f}")
                        summary = new_summary

            # 3. 日终快照 (20:00 UTC, 每天只执行一次)
            if hour_utc == 20 and last_eod_date != date_str:
                last_eod_date = date_str
                engine.save_daily_nav(date_str)
                engine.increment_hold_days()
                summary = engine.get_portfolio_summary()
                print(f"  [EOD] Daily NAV saved: ${summary['total_nav']:,.2f} | Hold days incremented | Active: {summary['active_positions']}")

            time.sleep(args.poll_interval)

    except KeyboardInterrupt:
        print(f"\n  [Shutdown] Graceful stop. State persisted to DB.")
        conn = sqlite3.connect(engine.db_path, timeout=30)
        cursor = conn.cursor()
        engine._save_state_internal(cursor)
        conn.commit()
        conn.close()
        print(f"  [Shutdown] Complete. Final NAV: ${engine.get_portfolio_summary()['total_nav']:,.2f}")


if __name__ == '__main__':
    main()
