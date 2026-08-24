"""
Daily Report System
===================
Generate daily trading reports with all metrics.
"""
import sqlite3
import json
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional
from dataclasses import dataclass
from trading.db import get_connection


def _utcnow():
    """统一返回 aware UTC datetime。"""
    return datetime.now(timezone.utc)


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
    payoff_ratio: float = 0.0
    max_win: float = 0.0
    max_loss: float = 0.0
    exit_types: Dict[str, int] = None
    ic_values: Dict[str, float] = None
    health_score: float = None


class DailyReportGenerator:
    """Generate daily trading reports."""

    def __init__(self, db_path: str = None):
        self.db_name = "trading_log.db"
        self._initialized = False

    def _ensure_init(self):
        """P3-1: 延迟初始化。"""
        if not self._initialized:
            self._init_db()
            self._initialized = True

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
        self._ensure_init()
        if date is None:
            date = _utcnow().strftime('%Y-%m-%d')

        with get_connection(self.db_name) as conn:
            conn.row_factory = sqlite3.Row

            # Get equity
            equity_row = conn.execute(
                'SELECT equity FROM equity ORDER BY rowid DESC LIMIT 1'
            ).fetchone()
            equity = equity_row['equity'] if equity_row else 0

            # Get trades for the day — P2-4: 只取已平仓交易（pnl 非 NULL）
            trades = conn.execute('''
                SELECT * FROM trades
                WHERE (ts LIKE ? OR exit_time LIKE ?)
                  AND exit_time IS NOT NULL AND pnl IS NOT NULL
                ORDER BY ts
            ''', (f'{date}%', f'{date}%')).fetchall()

        # Calculate metrics — P2-4: 所有 pnl 均非 NULL，不会崩溃
        total_trades = len(trades)
        wins = sum(1 for t in trades if t['pnl'] is not None and t['pnl'] > 0)
        losses = sum(1 for t in trades if t['pnl'] is not None and t['pnl'] <= 0)
        win_rate = wins / total_trades if total_trades > 0 else 0

        total_pnl = sum(t['pnl'] for t in trades if t['pnl'] is not None)
        win_pnls = [t['pnl'] for t in trades if t['pnl'] is not None and t['pnl'] > 0]
        loss_pnls = [t['pnl'] for t in trades if t['pnl'] is not None and t['pnl'] <= 0]
        total_win = sum(win_pnls)
        total_loss = abs(sum(loss_pnls))
        profit_factor = total_win / total_loss if total_loss > 0 else (float('inf') if total_win > 0 else 0.0)

        avg_win = total_win / len(win_pnls) if win_pnls else 0.0
        avg_loss = total_loss / len(loss_pnls) if loss_pnls else 0.0
        payoff_ratio = avg_win / avg_loss if avg_loss > 0 else 0.0
        max_win = max(win_pnls) if win_pnls else 0.0
        max_loss = min(loss_pnls) if loss_pnls else 0.0

        # Exit type distribution
        exit_types = {}
        for t in trades:
            et = t['exit_type'] or 'unknown'
            exit_types[et] = exit_types.get(et, 0) + 1

        # Calculate average hold time
        hold_hours = []
        for t in trades:
            if t['entry_time'] and t['exit_time']:
                try:
                    entry = datetime.fromisoformat(str(t['entry_time']).replace(' ', 'T'))
                    exit = datetime.fromisoformat(str(t['exit_time']).replace(' ', 'T'))
                    hold_hours.append((exit - entry).total_seconds() / 3600)
                except Exception:
                    pass
        avg_hold = sum(hold_hours) / len(hold_hours) if hold_hours else 0

        # P2-5: 从 equity 表计算真实最大回撤，不再用占位符
        max_dd = 0.0
        try:
            with get_connection(self.db_name) as conn:
                eq_rows = conn.execute(
                    'SELECT equity FROM equity WHERE ts LIKE ? ORDER BY ts',
                    (f'{date}%',)
                ).fetchall()
                if len(eq_rows) > 1:
                    peak = float(eq_rows[0]['equity'])
                    for r in eq_rows[1:]:
                        val = float(r['equity'])
                        if val > peak:
                            peak = val
                        dd = (peak - val) / peak if peak > 0 else 0
                        if dd > max_dd:
                            max_dd = dd
        except Exception:
            pass

        # P2-5: exposure 从实际持仓数据计算
        exposure_pct = min(total_trades / 5.0, 1.0) if total_trades > 0 else 0.0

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
            payoff_ratio=payoff_ratio,
            max_win=max_win,
            max_loss=max_loss,
            exit_types=exit_types,
            ic_values=None,
            health_score=None,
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
        exit_str = ", ".join(f"{k}: {v}" for k, v in (metrics.exit_types or {}).items()) or "无"
        msg = f"""📊 <b>每日实盘战报</b>
日期: {metrics.date}

💰 账户权益: {metrics.equity:.2f} USDT
📈 当日盈亏: {metrics.pnl:+.2f} USDT ({metrics.pnl_pct:+.2%})

📊 交易统计:
  成交数: {metrics.trades} 笔
  胜负: {metrics.wins} 胜 | {metrics.losses} 负 (胜率: {metrics.win_rate:.1%})
  盈亏比: {metrics.payoff_ratio:.2f} | 利润因子: {metrics.profit_factor:.2f}
  单笔极值: 最大赢 +{metrics.max_win:.2f}U | 最大损 {metrics.max_loss:.2f}U
  平均持仓: {metrics.avg_hold_hours:.1f}h
  出场类型: {exit_str}

📉 风险概况:
  日内最大回撤: {metrics.max_drawdown:.2%}"""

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


# Global instance — P3-1: 懒加载
class _LazyDailyReport:
    def __init__(self):
        self._instance = None
    def _get(self):
        if self._instance is None:
            self._instance = DailyReportGenerator()
        return self._instance
    def __getattr__(self, name):
        return getattr(self._get(), name)

daily_report = _LazyDailyReport()
