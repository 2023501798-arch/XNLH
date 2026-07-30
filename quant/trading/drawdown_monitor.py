"""
Drawdown Monitor & Kill Switch
===============================
Monitor drawdown and automatically stop trading when limits are exceeded.
"""
from datetime import datetime, timedelta
from typing import Dict, Any, Optional
from dataclasses import dataclass
from trading.db import get_connection


@dataclass
class DrawdownState:
    """Current drawdown state."""
    peak_equity: float
    current_equity: float
    drawdown_pct: float
    drawdown_amount: float
    is_in_drawdown: bool
    consecutive_losses: int
    daily_loss_pct: float
    should_stop: bool
    stop_reason: str


class DrawdownMonitor:
    """Monitor drawdown and enforce kill switch."""

    def __init__(self, db_path: str = None):
        self.db_name = "trading_log.db"

        # Kill switch thresholds
        self.max_drawdown_pct = 0.10  # 10% max drawdown
        self.max_consecutive_losses = 5
        self.max_daily_loss_pct = 0.05  # 5% daily loss
        self.min_health_score = 40

        # State
        self.peak_equity = 0
        self.consecutive_losses = 0
        self.is_stopped = False
        self.stop_reason = ''

        # BUG-003: 从数据库恢复状态
        self._load_state()

    def check_drawdown(self, current_equity: float, daily_pnl_pct: float = 0,
                       health_score: float = 100) -> DrawdownState:
        """Check drawdown and determine if trading should stop."""
        # Update peak equity
        if current_equity > self.peak_equity:
            self.peak_equity = current_equity

        # Calculate drawdown
        drawdown_amount = self.peak_equity - current_equity
        drawdown_pct = drawdown_amount / self.peak_equity if self.peak_equity > 0 else 0

        # Check consecutive losses from database
        self._update_consecutive_losses()

        # Determine if should stop
        should_stop = False
        stop_reason = ''

        # Check max drawdown
        if drawdown_pct > self.max_drawdown_pct:
            should_stop = True
            stop_reason = f'最大回撤 {drawdown_pct:.1%} 超过限制 {self.max_drawdown_pct:.1%}'

        # Check consecutive losses
        if self.consecutive_losses >= self.max_consecutive_losses:
            should_stop = True
            stop_reason = f'连续亏损 {self.consecutive_losses} 笔，超过限制 {self.max_consecutive_losses}'

        # BUG-010: Check daily loss (使用 <= 包含边界值)
        if daily_pnl_pct <= -self.max_daily_loss_pct:
            should_stop = True
            stop_reason = f'当日亏损 {daily_pnl_pct:.1%} 超过限制 {self.max_daily_loss_pct:.1%}'

        # Check health score
        if health_score < self.min_health_score:
            should_stop = True
            stop_reason = f'健康分数 {health_score:.0f} 低于限制 {self.min_health_score}'

        # Update state
        if should_stop and not self.is_stopped:
            self.is_stopped = True
            self.stop_reason = stop_reason
            self._save_state()  # BUG-003: 保存状态到数据库
        elif not should_stop and self.is_stopped:
            # Reset if conditions improve
            self.is_stopped = False
            self.stop_reason = ''
            self._save_state()  # BUG-003: 保存状态到数据库

        # 保存 peak_equity
        self._save_peak_equity()

        return DrawdownState(
            peak_equity=self.peak_equity,
            current_equity=current_equity,
            drawdown_pct=drawdown_pct,
            drawdown_amount=drawdown_amount,
            is_in_drawdown=drawdown_pct > 0,
            consecutive_losses=self.consecutive_losses,
            daily_loss_pct=daily_pnl_pct,
            should_stop=should_stop,
            stop_reason=stop_reason,
        )

    def _update_consecutive_losses(self):
        """Update consecutive losses count from database."""
        try:
            with get_connection(self.db_name) as conn:
                rows = conn.execute(
                    'SELECT pnl FROM trades ORDER BY rowid DESC LIMIT 10'
                ).fetchall()

            # Count consecutive losses from most recent
            count = 0
            for row in rows:
                if row[0] is not None and row[0] <= 0:
                    count += 1
                elif row[0] is not None and row[0] > 0:
                    break
            self.consecutive_losses = count
        except Exception as e:
            print(f"  [DrawdownMonitor] Error updating consecutive losses: {e}")

    def get_status(self) -> Dict[str, Any]:
        """Get current monitor status."""
        return {
            'is_stopped': self.is_stopped,
            'stop_reason': self.stop_reason,
            'peak_equity': self.peak_equity,
            'consecutive_losses': self.consecutive_losses,
            'thresholds': {
                'max_drawdown': self.max_drawdown_pct,
                'max_consecutive_losses': self.max_consecutive_losses,
                'max_daily_loss': self.max_daily_loss_pct,
                'min_health_score': self.min_health_score,
            },
        }

    def reset(self):
        """Reset kill switch (manual override)."""
        self.is_stopped = False
        self.stop_reason = ''
        self.consecutive_losses = 0
        self._save_state()

    def _load_state(self):
        """BUG-003: 从数据库恢复熔断状态"""
        try:
            with get_connection(self.db_name) as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value REAL)")
                # 恢复 is_stopped
                row = conn.execute("SELECT value FROM shadow_state WHERE key='kill_switch_stopped'").fetchone()
                if row:
                    self.is_stopped = bool(row[0])
                # 恢复 stop_reason
                row = conn.execute("SELECT value FROM shadow_state WHERE key='kill_switch_reason'").fetchone()
                if row:
                    self.stop_reason = str(row[0]) if row[0] else ''
                # 恢复 peak_equity
                row = conn.execute("SELECT value FROM shadow_state WHERE key='peak_equity'").fetchone()
                if row and row[0] > 0:
                    self.peak_equity = row[0]
                # 恢复 consecutive_losses
                row = conn.execute("SELECT value FROM shadow_state WHERE key='consecutive_losses'").fetchone()
                if row:
                    self.consecutive_losses = int(row[0])
                if self.is_stopped:
                    print(f"  [DrawdownMonitor] Restored kill switch state: STOPPED - {self.stop_reason}")
        except Exception as e:
            print(f"  [DrawdownMonitor] Warning: Failed to load state: {e}")

    def _save_state(self):
        """BUG-003: 保存熔断状态到数据库"""
        try:
            with get_connection(self.db_name) as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value REAL)")
                conn.execute("INSERT OR REPLACE INTO shadow_state VALUES (?, ?)", ('kill_switch_stopped', 1 if self.is_stopped else 0))
                conn.execute("INSERT OR REPLACE INTO shadow_state VALUES (?, ?)", ('kill_switch_reason', self.stop_reason or ''))
                conn.execute("INSERT OR REPLACE INTO shadow_state VALUES (?, ?)", ('consecutive_losses', self.consecutive_losses))
        except Exception as e:
            print(f"  [DrawdownMonitor] Warning: Failed to save state: {e}")

    def _save_peak_equity(self):
        """保存peak_equity到数据库"""
        try:
            with get_connection(self.db_name) as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value REAL)")
                conn.execute("INSERT OR REPLACE INTO shadow_state VALUES (?, ?)", ('peak_equity', self.peak_equity))
        except Exception as e:
            pass  # 非关键操作，静默失败


# Global instance
drawdown_monitor = DrawdownMonitor()
