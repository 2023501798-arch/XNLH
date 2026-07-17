"""
Alpha Engine — Generates AlphaSignals from factor data.
"""
import sqlite3
import os
import pandas as pd
import numpy as np
from scipy import stats
from datetime import datetime
from typing import List, Optional
from trading.models import AlphaSignal, Direction

def _get_db_path(db_path):
    if db_path is None:
        base = os.environ.get("XNLH_DATA_DIR", os.path.join(os.path.dirname(__file__), "..", "data"))
        return os.path.join(base, "alpha_os.db")
    return db_path

class AlphaEngine:
    def __init__(self, db_path=None):
        self.db_path = _get_db_path(db_path)
        self.factor_name = 'oi_val_chg_24h'
        self.lookback = 168
        self.threshold = 20

    def generate_signals(self, symbols):
        conn = sqlite3.connect(self.db_path)
        signals = []
        for symbol in symbols:
            signal = self._compute_signal(conn, symbol)
            if signal:
                signals.append(signal)
        conn.close()
        return signals

    def _compute_signal(self, conn, symbol):
        oi = pd.read_sql(f'SELECT ts, oi_value FROM open_interest WHERE symbol="{symbol}" ORDER BY ts DESC LIMIT {self.lookback + 48}', conn)
        if len(oi) < self.lookback + 24:
            return None
        oi['ts'] = pd.to_datetime(oi['ts'])
        oi = oi.set_index('ts').sort_index()
        factor = oi['oi_value'].pct_change(24).dropna()
        if len(factor) < self.lookback:
            return None
        current = factor.iloc[-1]
        window = factor.iloc[-self.lookback-1:-1]
        if len(window) < 30:
            return None
        p_high = np.percentile(window, 100 - self.threshold)
        p_low = np.percentile(window, self.threshold)
        percentile = (window < current).mean()
        if current >= p_high:
            return AlphaSignal(symbol=symbol, direction=Direction.LONG, score=current,
                confidence=min(0.5 + percentile * 0.5, 1.0),
                reason=f'OI +{current*100:.1f}%', alpha_name=self.factor_name)
        elif current <= p_low:
            return AlphaSignal(symbol=symbol, direction=Direction.SHORT, score=current,
                confidence=min(0.5 + (1 - percentile) * 0.5, 1.0),
                reason=f'OI {current*100:.1f}%', alpha_name=self.factor_name)
        return None
