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
