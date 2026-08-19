"""
Trading Models — Data structures for the trading system.
========================================================
All data flows through these models. No raw dicts.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, List
from enum import Enum


class Direction(Enum):
    LONG = 1
    SHORT = -1
    FLAT = 0
    HOLD = 2


class OrderType(Enum):
    MARKET = 'market'
    LIMIT = 'limit'
    IOC = 'ioc'


class OrderStatus(Enum):
    PENDING = 'pending'
    SUBMITTED = 'submitted'
    FILLED = 'filled'
    PARTIALLY_FILLED = 'partially_filled'
    CANCELLED = 'cancelled'
    REJECTED = 'rejected'
    EXPIRED = 'expired'


class ExitType(Enum):
    SIGNAL = 'signal'
    STOP_LOSS = 'stop_loss'
    TRAILING_SL = 'trailing_sl'
    TAKE_PROFIT = 'take_profit'
    TIMEOUT = 'timeout'
    RISK_STOP = 'risk_stop'
    ALPHA_DECAY = 'alpha_decay'


# ============================================================
#  Alpha Layer
# ============================================================

@dataclass
class AlphaSignal:
    """Output from Alpha Engine. Never contains position/money info."""
    symbol: str
    direction: Direction
    score: float           # Factor value (e.g., dual_mode_1h)
    confidence: float      # 0-1, based on IC, percentile, etc.
    reason: str            # Human-readable reason
    alpha_name: str        # Which alpha generated this
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    sl_price: Optional[float] = None  # 策略级动态止损绝对价 (极值±0.3%)

    def to_dict(self):
        return {
            'symbol': self.symbol,
            'direction': self.direction.name,
            'score': self.score,
            'confidence': self.confidence,
            'reason': self.reason,
            'alpha_name': self.alpha_name,
            'timestamp': self.timestamp.isoformat(),
            'sl_price': self.sl_price,
        }


# ============================================================
#  Portfolio Layer
# ============================================================

@dataclass
class PortfolioTarget:
    """Output from Portfolio Manager. Desired position state."""
    symbol: str
    direction: Direction
    weight: float          # Target weight (0-1)
    score: float           # From AlphaSignal
    confidence: float      # From AlphaSignal
    alpha_name: str        # From AlphaSignal
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


# ============================================================
#  Risk Layer
# ============================================================

@dataclass
class TradeIntent:
    """Output from Risk Controller. Approved trade with all risk params."""
    symbol: str
    direction: Direction
    weight: float          # Position size as % of capital
    score: float
    confidence: float
    alpha_name: str
    stop_loss: float       # SL percentage (e.g., 0.05 = 5%)
    take_profit: float     # TP percentage
    trailing_sl: float     # Trailing SL percentage
    timeout_hours: int     # Max hold time
    reason: str            # Why this trade
    risk_notes: str = ''
    funding_paid: float = 0.0
    signal_open_price: float = 0.0   # Risk controller notes
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            'symbol': self.symbol,
            'direction': self.direction.name,
            'weight': self.weight,
            'score': self.score,
            'confidence': self.confidence,
            'alpha_name': self.alpha_name,
            'stop_loss': self.stop_loss,
            'take_profit': self.take_profit,
            'trailing_sl': self.trailing_sl,
            'timeout_hours': self.timeout_hours,
            'reason': self.reason,
            'risk_notes': self.risk_notes,
            'funding_paid': self.funding_paid,
            'signal_open_price': self.signal_open_price,
            'timestamp': self.timestamp.isoformat(),
        }


# ============================================================
#  Execution Layer
# ============================================================

@dataclass
class Order:
    """Order sent to exchange."""
    id: str                    # Internal order ID
    symbol: str
    direction: Direction
    order_type: OrderType
    quantity: float            # In base currency
    price: Optional[float]     # None for market orders
    intent: TradeIntent        # Link back to intent
    status: OrderStatus = OrderStatus.PENDING
    exchange_order_id: Optional[str] = None
    filled_price: Optional[float] = None
    filled_quantity: float = 0
    fee: float = 0
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    filled_at: Optional[datetime] = None

    def to_dict(self):
        return {
            'id': self.id,
            'symbol': self.symbol,
            'direction': self.direction.name,
            'order_type': self.order_type.value,
            'quantity': self.quantity,
            'price': self.price,
            'status': self.status.value,
            'exchange_order_id': self.exchange_order_id,
            'filled_price': self.filled_price,
            'filled_quantity': self.filled_quantity,
            'fee': self.fee,
            'created_at': self.created_at.isoformat(),
            'filled_at': self.filled_at.isoformat() if self.filled_at else None,
        }


@dataclass
class Position:
    """Current position state."""
    symbol: str
    direction: Direction
    entry_price: float
    quantity: float
    entry_time: datetime
    unrealized_pnl: float = 0
    unrealized_pnl_pct: float = 0
    hours_held: float = 0
    stop_loss_price: Optional[float] = None
    take_profit_price: Optional[float] = None
    trailing_sl_price: Optional[float] = None
    peak_price: Optional[float] = None

    def update_pnl(self, current_price: float):
        """Update unrealized PnL."""
        if self.direction == Direction.LONG:
            self.unrealized_pnl_pct = current_price / self.entry_price - 1
        else:
            self.unrealized_pnl_pct = -(current_price / self.entry_price - 1)
        self.unrealized_pnl = self.unrealized_pnl_pct * self.quantity * self.entry_price
        now_utc = datetime.now(timezone.utc)
        # P2-3: entry_time 类型校验 — 安全处理 str/datetime/naive/aware
        entry_dt = self.entry_time
        if isinstance(entry_dt, str):
            try:
                entry_dt = datetime.fromisoformat(entry_dt.replace(' ', 'T'))
            except (ValueError, AttributeError):
                entry_dt = now_utc  # fallback: 不报错，hold_hours=0
        if isinstance(entry_dt, datetime):
            if entry_dt.tzinfo is None:
                entry_dt = entry_dt.replace(tzinfo=timezone.utc)
        else:
            entry_dt = now_utc  # fallback
        self.hours_held = (now_utc - entry_dt).total_seconds() / 3600

        if self.direction == Direction.LONG:
            self.peak_price = max(self.peak_price or self.entry_price, current_price)
        else:
            self.peak_price = min(self.peak_price or self.entry_price, current_price)


# ============================================================
#  Monitor Layer
# ============================================================

@dataclass
class TradeRecord:
    """Completed trade for replay and analysis."""
    id: str
    symbol: str
    direction: Direction
    alpha_name: str
    entry_price: float
    exit_price: float
    quantity: float
    entry_time: datetime
    exit_time: datetime
    exit_type: ExitType
    pnl: float
    pnl_pct: float
    fee_total: float
    score: float
    confidence: float
    reason: str
    risk_notes: str = ''
    funding_paid: float = 0.0
    signal_open_price: float = 0.0

    def to_dict(self):
        return {
            'id': self.id,
            'symbol': self.symbol,
            'direction': self.direction.name,
            'alpha_name': self.alpha_name,
            'entry_price': self.entry_price,
            'exit_price': self.exit_price,
            'quantity': self.quantity,
            'entry_time': self.entry_time.isoformat() if hasattr(self.entry_time, 'isoformat') else str(self.entry_time),
            'exit_time': self.exit_time.isoformat() if hasattr(self.exit_time, 'isoformat') else str(self.exit_time),
            'exit_type': self.exit_type.value,
            'pnl': self.pnl,
            'pnl_pct': self.pnl_pct,
            'fee_total': self.fee_total,
            'score': self.score,
            'confidence': self.confidence,
            'reason': self.reason,
            'risk_notes': self.risk_notes,
            'funding_paid': self.funding_paid,
            'signal_open_price': self.signal_open_price,
        }


@dataclass
class AlphaHealth:
    """Alpha health metrics for monitoring."""
    alpha_name: str
    rolling_ic: float
    rolling_ic_7d: float
    rolling_ic_30d: float
    rolling_win_rate: float
    rolling_sharpe: float
    signal_count_24h: int
    avg_hold_hours: float
    last_signal_time: Optional[datetime] = None
    is_healthy: bool = True
    health_notes: str = ''

    def to_dict(self):
        return {
            'alpha_name': self.alpha_name,
            'rolling_ic': self.rolling_ic,
            'rolling_ic_7d': self.rolling_ic_7d,
            'rolling_ic_30d': self.rolling_ic_30d,
            'rolling_win_rate': self.rolling_win_rate,
            'rolling_sharpe': self.rolling_sharpe,
            'signal_count_24h': self.signal_count_24h,
            'avg_hold_hours': self.avg_hold_hours,
            'last_signal_time': self.last_signal_time.isoformat() if self.last_signal_time else None,
            'is_healthy': self.is_healthy,
            'health_notes': self.health_notes,
        }

def generate_trade_id(symbol: str, direction: Direction) -> str:
    """Generate a unique trade ID using timestamp, symbol, direction, and uuid."""
    import uuid
    ts = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')
    return f"T_{symbol}_{direction.name}_{ts}_{str(uuid.uuid4())[:6]}"
