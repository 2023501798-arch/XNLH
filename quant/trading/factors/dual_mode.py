"""
Dual Mode 1H Factor — 1H 开盘真突破因子 (纯 Mode B, 现役核心阿尔法)
==========================================================
实现 BaseFactor 契约，直接委托底层 build_dual_mode_opening_signal，
确保与官方基线物理同源。
"""

from typing import Dict, Any, Optional
from datetime import datetime, timezone
import pandas as pd

from trading.models import AlphaSignal, Direction
from trading.factor_base import BaseFactor
from trading.signal_builder import build_dual_mode_opening_signal


class DualModeFactor(BaseFactor):
    """1H 开盘真突破因子 (纯 Mode B, 停用 Mode A 扫荡)"""

    @property
    def name(self) -> str:
        return 'dual_mode_1h'

    @property
    def min_history_bars(self) -> int:
        return 72

    def compute_signals_df(
        self,
        symbol: str,
        ohlcv_df: pd.DataFrame,
        params: Optional[Dict[str, Any]] = None,
    ) -> Optional[pd.DataFrame]:
        """批量计算信号 DataFrame (100% 物理委托 build_dual_mode_opening_signal)"""
        params = params or {}
        return build_dual_mode_opening_signal(
            symbol,
            ohlcv_df,
            hold_hours=params.get('hold_hours', 3),
            wick_threshold=params.get('wick_threshold', 0.38),
            body_threshold=params.get('body_threshold', 0.55),
            enable_sweep=params.get('enable_sweep', False),
        )

    def compute_signal(
        self,
        symbol: str,
        ohlcv_df: pd.DataFrame,
        params: Optional[Dict[str, Any]] = None,
    ) -> Optional[AlphaSignal]:
        params = params or {}
        hold_hours = params.get('hold_hours', 3)
        wick_threshold = params.get('wick_threshold', 0.38)
        body_threshold = params.get('body_threshold', 0.55)
        enable_sweep = params.get('enable_sweep', False)

        if ohlcv_df is None or len(ohlcv_df) < self.min_history_bars:
            return None

        # 【核心物理同一】调用官方同源信号生成器
        d = build_dual_mode_opening_signal(
            symbol,
            ohlcv_df,
            hold_hours=hold_hours,
            wick_threshold=wick_threshold,
            body_threshold=body_threshold,
            enable_sweep=enable_sweep,
        )
        if d is None or d.empty:
            return None

        d = d.set_index('ts')

        # 砍掉未闭合的 bar (当前周期还在走)
        now_utc = datetime.now(timezone.utc)
        tf_str = params.get('timeframe', '1h') or '1h'
        tf_delta = pd.Timedelta(tf_str)
        if tf_str == '1h':
            current_bar_start = now_utc.replace(minute=0, second=0, microsecond=0)
        else:
            try:
                current_bar_start = pd.Timestamp(now_utc).floor(tf_str).to_pydatetime()
            except Exception:
                current_bar_start = now_utc.replace(minute=0, second=0, microsecond=0)

        if len(d) >= 2 and d.index[-1] >= current_bar_start:
            d = d.iloc[:-1]
        if d.empty:
            return None

        latest_row = d.iloc[-1]
        sig_val = int(latest_row['signal'])
        sl_price = latest_row.get('sl_price')

        if sig_val == 1:
            direction = Direction.LONG
        elif sig_val == -1:
            direction = Direction.SHORT
        else:
            direction = Direction.FLAT

        bar_close_ts = (d.index[-1] + tf_delta).to_pydatetime()
        sl_str = f' SL@{sl_price:.4f}' if (sig_val != 0 and pd.notna(sl_price)) else ''
        return AlphaSignal(
            symbol=symbol,
            direction=direction,
            score=float(abs(sig_val)),
            confidence=0.8,
            reason=f'{self.name}{sl_str} bar={d.index[-1]}',
            alpha_name=self.name,
            timestamp=bar_close_ts,
            sl_price=float(sl_price) if (sig_val != 0 and pd.notna(sl_price)) else None,
        )
