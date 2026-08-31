"""
Alpha Health Center — 核心监控
==================================
1. Data Freshness Monitor
2. Signal Frequency Monitor
3. Backtest vs Shadow Drift
4. Rolling IC / Alpha Health
5. Daily Report + Health Score
6. Position Monitor (仓位监控)
7. Order Execution Monitor (订单执行监控)
"""
import os
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
from trading.db import get_connection
from trading.strategy_config import UNIVERSE


class AlphaHealthCenter:
    """
    Alpha Health Center — 监控系统健康状态。
    """

    def __init__(self, db_path=None):
        self.db_name_alpha = "alpha_os.db"
        self.db_name_trading = "trading_log.db"

    # ============================================================
    # Monitor 1: Data Freshness
    # ============================================================

    def check_data_freshness(self, max_delay_minutes=90) -> Dict:
        """检查 OHLCV 数据是否最新。dual_mode_1h 只需要 1H K线, 不依赖 OI。
        实时通道每 5min 刷新, 最新行为 forming bar (最长 60min) + 周期间隔 → 阈值 90min。"""
        results = {}

        now_utc = datetime.now(timezone.utc)

        with get_connection(self.db_name_alpha) as conn:
            for table, symbol_col, ts_col in [
                ('ohlcv_1h', 'symbol', 'ts'),
            ]:
                try:
                    for sym in UNIVERSE:
                        row = conn.execute(
                            f'SELECT MAX({ts_col}) FROM {table} WHERE {symbol_col}=?',
                            (sym,)
                        ).fetchone()
                        if row and row[0]:
                            latest = datetime.fromisoformat(row[0])
                            if latest.tzinfo is None:
                                latest = latest.replace(tzinfo=timezone.utc)
                            delay = (now_utc - latest).total_seconds() / 60
                            status = 'OK' if delay <= max_delay_minutes else 'STALE'
                            results[f'{table}_{sym}'] = {
                                'latest': row[0],
                                'delay_minutes': round(delay, 1),
                                'status': status,
                            }
                except Exception as e:
                    results[table] = {'error': str(e), 'status': 'STALE'}

        stale_count = sum(1 for v in results.values() if v.get('status') == 'STALE')
        error_count = sum(1 for v in results.values() if 'error' in v)
        overall = 'OK' if stale_count == 0 and error_count == 0 else 'WARNING'

        return {
            'overall': overall,
            'stale_count': stale_count,
            'details': results,
        }

    # ============================================================
    # Monitor 2: Signal Frequency
    # ============================================================

    def check_signal_frequency(self, expected_daily=2, tolerance=1.0) -> Dict:
        """检查信号频率是否异常。只统计非FLAT信号。适用于 dual_mode_1h（每标的每日最多1笔信号）。"""
        # Get today's non-FLAT signals
        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
        
        with get_connection(self.db_name_trading) as conn:
            rows = conn.execute(
                "SELECT symbol, COUNT(*) as cnt FROM signals WHERE ts LIKE ? AND direction != 'FLAT' GROUP BY symbol",
                (f'{today}%',)
            ).fetchall()

        # Count by symbol
        symbol_counts = {}
        for sym, cnt in rows:
            symbol_counts[sym] = cnt

        # Check each symbol
        results = {}
        for sym in UNIVERSE:
            count = symbol_counts.get(sym, 0)

            # dual_mode_1h: 每标的每日最多 1 笔 (日桶去重)。
            # 0 笔 = 当日无形态, 正常; >1 笔 = 去重失效, 异常。
            if count > 1:
                status = 'HIGH'
            else:
                status = 'OK'

            results[sym] = {
                'count': count,
                'expected_max': 1,
                'status': status,
            }

        # Overall status
        abnormal = sum(1 for v in results.values() if v['status'] != 'OK')
        overall = 'OK' if abnormal == 0 else 'WARNING'

        return {
            'overall': overall,
            'abnormal_count': abnormal,
            'details': results,
        }

    # ============================================================
    # Monitor 3: Rolling IC / Alpha Health
    # ============================================================

    def check_alpha_health(self, ic_threshold=0.10) -> Dict:
        """检查 Alpha 健康状态。
        
        V2.0: dual_mode_1h 不依赖 OI IC, 改为基于胜率和信号频率评估健康度。
        """
        results = {}

        with get_connection(self.db_name_trading) as conn:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS trades (
                    ts TEXT, trade_id TEXT, symbol TEXT,
                    direction TEXT, alpha_name TEXT,
                    entry_price REAL, exit_price REAL,
                    entry_time TEXT, exit_time TEXT,
                    exit_type TEXT, pnl REAL, pnl_pct REAL,
                    fee_total REAL, score REAL, confidence REAL,
                    reason TEXT, signal_period TEXT, funding_paid REAL DEFAULT 0, signal_open_price REAL DEFAULT 0
                )
            ''')
            for sym in UNIVERSE:
                try:
                    # 取最近 30 天交易记录计算胜率
                    cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
                    rows = conn.execute(
                        "SELECT pnl, pnl_pct FROM trades WHERE symbol=? AND ts > ? ORDER BY ts DESC LIMIT 30",
                        (sym, cutoff)
                    ).fetchall()

                    if len(rows) < 5:
                        # 样本不足 ≠ 不健康 — shadow 新账本起步阶段属正常
                        results[sym] = {'error': 'Insufficient trades (<5)', 'health': None, 'status': 'NoData'}
                        continue

                    wins = sum(1 for r in rows if r[0] > 0)
                    win_rate = wins / len(rows)
                    avg_pnl = np.mean([r[1] for r in rows])

                    health = 100
                    if win_rate < 0.40:
                        health -= 40
                    elif win_rate < 0.50:
                        health -= 20

                    if avg_pnl < 0:
                        health -= 20

                    status = 'Healthy' if health >= 70 else 'Warning' if health >= 50 else 'Critical'

                    results[sym] = {
                        'win_rate': round(win_rate, 4),
                        'avg_pnl_pct': round(avg_pnl, 4),
                        'trade_count': len(rows),
                        'health': health,
                        'status': status,
                    }

                except Exception as e:
                    results[sym] = {'error': str(e), 'health': None, 'status': 'Error'}

        # 只对有足量样本的标的取均值; 全部 NoData 时视为健康 (无判决数据 ≠ 异常)
        valid_healths = [v.get('health') for v in results.values()
                         if v.get('health') is not None]
        if valid_healths:
            avg_health = float(np.mean(valid_healths))
            overall = 'Healthy' if avg_health >= 70 else 'Warning' if avg_health >= 50 else 'Critical'
        else:
            avg_health = 100.0
            overall = 'Healthy'

        return {
            'overall': overall,
            'avg_health': round(avg_health, 1),
            'details': results,
        }

    # ============================================================
    # Monitor 4: Signal Distribution
    # ============================================================

    def check_signal_distribution(self) -> Dict:
        """检查信号分布是否异常。正常应接近均值0，标准差1。"""
        with get_connection(self.db_name_trading) as conn:
            # Get recent signals
            rows = conn.execute(
                "SELECT symbol, score FROM signals WHERE direction != 'FLAT' ORDER BY ts DESC LIMIT 100"
            ).fetchall()

        if not rows:
            return {'overall': 'OK', 'message': 'No signals yet'}

        # Group by symbol
        symbol_scores = {}
        for sym, score in rows:
            if sym not in symbol_scores:
                symbol_scores[sym] = []
            symbol_scores[sym].append(score)

        results = {}
        for sym, scores in symbol_scores.items():
            scores = np.array(scores)
            mean = np.mean(scores)
            std = np.std(scores)

            # Check if distribution is abnormal
            if abs(mean) > 0.5:
                status = 'ABNORMAL_MEAN'
            elif std < 0.1:
                status = 'LOW_VOLATILITY'
            elif std > 2.0:
                status = 'HIGH_VOLATILITY'
            else:
                status = 'OK'

            results[sym] = {
                'mean': round(mean, 4),
                'std': round(std, 4),
                'count': len(scores),
                'status': status,
            }

        # Overall status
        abnormal = sum(1 for v in results.values() if v['status'] != 'OK')
        overall = 'OK' if abnormal == 0 else 'WARNING'

        return {
            'overall': overall,
            'abnormal_count': abnormal,
            'details': results,
        }

    # ============================================================
    # Monitor 5: System Health Score
    # ============================================================

    def get_system_health(self) -> Dict:
        """计算系统整体健康分数。"""
        # Data freshness
        data_health = self.check_data_freshness()
        data_score = 100 if data_health['overall'] == 'OK' else 50

        # Alpha health
        alpha_health = self.check_alpha_health()
        alpha_score = alpha_health['avg_health']

        # Signal frequency
        freq_health = self.check_signal_frequency()
        freq_score = 100 if freq_health['overall'] == 'OK' else 60

        # Signal distribution
        dist_health = self.check_signal_distribution()
        dist_score = 100 if dist_health['overall'] == 'OK' else 70

        # Overall
        overall_score = (data_score + alpha_score + freq_score + dist_score) / 4
        status = 'Healthy' if overall_score >= 80 else 'Warning' if overall_score >= 60 else 'Critical'

        return {
            'overall_score': round(overall_score, 1),
            'status': status,
            'components': {
                'data': data_score,
                'alpha': round(alpha_score, 1),
                'signal_frequency': freq_score,
                'signal_distribution': dist_score,
            },
            'details': {
                'data': data_health,
                'alpha': alpha_health,
                'frequency': freq_health,
                'distribution': dist_health,
            },
        }

    # ============================================================
    # Monitor 6: Position Monitor (仓位监控)
    # ============================================================

    def check_positions(self) -> Dict:
        """检查当前仓位状态，计算浮动盈亏。"""
        with get_connection(self.db_name_trading) as conn_trading:
            # Get current positions
            positions = conn_trading.execute(
                "SELECT symbol, side, quantity, entry_price, entry_time FROM shadow_positions WHERE quantity > 0"
            ).fetchall()

            if not positions:
                return {
                    'overall': 'OK',
                    'position_count': 0,
                    'total_pnl': 0,
                    'details': {},
                }

            # Get current prices
            prices = {}
            with get_connection(self.db_name_alpha) as conn_alpha:
                for sym in UNIVERSE:
                    row = conn_alpha.execute(
                        "SELECT close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 1", (sym,)
                    ).fetchone()
                    if row:
                        prices[sym] = row[0]

        # Calculate PnL for each position
        details = {}
        total_pnl = 0
        total_value = 0

        for sym, side, qty, entry_price, entry_time in positions:
            current_price = prices.get(sym, 0)
            if current_price == 0:
                details[sym] = {'error': 'No price data'}
                continue

            # Calculate PnL
            if side == 'long':
                pnl = (current_price - entry_price) * qty
                pnl_pct = (current_price / entry_price - 1) * 100
            else:
                pnl = (entry_price - current_price) * qty
                pnl_pct = (1 - current_price / entry_price) * 100

            entry_value = entry_price * qty
            current_value = current_price * qty

            details[sym] = {
                'side': side,
                'quantity': qty,
                'entry_price': entry_price,
                'current_price': current_price,
                'entry_value': round(entry_value, 2),
                'current_value': round(current_value, 2),
                'pnl': round(pnl, 2),
                'pnl_pct': round(pnl_pct, 2),
                'entry_time': entry_time,
            }

            total_pnl += pnl
            total_value += current_value

        return {
            'overall': 'OK',
            'position_count': len(positions),
            'total_pnl': round(total_pnl, 2),
            'total_value': round(total_value, 2),
            'details': details,
        }

    # ============================================================
    # Monitor 7: Order Execution Monitor (订单执行监控)
    # ============================================================

    def check_order_execution(self, max_pending_minutes=5) -> Dict:
        """检查订单执行状态。挂单超过max_pending_minutes分钟未成交则报警。"""
        with get_connection(self.db_name_trading) as conn:
            # Get recent orders
            rows = conn.execute(
                "SELECT ts, order_id, symbol, direction, status, filled_price FROM orders ORDER BY ts DESC LIMIT 20"
            ).fetchall()

        if not rows:
            return {
                'overall': 'OK',
                'order_count': 0,
                'details': {},
            }

        # Check each order
        details = {}
        pending_count = 0
        rejected_count = 0

        for ts, order_id, symbol, direction, status, filled_price in rows:
            order_time = datetime.fromisoformat(ts)
            # P1-8: 确保 order_time 是 timezone-aware (models.py 旧版本可能写入 naive datetime)
            if order_time.tzinfo is None:
                order_time = order_time.replace(tzinfo=timezone.utc)
            delay = (datetime.now(timezone.utc) - order_time).total_seconds() / 60

            if status == 'pending':
                if delay > max_pending_minutes:
                    status = 'TIMEOUT'
                    pending_count += 1
            elif status == 'rejected':
                rejected_count += 1

            details[order_id] = {
                'symbol': symbol,
                'direction': direction,
                'status': status,
                'filled_price': filled_price,
                'delay_minutes': round(delay, 1),
            }

        # Overall status
        if rejected_count > 0:
            overall = 'WARNING'
        elif pending_count > 0:
            overall = 'WARNING'
        else:
            overall = 'OK'

        return {
            'overall': overall,
            'order_count': len(rows),
            'pending_count': pending_count,
            'rejected_count': rejected_count,
            'details': details,
        }

    # ============================================================
    # Daily Report
    # ============================================================

    def generate_daily_report(self) -> str:
        """生成每日报告。"""
        today = datetime.now(timezone.utc).strftime('%Y-%m-%d')

        with get_connection(self.db_name_trading) as conn_trading:
            # Signal count
            signal_count = conn_trading.execute(
                "SELECT COUNT(*) FROM signals WHERE ts LIKE ?", (f'{today}%',)
            ).fetchone()[0]

            # Trade count
            trade_count = conn_trading.execute(
                "SELECT COUNT(*) FROM trades WHERE ts LIKE ?", (f'{today}%',)
            ).fetchone()[0]

            # Win/Loss
            wins = conn_trading.execute(
                "SELECT COUNT(*) FROM trades WHERE ts LIKE ? AND pnl > 0", (f'{today}%',)
            ).fetchone()[0]
            losses = conn_trading.execute(
                "SELECT COUNT(*) FROM trades WHERE ts LIKE ? AND pnl <= 0", (f'{today}%',)
            ).fetchone()[0]

            # Total PnL
            total_pnl = conn_trading.execute(
                "SELECT SUM(pnl) FROM trades WHERE ts LIKE ?", (f'{today}%',)
            ).fetchone()[0] or 0

            # Equity — 空表时账本感知兜底 (shadow_state capital), 不再用魔数 500 伪造
            equity = conn_trading.execute(
                "SELECT equity FROM equity ORDER BY ts DESC LIMIT 1"
            ).fetchone()
            if equity:
                equity_val = equity[0]
            else:
                cap_row = conn_trading.execute(
                    "SELECT value FROM shadow_state WHERE key='capital'"
                ).fetchone()
                try:
                    equity_val = float(cap_row[0]) if cap_row and cap_row[0] else 0.0
                except (ValueError, TypeError):
                    equity_val = 0.0

        # Health score
        health = self.get_system_health()

        # Position status
        positions = self.check_positions()
        pos_lines = []
        for sym, info in positions['details'].items():
            if 'error' not in info:
                pnl_emoji = '🟢' if info['pnl'] >= 0 else '🔴'
                pos_lines.append(f"  {sym}: {info['side'].upper()} {info['pnl']:+.2f} ({info['pnl_pct']:+.2f}%) {pnl_emoji}")

        # Order execution
        orders = self.check_order_execution()

        # Format report
        report = f"""📊 XNLH Daily Report
━━━━━━━━━━━━━━━━━━━━
Date: {today}

Signal: {signal_count}
Trade: {trade_count}
Win: {wins}
Lose: {losses}
PnL: {total_pnl:+.2f} USDT

Equity: {equity_val:.2f} USDT
Health: {health['overall_score']:.0f}/100 ({health['status']})

Data: {health['components']['data']}
Alpha: {health['components']['alpha']}
Signal: {health['components']['signal_frequency']}

━━━ Positions ━━━
Total PnL: {positions['total_pnl']:+.2f} USDT
{chr(10).join(pos_lines) if pos_lines else '  No positions'}

━━━ Orders ━━━
Total: {orders['order_count']}
Pending: {orders['pending_count']}
Rejected: {orders['rejected_count']}
━━━━━━━━━━━━━━━━━━━━"""

        return report
