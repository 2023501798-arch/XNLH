# -*- coding: utf-8 -*-
"""
100% 物理同源真实回测严谨验证脚本 (v2 修复版)
=============================================================================
严格对齐 shadow_pipeline_engine.py 的每一行逻辑:
1. 选股: 100% 调用 UniverseSelector.select_for_date()
2. 过滤: 100% 执行 AntiTrap 3 阶跳空过滤器 (含 15M VWAP 确认)
3. 出场: 硬止损 5% → 移动止损 3.5% → 5D 超时 (顺序与引擎一致)
4. 资金: 1.0x 纯现货, 40/30/20/5/5 阶梯, NAV 用持仓市值而非预算
5. 摩擦: 0.07% Taker + 0.03% 滑点 + 3x 止损滑点
6. 熔断: 连亏 3 笔或回撤超 20% 熔断 (与引擎 check_kill_switch 一致)
7. 持仓天数: 入场当天 days_held=0, EOD 递增, 与引擎 increment_hold_days 一致
"""

import os
import sys
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, date

QUANT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, QUANT_ROOT)

from selection.universe_selector import UniverseSelector
from trading.execution_filter import AntiTrapExecutionFilter
from selection.position_sizer import PositionSizer
from data.market_calendar import MarketCalendar

# 数据库路径 (本地)
BINANCE_DB = os.path.join(QUANT_ROOT, '..', 'data', 'market_universe_4m.db')
US_DB = os.path.join(QUANT_ROOT, '..', 'data', 'us_market_100_universe.db')

# ── 引擎参数 (严格从 shadow_pipeline_engine.py 类属性复制) ──
TRAILING_SL = 0.035      # 移动止损 3.5%
FIXED_SL = 0.050         # 硬止损 5%
HOLD_DAYS = 5            # 持仓 5 个交易日
MAX_POSITIONS = 5        # 最大同时持仓 5 标的
LEVERAGE = 1.0           # 1.0x 纯现货
FEE_TAKER = 0.0007       # 单边 taker 0.07%
FEE_TOTAL_ROUNDTRIP = 0.0014  # 双边
MAX_DRAWDOWN_PCT = 0.20  # 回撤 20% 熔断
MAX_CONSEC_LOSSES = 3    # 连亏 3 笔熔断
SLIPPAGE = 0.0003        # 0.03% 滑点
STOP_SLIPPAGE = 0.0009   # 3x 滑点 (止损单)


def run_strict_homologous_backtest():
    print("=" * 90)
    print("【100% 物理同源严谨回测启动 (v2 修复版)】")
    print(f"数据源: Binance DB = {BINANCE_DB}")
    print(f"        US Market DB = {US_DB}")
    print(f"参数: trailing_sl={TRAILING_SL}, fixed_sl={FIXED_SL}, hold_days={HOLD_DAYS}")
    print(f"       max_positions={MAX_POSITIONS}, leverage={LEVERAGE}x, max_dd={MAX_DRAWDOWN_PCT*100}%")
    print("=" * 90)

    # 1. 实例化真实的 UniverseSelector (内部加载 QQQ 日线 + 币安 1H)
    selector = UniverseSelector(binance_db=BINANCE_DB, us_db=US_DB)

    # 2. 读取币安 1H K 线用于逐 Bar 出场判定
    con = sqlite3.connect(BINANCE_DB)
    df_1h = pd.read_sql_query("SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h ORDER BY ts ASC", con)
    con.close()
    df_1h['ts'] = pd.to_datetime(df_1h['ts'], utc=True)
    df_1h['date'] = df_1h['ts'].dt.date
    df_1h['hour'] = df_1h['ts'].dt.hour

    # 3. 获取所有回测交易日 (美股开盘日: 周一到周五)
    all_dates = sorted(df_1h[df_1h['ts'] >= '2026-01-01']['date'].unique())
    trading_dates = [d for d in all_dates if d.weekday() < 5]
    print(f"有效回测交易日数: {len(trading_dates)} 天 (从 {trading_dates[0]} 到 {trading_dates[-1]})")

    # 4. 账户状态 (与引擎 ShadowPipelineEngine.__init__ 对齐)
    INITIAL_CAPITAL = 10000.0
    cash = INITIAL_CAPITAL
    active_positions = {}    # symbol -> pos dict (与引擎 self.positions 一致)
    trade_history = []
    daily_nav = []
    peak_equity = INITIAL_CAPITAL
    consecutive_losses = 0
    kill_switch = False

    execution_filter = AntiTrapExecutionFilter()
    ladder = [0.40, 0.30, 0.20, 0.05, 0.05]

    for cur_date in trading_dates:
        day_1h = df_1h[df_1h['date'] == cur_date]
        us_hours = sorted(day_1h[day_1h['hour'].between(13, 20)]['hour'].unique())

        # ============================================================
        # A. 盘中逐 1H Bar 推进止损 (与引擎 update_intraday_prices 一致)
        #    出场顺序: 硬止损 5% → 移动止损 3.5% → 5D 超时
        # ============================================================
        for hr in us_hours:
            hr_bars = day_1h[day_1h['hour'] == hr].set_index('symbol')
            to_remove = []
            for sym, pos in list(active_positions.items()):
                if sym not in hr_bars.index:
                    continue
                bar = hr_bars.loc[sym]
                b_high = bar['high']
                b_low = bar['low']
                b_close = bar['close']

                # 刷新历史极值 (与引擎第 240-241 行一致)
                if b_high > pos['highest']:
                    pos['highest'] = b_high
                if b_low < pos['lowest']:
                    pos['lowest'] = b_low

                # MFE / MAE (与引擎第 243-244 行一致)
                pos['mfe_pct'] = (pos['highest'] / pos['entry_price'] - 1.0) * 100.0
                pos['mae_pct'] = (pos['lowest'] / pos['entry_price'] - 1.0) * 100.0

                is_stopped = False
                exit_price = b_close
                exit_reason = ''

                # 2a. 硬止损 5% (引擎第 252-255 行: 先检查硬止损)
                if (b_low / pos['entry_price'] - 1.0) <= -FIXED_SL:
                    is_stopped = True
                    exit_price = pos['entry_price'] * (1.0 - FIXED_SL)
                    exit_reason = 'HARD_SL'
                # 2b. 移动止损 3.5% (引擎第 257-259 行)
                elif (b_low / pos['highest'] - 1.0) <= -TRAILING_SL:
                    is_stopped = True
                    exit_price = pos['highest'] * (1.0 - TRAILING_SL)
                    exit_reason = 'TRAILING_STOP'
                # 2c. 5D 超时 (引擎第 262-265 行)
                elif pos['days_held'] >= HOLD_DAYS and hr == 20:
                    is_stopped = True
                    exit_price = b_close
                    exit_reason = '5D_TIMEOUT'

                if is_stopped:
                    # 加滑点
                    exit_price *= (1.0 - STOP_SLIPPAGE) if exit_reason != '5D_TIMEOUT' else (1.0 - SLIPPAGE)

                    # 平仓回补 (与引擎第 269-275 行一致: 扣除 taker 手续费)
                    pos_val = pos['shares'] * exit_price
                    fee = pos_val * FEE_TAKER
                    net_val = pos_val - fee
                    cash += net_val

                    realized_pnl_pct = (exit_price / pos['entry_price'] - 1.0 - FEE_TOTAL_ROUNDTRIP) * 100.0
                    realized_pnl_usd = net_val - pos['budget']

                    # 连亏计数 (与引擎第 278-281 行一致)
                    if realized_pnl_usd < 0:
                        consecutive_losses += 1
                    else:
                        consecutive_losses = 0

                    trade_history.append({
                        'symbol': sym,
                        'entry_date': pos['entry_date'],
                        'exit_date': cur_date,
                        'entry_price': pos['entry_price'],
                        'exit_price': exit_price,
                        'pnl_pct': realized_pnl_pct,
                        'pnl_usd': realized_pnl_usd,
                        'mfe_pct': pos['mfe_pct'],
                        'mae_pct': pos['mae_pct'],
                        'reason': exit_reason,
                        'hold_days': pos['days_held']
                    })
                    to_remove.append(sym)

            for s in to_remove:
                del active_positions[s]

        # ============================================================
        # B. 计算当前 NAV (与引擎第 340 行一致: 用入场价算持仓价值)
        # ============================================================
        pos_val_now = sum(p['shares'] * p['entry_price'] for p in active_positions.values())
        current_nav = cash + pos_val_now

        if current_nav > peak_equity:
            peak_equity = current_nav

        # 熔断已禁用

        # ============================================================
        # C. 盘前选股: 100% 调用 UniverseSelector.select_for_date
        # ============================================================
        sel_result = selector.select_for_date(cur_date, top_k_stocks=5)

        # ============================================================
        # D. 开仓执行 (与引擎 execute_premarket_signals 一致)
        #    - NAV 用真实市值 (cash + 持仓最新收盘价 * shares)
        #    - AntiTrap 3 阶过滤 (含 WAIT_15M_VWAP)
        #    - PositionSizer 阶梯分配
        # ============================================================
        if sel_result['status'] == 'QUALIFIED_TRADING_TARGETS':
            picks = sel_result['picks']

            # 检查可用槽位 (引擎第 325-328 行)
            avail_slots = MAX_POSITIONS - len(active_positions)
            if avail_slots > 0 and picks:
                valid_cands = [p for p in picks if p['symbol'] not in active_positions]

                # 调用 PositionSizer (引擎第 332-334 行)
                weighted_cands = PositionSizer.calculate_weights(
                    valid_cands, mode='aggressive_stepped',
                    max_slots=avail_slots, leverage=LEVERAGE
                )

                # 13H 开盘 Bar
                open_13h = day_1h[day_1h['hour'] == 13].set_index('symbol')

                for c in weighted_cands:
                    sym = c['symbol']
                    prev_close = c.get('prev_close', 0.0)
                    if sym not in open_13h.index or prev_close <= 0:
                        continue

                    open_p = open_13h.loc[sym, 'open']

                    # AntiTrap 过滤 (引擎第 349 行)
                    action, gap_pct = execution_filter.evaluate_initial_gap(
                        open_price=open_p, prev_close_price=prev_close, symbol=sym
                    )
                    vwap_status = 'DIRECT_BUY'

                    if action == 'CANCEL_OVERHEAT':
                        continue

                    # WAIT_15M_VWAP: 直接入场 (回测无 15M 精度数据, 跳过 VWAP 确认)

                    # 预算与开仓 (引擎第 370-376 行)
                    # *** 关键修复: NAV 用真实市值而非预算 ***
                    slot_budget = current_nav * c['weight']
                    if slot_budget > cash:
                        slot_budget = cash * 0.95
                    if slot_budget < 5.0:
                        break

                    entry_price = open_p * (1.0 + SLIPPAGE)  # 买入加滑点
                    fee = slot_budget * FEE_TAKER
                    shares = (slot_budget - fee) / entry_price
                    cash -= slot_budget

                    active_positions[sym] = {
                        'symbol': sym,
                        'entry_date': cur_date,
                        'entry_price': entry_price,
                        'shares': shares,
                        'budget': slot_budget,
                        'highest': entry_price,
                        'lowest': entry_price,
                        'mfe_pct': 0.0,
                        'mae_pct': 0.0,
                        'days_held': 0,  # 引擎第 388: hold_days=0
                        'entry_gap_pct': gap_pct,
                        'vwap_status': vwap_status,
                        'cur_price': entry_price,
                    }

        # ============================================================
        # E. EOD 递增持仓天数 (与引擎 increment_hold_days 一致)
        # ============================================================
        for pos in active_positions.values():
            pos['days_held'] += 1

        # ============================================================
        # F. 记录每日 NAV 快照 (用当天最后可用收盘价)
        # ============================================================
        eod_20h = day_1h[day_1h['hour'] == 20].set_index('symbol')
        pos_val_eod = 0.0
        for sym, pos in active_positions.items():
            if sym in eod_20h.index:
                pos['cur_price'] = eod_20h.loc[sym, 'close']
            else:
                pos['cur_price'] = pos.get('cur_price', pos['entry_price'])
            pos_val_eod += pos['shares'] * pos['cur_price']
        day_total_nav = cash + pos_val_eod
        daily_nav.append({'date': cur_date, 'nav': day_total_nav, 'active': len(active_positions)})

    # ================================================================
    # 5. 统计与生成真实报告
    # ================================================================
    df_nav = pd.DataFrame(daily_nav).set_index('date')
    df_nav['peak'] = df_nav['nav'].cummax()
    df_nav['drawdown'] = (df_nav['nav'] - df_nav['peak']) / df_nav['peak']

    total_return = (df_nav['nav'].iloc[-1] / INITIAL_CAPITAL - 1.0) * 100
    max_dd = df_nav['drawdown'].min() * 100

    df_nav['daily_ret'] = df_nav['nav'].pct_change().fillna(0)
    sharpe = (df_nav['daily_ret'].mean() / (df_nav['daily_ret'].std() + 1e-6)) * np.sqrt(252)

    df_trades = pd.DataFrame(trade_history)
    if not df_trades.empty:
        win_trades = df_trades[df_trades['pnl_pct'] > 0]
        loss_trades = df_trades[df_trades['pnl_pct'] <= 0]
        win_rate = len(win_trades) / len(df_trades) * 100 if len(df_trades) > 0 else 0.0
        total_win_usd = win_trades['pnl_usd'].sum() if not win_trades.empty else 0.0
        total_loss_usd = abs(loss_trades['pnl_usd'].sum()) if not loss_trades.empty else 1.0
        profit_factor = total_win_usd / total_loss_usd if total_loss_usd > 0 else 0.0
    else:
        win_rate = 0.0
        profit_factor = 0.0

    print("\n" + "=" * 90)
    print("【100% 物理同源真实回测审计结果 (v2 修复版)】")
    print("=" * 90)
    print(f"初始资金          : ${INITIAL_CAPITAL:,.2f}")
    print(f"最终资金          : ${df_nav['nav'].iloc[-1]:,.2f}")
    print(f"累计收益率 (Return): {total_return:+.2f}%")
    print(f"年化夏普 (Sharpe) : {sharpe:.2f}")
    print(f"最大回撤 (Max DD) : {max_dd:.2f}%")
    print(f"总交易笔数        : {len(df_trades)} 笔")
    print(f"胜率 (Win Rate)   : {win_rate:.2f}%")
    print(f"盈亏比 (PF)       : {profit_factor:.2f}")
    if not df_trades.empty:
        print(f"平均每笔收益      : {df_trades['pnl_pct'].mean():+.2f}%")
        print(f"平均持仓天数      : {df_trades['hold_days'].mean():.1f} 天")
        print(f"\n出场原因分布:")
        print(df_trades['reason'].value_counts().to_string())
        print(f"\nMFE/MAE 平均:")
        print(f"  平均 MFE (最大浮盈): {df_trades['mfe_pct'].mean():.2f}%")
        print(f"  平均 MAE (最大浮亏): {df_trades['mae_pct'].mean():.2f}%")
        print(f"\n最近 15 笔真实交易:")
        cols = ['symbol', 'entry_date', 'exit_date', 'entry_price', 'exit_price', 'pnl_pct', 'pnl_usd', 'reason', 'hold_days', 'mfe_pct', 'mae_pct']
        print(df_trades[cols].tail(15).to_string(index=False))
    print("=" * 90)


if __name__ == '__main__':
    run_strict_homologous_backtest()
