"""
Daily Report System
===================
Generate daily trading reports with all metrics.
"""
import sqlite3
import json
from datetime import datetime, timedelta
from typing import Dict, Any, Optional
from dataclasses import dataclass
from trading.db import get_connection


@dataclass
class DailyMetrics:
    """Daily trading metrics."""
    date: str
    equity: float
    pnl: float
    pnl_pct: float
    trades: int
    wins: int
    losses: int
    win_rate: float
    profit_factor: float
    avg_hold_hours: float
    exposure_pct: float
    max_drawdown: float
    ic_values: Dict[str, float]
    health_score: float


class DailyReportGenerator:
    """Generate daily trading reports."""

    def __init__(self, db_path: str = None):
        self.db_name = "trading_log.db"
        self._init_db()

    def _init_db(self):
        """Initialize daily report table."""
        with get_connection(self.db_name) as conn:
            conn.execute('''CREATE TABLE IF NOT EXISTS daily_reports (
                date TEXT PRIMARY KEY,
                report TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )''')

    def generate_report(self, date: str = None) -> DailyMetrics:
        """Generate report for a specific date."""
        if date is None:
            date = datetime.now().strftime('%Y-%m-%d')

        with get_connection(self.db_name) as conn:
            conn.row_factory = sqlite3.Row

            # Get equity
            equity_row = conn.execute(
                'SELECT equity FROM equity ORDER BY rowid DESC LIMIT 1'
            ).fetchone()
            equity = equity_row['equity'] if equity_row else 0

            # Get trades for the day
            trades = conn.execute('''
                SELECT * FROM trades
                WHERE ts LIKE ? OR exit_time LIKE ?
                ORDER BY ts
            ''', (f'{date}%', f'{date}%')).fetchall()

        # Calculate metrics
        total_trades = len(trades)
        wins = sum(1 for t in trades if t['pnl'] > 0)
        losses = sum(1 for t in trades if t['pnl'] <= 0)
        win_rate = wins / total_trades if total_trades > 0 else 0

        total_pnl = sum(t['pnl'] for t in trades)
        total_win = sum(t['pnl'] for t in trades if t['pnl'] > 0)
        total_loss = abs(sum(t['pnl'] for t in trades if t['pnl'] <= 0))
        profit_factor = total_win / total_loss if total_loss > 0 else float('inf')

        # Calculate average hold time
        hold_hours = []
        for t in trades:
            if t['entry_time'] and t['exit_time']:
                try:
                    entry = datetime.fromisoformat(t['entry_time'])
                    exit = datetime.fromisoformat(t['exit_time'])
                    hold_hours.append((exit - entry).total_seconds() / 3600)
                except Exception:
                    pass
        avg_hold = sum(hold_hours) / len(hold_hours) if hold_hours else 0

        # Calculate exposure (simplified)
        exposure_pct = min(total_trades * 0.33, 1.0)  # Rough estimate

        # Get max drawdown
        max_dd = 0.0  # Placeholder or actual calculation if equity table is queried

        # Create metrics
        metrics = DailyMetrics(
            date=date,
            equity=equity,
            pnl=total_pnl,
            pnl_pct=total_pnl / equity if equity > 0 else 0,
            trades=total_trades,
            wins=wins,
            losses=losses,
            win_rate=win_rate,
            profit_factor=profit_factor,
            avg_hold_hours=avg_hold,
            exposure_pct=exposure_pct,
            max_drawdown=max_dd,
            ic_values={},  # Will be filled by caller
            health_score=0,  # Will be filled by caller
        )

        # Save to database
        with get_connection(self.db_name) as conn:
            conn.execute(
                'INSERT OR REPLACE INTO daily_reports (date, report) VALUES (?, ?)',
                (date, json.dumps(metrics.__dict__))
            )

        return metrics

    def format_report(self, metrics: DailyMetrics) -> str:
        """Format report as Telegram message."""
        msg = f"""📊 <b>每日报告</b>
日期: {metrics.date}

💰 权益: {metrics.equity:.2f} USDT
📈 当日盈亏: {metrics.pnl:+.2f} USDT ({metrics.pnl_pct:+.2%})

📊 交易统计:
  交易数: {metrics.trades}
  胜: {metrics.wins} | 负: {metrics.losses}
  胜率: {metrics.win_rate:.1%}
  利润因子: {metrics.profit_factor:.2f}
  平均持仓: {metrics.avg_hold_hours:.1f}h

📉 风险:
  最大回撤: {metrics.max_drawdown:.2%}
  曝光度: {metrics.exposure_pct:.1%}

🏥 健康分数: {metrics.health_score:.1f}/100"""

        return msg

    def get_report_history(self, days: int = 7) -> list:
        """Get report history."""
        with get_connection(self.db_name) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                'SELECT * FROM daily_reports ORDER BY date DESC LIMIT ?',
                (days,)
            ).fetchall()

        results = []
        for row in rows:
            report = json.loads(row['report'])
            results.append(DailyMetrics(**report))
        return results


# Global instance
daily_report = DailyReportGenerator()
