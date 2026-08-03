"""
Alpha Engine — oiv_chg_6h
与回测完全物理同一：直接调用 trading.signal_builder.build_signal
"""
import sqlite3
import os
import pandas as pd
from datetime import datetime, timezone
from trading.models import AlphaSignal, Direction
from trading.db import get_connection
from trading.signal_builder import build_signal

def _get_db_path(db_path):
    if db_path is None:
        base = os.environ.get('XNLH_DATA_DIR', os.path.join(os.path.dirname(__file__), '..', 'data'))
        return os.path.join(base, 'alpha_os.db')
    return db_path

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
        # 获取 1H OHLCV 与 OI 数据
        limit = (self.lookback + 48) * 6
        ohlcv = pd.read_sql('SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT ?', conn, params=(symbol, limit))
        oi = pd.read_sql('SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT ?', conn, params=(symbol, limit))

        if ohlcv.empty or oi.empty:
            return None

        # 【核心物理同一】直接调用公共 build_signal 函数
        d6 = build_signal(symbol, ohlcv, oi, self.lookback, self.threshold)
        if d6 is None or d6.empty:
            return None

        # 检查最新 6H Bar 如果未闭合则去掉
        # resample('6h') 使用左标签，当前正在走的 bar 时间戳 == current_6h_start
        now_utc = datetime.now(timezone.utc)
        current_6h_start = now_utc.replace(hour=(now_utc.hour // 6) * 6, minute=0, second=0, microsecond=0)
        if len(d6) >= 2 and d6.index[-1] >= current_6h_start:
            d6 = d6.iloc[:-1]

        if d6.empty:
            return None

        latest_row = d6.iloc[-1]
        sig_val = int(latest_row['signal'])
        current = float(latest_row['chg'])

        if sig_val == 1:
            direction = Direction.LONG
        elif sig_val == -1:
            direction = Direction.SHORT
        else:
            direction = Direction.FLAT

        # P0-CRITICAL 修复: alpha_engine 永远返回真实信号 (FLAT/LONG/SHORT)，不做去重。
        # 去重逻辑移到 engine.py 的开仓环节，确保 FLAT/反转信号能正常平仓。
        # 旧逻辑: 去重锁 return None → 引擎收不到信号 → 持仓不平仓 → 资金裸奔
        return AlphaSignal(
            symbol=symbol,
            direction=direction,
            score=abs(current),
            confidence=0.8,
            reason=f'OIV_CHG={current:+.2%}',
            alpha_name=self.factor_name,
            timestamp=datetime.now(timezone.utc)  # 信号生成时刻（非 bar 标签）
        )
