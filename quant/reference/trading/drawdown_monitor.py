"""
Drawdown Monitor & Kill Switch
===============================
Monitor drawdown and automatically stop trading when limits are exceeded.
"""
from datetime import datetime, timedelta, timezone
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
    daily_loss_pct: float
    should_stop: bool
    stop_reason: str


class DrawdownMonitor:
    """Monitor drawdown and enforce kill switch."""

    def __init__(self, db_path: str = None):
        self.db_name = "trading_log.db"

        # C-2 修复 (2026-08-22 验收, 方向A): 对齐回测已验证口径 10%/5% —
        # 组合回测全部冻结数字在 kill_switch_dd=0.10 / daily=0.05 约束下得出,
        # 实盘放宽到 20%/10% 意味着真实回撤敞口是已验证值的两倍。
        # (旧注释"190U 小账户"为历史口径; 当前账户 525U。)
        self.max_drawdown_pct = 0.10  # 10% max drawdown (= portfolio_engine.kill_switch_dd)
        self.max_daily_loss_pct = 0.05  # 5% daily loss (= portfolio_engine.kill_switch_daily_loss)
        self.min_health_score = 40
        self.cooldown_hours = 12  # 熔断后 12 小时冷却期，期间禁止新开仓
        # P0-2: 连续亏损熔断阈值 — 2026-08-23 用户指令 3→6: 池驱动后单日
        # 信号数增多 (Top5 全接), 3 笔在正常波动下过敏感易频繁锁机;
        # 全局风险包络仍由 10% MDD / 5% 日亏双闸兜底。
        self.max_consecutive_losses = 6

        # State
        self.peak_equity = 0
        self.is_stopped = False
        self.alert = None  # 外部注入 (engine 创建后赋值), 未注入时 _save_state 异常路径不崩溃
        self.stop_reason = ''
        self.stopped_at = None
        self.consecutive_losses = 0

        # BUG-003: 从数据库恢复状态
        self._load_state()

    def check_drawdown(self, current_equity: float, daily_pnl_pct: float = 0,
                       health_score: float = 100) -> DrawdownState:
        """Check drawdown and determine if trading should stop."""
        now_utc = datetime.now(timezone.utc)

        # 如果已触发熔断，检查是否已过冷却期，自动复位
        if self.is_stopped:
            if hasattr(self, 'stopped_at') and self.stopped_at is not None:
                elapsed_hours = (now_utc - self.stopped_at).total_seconds() / 3600.0
                if elapsed_hours >= self.cooldown_hours:
                    print(f"  [DrawdownMonitor] Cooldown of {self.cooldown_hours}h expired. Auto-resetting kill switch.")
                    self.reset()

        # P0 (2026-08-24): 权益归零 = 清零/重入金时代边界 — 先做时代重置,
        # 否则旧时代峰值把零权益算成 -100% 回撤, 未注资期间就误挂熔断,
        # 入金后继续拦截开仓 ("信号出现但交易所一点动静没有")。
        if current_equity <= 0:
            self.apply_fresh_start('equity<=0 observed in cycle')

        # Update peak equity
        if current_equity > self.peak_equity:
            self.peak_equity = current_equity

        # Calculate drawdown
        drawdown_amount = self.peak_equity - current_equity
        drawdown_pct = drawdown_amount / self.peak_equity if self.peak_equity > 0 else 0

        # Determine if should stop
        should_stop = False
        stop_reason = ''

        # Check max drawdown (使用 >= 包含边界值，对齐 Rust 断路器与宪法)
        if drawdown_pct >= self.max_drawdown_pct:
            should_stop = True
            stop_reason = f'最大回撤 {drawdown_pct:.1%} 超过限制 {self.max_drawdown_pct:.1%}'

        # BUG-010: Check daily loss (使用 <= 包含边界值)
        if daily_pnl_pct <= -self.max_daily_loss_pct:
            should_stop = True
            stop_reason = f'当日亏损 {daily_pnl_pct:.1%} 超过限制 {self.max_daily_loss_pct:.1%}'

        # Check health score
        if health_score < self.min_health_score:
            should_stop = True
            stop_reason = f'健康分数 {health_score:.0f} 低于限制 {self.min_health_score}'

        # P0-2: 连续亏损熔断
        if self.consecutive_losses >= self.max_consecutive_losses:
            should_stop = True
            stop_reason = f'连续亏损 {self.consecutive_losses} 笔达到限制 {self.max_consecutive_losses}'

        # Update state
        if should_stop and not self.is_stopped:
            self.is_stopped = True
            self.stop_reason = stop_reason
            self.stopped_at = now_utc
            self._save_state()  # BUG-003: 保存状态到数据库
        # P0-14: 删除 elif 自动复位分支 — 熔断只能通过冷却计时器 (L55-60) 或手动 reset() 复位
        # 原逻辑: elif not should_stop and self.is_stopped: self.reset()
        # 问题: 权益短暂反弹即自动恢复交易，12h 冷却形同虚设

        # 保存 peak_equity
        self._save_peak_equity()

        return DrawdownState(
            peak_equity=self.peak_equity,
            current_equity=current_equity,
            drawdown_pct=drawdown_pct,
            drawdown_amount=drawdown_amount,
            is_in_drawdown=drawdown_pct > 0,
            daily_loss_pct=daily_pnl_pct,
            should_stop=should_stop,
            stop_reason=stop_reason,
        )

    def record_trade_result(self, pnl_pct: float):
        """P0-2: 连续亏损计数 — 6 连亏触发 kill switch (2026-08-23 由 3 调整)。每笔平仓后由 engine 调用。"""
        if pnl_pct < 0:
            self.consecutive_losses += 1
        elif pnl_pct > 0:
            self.consecutive_losses = 0  # 盈利交易重置连亏计数

        if self.consecutive_losses >= self.max_consecutive_losses:
            if not self.is_stopped:
                self.is_stopped = True
                self.stop_reason = f'连续亏损 {self.consecutive_losses} 笔达到限制 {self.max_consecutive_losses}'
                self.stopped_at = datetime.now(timezone.utc)
                self._save_state()
        self._save_consecutive_losses()

    def get_status(self) -> Dict[str, Any]:
        """Get current monitor status."""
        return {
            'is_stopped': self.is_stopped,
            'stop_reason': self.stop_reason,
            'peak_equity': self.peak_equity,
            'consecutive_losses': self.consecutive_losses,
            'max_consecutive_losses': self.max_consecutive_losses,
            'stopped_at': self.stopped_at.isoformat() if self.stopped_at else None,
            'cooldown_hours': self.cooldown_hours,
            'thresholds': {
                'max_drawdown': self.max_drawdown_pct,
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
        self._save_consecutive_losses()

    def apply_fresh_start(self, reason: str = 'equity-zero boundary') -> bool:
        """P0 (2026-08-24): 账户清零 → 重入金的时代边界处理。

        旧资金时代的 peak_equity 若跨清零残留, 会造成两类"信号出现但永不下单":
          a) 零权益周期: drawdown_pct = peak/peak = 100% > 10% → 当场熔断;
          b) 重入金后: 新资金 < 旧峰值×90% → 每周期秒触发熔断 (12h 冷却一过即复发)。
        权益为 0 时无仓可护, 重置 peak/连亏计数/熔断闩锁不放松任何在险约束;
        新资金到账后 peak 从新权益重新起算, P0-13 的防重启绕过语义保持不变
        (权益 > 0 的正常运行中本方法永远不会被调用)。"""
        if self.peak_equity <= 0 and not self.is_stopped and self.consecutive_losses <= 0:
            return False
        print(f'  [DrawdownMonitor] FRESH-START reset ({reason}): '
              f'peak_equity {self.peak_equity:.2f}->0, consecutive_losses '
              f'{self.consecutive_losses}->0, kill_switch {self.is_stopped}->False')
        self.peak_equity = 0
        self.consecutive_losses = 0
        self.reset()  # 清闩锁+持久化 (含 kill_switch_stopped/reason/stopped_at)
        self._save_peak_equity()
        return True

    def _load_state(self):
        """BUG-003: 从数据库恢复熔断状态"""
        try:
            with get_connection(self.db_name) as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value TEXT)")
                # 恢复 is_stopped (P0-11: bool('0')==True 修复)
                row = conn.execute("SELECT value FROM shadow_state WHERE key='kill_switch_stopped'").fetchone()
                if row and row[0] is not None:
                    self.is_stopped = str(row[0]) in ('1', 'True', 'true')
                # 恢复 stop_reason
                row = conn.execute("SELECT value FROM shadow_state WHERE key='kill_switch_reason'").fetchone()
                if row and row[0]:
                    self.stop_reason = str(row[0])
                # 恢复 peak_equity (P0-9: TEXT列类型转换修复)
                row = conn.execute("SELECT value FROM shadow_state WHERE key='peak_equity'").fetchone()
                if row and row[0] is not None:
                    try:
                        val = float(row[0])
                        if val > 0:
                            self.peak_equity = val
                    except (ValueError, TypeError):
                        pass
                # 恢复 stopped_at (HIGH: stopped_at 不持久化修复)
                row = conn.execute("SELECT value FROM shadow_state WHERE key='stopped_at'").fetchone()
                if row and row[0]:
                    try:
                        parsed = datetime.fromisoformat(str(row[0]))
                        # Ensure timezone-aware (stored as UTC but may lack tzinfo)
                        if parsed.tzinfo is None:
                            parsed = parsed.replace(tzinfo=timezone.utc)
                        self.stopped_at = parsed
                    except (ValueError, TypeError):
                        pass
                # P0-2: 恢复连续亏损计数 (重启不重置, 3 连亏状态跨进程保留)
                row = conn.execute("SELECT value FROM shadow_state WHERE key='consecutive_losses'").fetchone()
                if row and row[0] is not None:
                    try:
                        self.consecutive_losses = int(float(str(row[0])))
                    except (ValueError, TypeError):
                        pass
                if self.is_stopped:
                    print(f"  [DrawdownMonitor] Restored kill switch state: STOPPED - {self.stop_reason}")
        except Exception as e:
            # P0-B 修复: fail-closed — DB 读取失败时默认熔断, 防止重启绕过回撤保护
            print(f"  [DrawdownMonitor] CRITICAL: Failed to load state: {e} — defaulting to KILL SWITCH ACTIVE")
            self.is_stopped = True
            self.stop_reason = f'DB load failure (fail-closed): {e}'

    def _save_state(self):
        """BUG-003: 保存熔断状态到数据库"""
        try:
            with get_connection(self.db_name) as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value TEXT)")
                conn.execute("INSERT OR REPLACE INTO shadow_state VALUES (?, ?)", ('kill_switch_stopped', 1 if self.is_stopped else 0))
                conn.execute("INSERT OR REPLACE INTO shadow_state VALUES (?, ?)", ('kill_switch_reason', self.stop_reason or ''))
                conn.execute("INSERT OR REPLACE INTO shadow_state VALUES (?, ?)", ('stopped_at', self.stopped_at.isoformat() if self.stopped_at else ''))
        except Exception as e:
            # P0-B 修复: 熔断状态写失败是致命问题 — 持续重试失败可能导致重启后绕过熔断
            print(f"  [DrawdownMonitor] CRITICAL: Failed to save kill switch state: {e}")
            try:
                self.alert.error(f'熔断状态持久化失败! 状态: stopped={self.is_stopped}, reason={self.stop_reason}')
            except Exception:
                pass

    def _save_consecutive_losses(self):
        """P0-2: 连亏计数持久化, 重启不丢失"""
        try:
            with get_connection(self.db_name) as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value TEXT)")
                conn.execute("INSERT OR REPLACE INTO shadow_state VALUES (?, ?)",
                             ('consecutive_losses', self.consecutive_losses))
        except Exception as e:
            print(f"  [DrawdownMonitor] Failed to save consecutive losses: {e}")

    def _save_peak_equity(self):
        """保存peak_equity到数据库"""
        try:
            with get_connection(self.db_name) as conn:
                conn.execute("CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value TEXT)")
                conn.execute("INSERT OR REPLACE INTO shadow_state VALUES (?, ?)", ('peak_equity', self.peak_equity))
        except Exception as e:
            # P2 修复 (2026-08-24): peak_equity 是 MDD 回撤基准, 写失败静默会让
            # 重启后峰值回退、回撤计算失真 — 至少留痕 (与 _save_consecutive_losses
            # 同风格; 不走 Telegram, 此写每周期触发防告警轰炸)
            print(f"  [DrawdownMonitor] Failed to save peak equity: {e}")


# Global instance
drawdown_monitor = DrawdownMonitor()
