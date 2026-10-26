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
    profit_factor: Optional[float]
    avg_hold_hours: float
    exposure_pct: Optional[float]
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

        start = datetime.strptime(date, '%Y-%m-%d').replace(tzinfo=timezone.utc)
        end = start + timedelta(days=1)
        bounds = (start.isoformat(), end.isoformat())
        with get_connection(self.db_name) as conn:
            conn.row_factory = sqlite3.Row
            equity_row = conn.execute(
                'SELECT equity FROM equity WHERE julianday(ts) < julianday(?) '
                'ORDER BY julianday(ts) DESC, rowid DESC LIMIT 1', (bounds[1],)
            ).fetchone()
            equity = equity_row['equity'] if equity_row else 0
            baseline = conn.execute(
                'SELECT equity FROM equity WHERE julianday(ts) <= julianday(?) '
                'ORDER BY julianday(ts) DESC, rowid DESC LIMIT 1', (bounds[0],)
            ).fetchone()
            eq_rows = conn.execute(
                'SELECT equity FROM equity WHERE julianday(ts) >= julianday(?) '
                'AND julianday(ts) < julianday(?) ORDER BY julianday(ts), rowid', bounds
            ).fetchall()
            start_equity = baseline['equity'] if baseline else (eq_rows[0]['equity'] if eq_rows else 0)
            # Attribute a realized trade to its exit day, not its ingestion day.
            trades = conn.execute('''
                SELECT * FROM trades
                WHERE julianday(exit_time) >= julianday(?)
                  AND julianday(exit_time) < julianday(?) AND pnl IS NOT NULL
                ORDER BY julianday(exit_time)
            ''', bounds).fetchall()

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
        profit_factor = total_win / total_loss if total_loss > 0 else (None if total_win > 0 else 0.0)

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

        max_dd = 0.0
        peak = float(start_equity or 0)
        for row in eq_rows:
            val = float(row['equity'])
            peak = max(peak, val)
            max_dd = max(max_dd, (peak - val) / peak if peak > 0 else 0.0)

        # No historical notional exposure snapshot exists. Null is honest;
        # trade_count/5 was neither exposure nor a defensible estimate.
        exposure_pct = None

        # Create metrics
        metrics = DailyMetrics(
            date=date,
            equity=equity,
            pnl=total_pnl,
            pnl_pct=total_pnl / start_equity if start_equity > 0 else 0,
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
                (date, json.dumps(metrics.__dict__, allow_nan=False))
            )

        return metrics

    def format_report(self, metrics: DailyMetrics) -> str:
        """Format report as Telegram message."""
        exit_str = ", ".join(f"{k}: {v}" for k, v in (metrics.exit_types or {}).items()) or "无"
        pf_text = f'{metrics.profit_factor:.2f}' if metrics.profit_factor is not None else '无亏损'
        msg = f"""📊 <b>每日实盘战报</b>
日期: {metrics.date}

💰 账户权益: {metrics.equity:.2f} USDT
📈 当日盈亏: {metrics.pnl:+.2f} USDT ({metrics.pnl_pct:+.2%})

📊 交易统计:
  成交数: {metrics.trades} 笔
  胜负: {metrics.wins} 胜 | {metrics.losses} 负 (胜率: {metrics.win_rate:.1%})
  盈亏比: {metrics.payoff_ratio:.2f} | 利润因子: {pf_text}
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
