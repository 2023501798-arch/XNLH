"""
Alpha Engine — oiv_chg_6h
与回测完全一致：固定6H时段 (00:00, 06:00, 12:00, 18:00)
"""
import sqlite3
import os
import pandas as pd
import numpy as np
from datetime import datetime
from trading.models import AlphaSignal, Direction
from trading.db import get_connection

def _get_db_path(db_path):
    if db_path is None:
        base = os.environ.get('XNLH_DATA_DIR', os.path.join(os.path.dirname(__file__), '..', 'data'))
        return os.path.join(base, 'alpha_os.db')
    return db_path

def calculate_oi_factor_stats(oi, lookback=24, threshold=20):
    if len(oi) < (lookback + 24) * 6:
        return None

    oi = oi.copy()
    # 强制将时区转为 UTC (兼容原有的 naive UTC string)
    oi['ts'] = pd.to_datetime(oi['ts'], format='mixed', utc=True)
    oi = oi.set_index('ts').sort_index()

    # 聚合到固定6H时段 (先聚合为1H整点，再聚合为6H，消除分秒尾数与未闭合Bar干扰)
    oi_1h = oi.resample('1h').last().dropna()
    oi_6h = oi_1h.resample('6h').last().dropna()

    # 检查最新bar是否完成，如果未完成则去掉
    from datetime import timezone
    now_utc = datetime.now(timezone.utc)
    current_6h_start = now_utc.replace(hour=(now_utc.hour // 6) * 6, minute=0, second=0, microsecond=0)

    # 绝对日期校验，确保如果是过去的过时数据，即使小时刚好也是整点，也不会被误剔除
    if len(oi_6h) >= 2 and oi_6h.index[-1] >= current_6h_start:
        oi_6h = oi_6h.iloc[:-1]

    # 计算6H变化率
    factor = oi_6h['oi_value'].pct_change(1).dropna()
    if len(factor) < lookback:
        return None

    # 计算信号
    current = float(factor.iloc[-1])
    window = factor.iloc[-lookback-1:-1]

    if len(window) < 10:
        return None

    p_high = float(np.percentile(window, 100 - threshold))
    p_low = float(np.percentile(window, threshold))
    percentile = float((window < current).mean())

    # 生成信号方向
    if current >= p_high:
        direction = Direction.LONG
    elif current <= p_low:
        direction = Direction.SHORT
    else:
        direction = Direction.FLAT

    return {
        'factor': current,
        'p_high': p_high,
        'p_low': p_low,
        'percentile': percentile,
        'direction': direction,
        'latest_ts': factor.index[-1]
    }

class AlphaEngine:
    def __init__(self, db_path=None):
        self.db_path = _get_db_path(db_path)
        self.factor_name = 'oiv_chg_6h'
        self.lookback = 24  # 24根6H K线 = 6天
        self.threshold = 20

    def generate_signals(self, symbols):
        conn = sqlite3.connect(self.db_path)
        try:
            signals = []
            for symbol in symbols:
                signal = self._compute_signal(conn, symbol)
                if signal:
                    signals.append(signal)
            return signals
        finally:
            conn.close()

    def _compute_signal(self, conn, symbol):
        # 获取1H数据
        limit = (self.lookback + 48) * 6
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT ?', conn, params=(symbol, limit))
        
        stats = calculate_oi_factor_stats(oi, self.lookback, self.threshold)
        if not stats:
            return None

        current = stats['factor']
        percentile = stats['percentile']
        direction = stats['direction']
        
        from datetime import timezone
        now_utc = datetime.now(timezone.utc)

        # 查数据库：如果是新开仓信号 (LONG/SHORT)，检查当前6H时段是否已有开仓
        current_hour = (now_utc.hour // 6) * 6
        current_period = f"{now_utc.strftime('%Y-%m-%d')}-{str(current_hour).zfill(2)}"

        if direction != Direction.FLAT:
            try:
                with get_connection('trading_log.db') as conn_db:
                    row = conn_db.execute(
                        "SELECT COUNT(*) FROM trades WHERE symbol=? AND signal_period=? AND (exit_time IS NULL OR exit_price IS NULL)",
                        (symbol, current_period)
                    ).fetchone()
                    if row and row[0] > 0:
                        return None  # 这个6H时段已有未平仓多/空单，跳过重复建仓
            except Exception as e:
                print(f"  [AlphaEngine] Warning: Failed to check signal lock for {symbol}: {e}")

        # 生成signal_id (包含 FLAT 信号防重)
        signal_id = f"{symbol}_{direction.name}_{current_period}"

        # 检查这个信号是否已经处理过
        try:
            with get_connection('trading_log.db') as conn_db:
                row = conn_db.execute(
                    "SELECT id FROM processed_signals WHERE id=?",
                    (signal_id,)
                ).fetchone()
                if row:
                    return None  # 信号在当前 6H 期间已处理过，跳过
        except Exception as e:
            print(f"  [AlphaEngine] Warning: Failed to check processed_signals for {signal_id}: {e}")

        # 插入processed_signals记录（标记为已处理）
        try:
            with get_connection('trading_log.db') as conn_db:
                conn_db.execute(
                    "INSERT OR IGNORE INTO processed_signals (id, symbol, direction, factor_value, signal_period) VALUES (?, ?, ?, ?, ?)",
                    (signal_id, symbol, direction.name, current, current_period)
                )
        except Exception as e:
            print(f"  [AlphaEngine] Warning: Failed to insert processed_signal {signal_id}: {e}")

        # 返回信号
        if direction == Direction.LONG:
            return AlphaSignal(symbol=symbol, direction=Direction.LONG, score=current,
                confidence=min(0.5 + percentile * 0.5, 1.0),
                reason=f'OI6h +{current*100:.1f}%', alpha_name=self.factor_name)
        elif direction == Direction.SHORT:
            return AlphaSignal(symbol=symbol, direction=Direction.SHORT, score=current,
                confidence=min(0.5 + (1 - percentile) * 0.5, 1.0),
                reason=f'OI6h {current*100:.1f}%', alpha_name=self.factor_name)
        else:
            return AlphaSignal(symbol=symbol, direction=Direction.FLAT, score=current,
                confidence=0, reason='Factor between thresholds', alpha_name=self.factor_name)
