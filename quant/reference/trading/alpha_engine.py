"""
Alpha Engine — dual_mode_1h（1H 开盘突破策略）
与回测完全物理同一：直接调用 trading.signal_builder.build_breakout_opening_signal

现役参数 (Mode A 扫荡停用, 纯 Mode B 放量真突破):
  hold_hours=3, body_threshold=0.55, enable_sweep=False
逻辑: 美股开盘 13:00 UTC 起, 模态B(放量真突破, 顺 EMA9, 突破 Range H/L),
      入场限 14-16 点, 20:00 EOD 信号归零, 动态SL=极值±0.3%
"""
import sqlite3
import os
import pandas as pd
from datetime import datetime, timezone
from trading.models import AlphaSignal, Direction
from trading.db import get_connection
from trading.signal_builder import build_breakout_opening_signal
from trading.factor_base import FactorRegistry
import trading.factors  # 触发内置因子自动注册

def _get_db_path(db_path):
    if db_path is None:
        # 2026-08-23 审计修复: 统一委托 trading.db.get_db_path — 自拼路径
        # 在无 env 的 Linux 进程会读 quant/data/ 空库 (静默不开仓)
        from trading.db import get_db_path as _g
        return _g('alpha_os.db')
    return db_path

class AlphaEngine:
    def __init__(self, db_path=None, factor_name=None, factor_params=None):
        self.db_path = _get_db_path(db_path)
        from trading.strategy_config import CURRENT_VERSION
        self.factor_name = factor_name or getattr(CURRENT_VERSION, 'factor', 'dual_mode_1h')
        self.factor_params = factor_params or getattr(CURRENT_VERSION, 'factor_params', {})
        # 冻结参数基线
        self.hold_hours = self.factor_params.get('hold_hours', 3)
        self.wick_threshold = self.factor_params.get('wick_threshold', 0.38)
        self.body_threshold = self.factor_params.get('body_threshold', 0.55)
        # Mode A 插针洗盘开关: 显式属性化以便 param_audit 白盒审计 (默认 False = 纯 Mode B)
        self.enable_sweep = self.factor_params.get('enable_sweep', False)

        # 最小历史 bar 数量
        factor = FactorRegistry.get(self.factor_name)
        if factor:
            self.min_history_bars = factor.min_history_bars
        else:
            self.min_history_bars = CURRENT_VERSION.behavior_params.get('min_history_bars', 72)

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
        # 取最近 8 天 1H (EMA21 + 开盘区间 + hold 缓冲)
        ohlcv = pd.read_sql(
            'SELECT ts, symbol, open, high, low, close FROM ohlcv_1h '
            'WHERE symbol=? ORDER BY ts DESC LIMIT 200', conn, params=(symbol,))

        if ohlcv is not None and not ohlcv.empty:
            ohlcv = ohlcv.sort_values('ts').reset_index(drop=True)

        # 1. 优先委托可插拔因子架构 (Pluggable Factor)
        factor = FactorRegistry.get(self.factor_name)
        if factor:
            params = {
                'hold_hours': self.hold_hours,
                'wick_threshold': self.wick_threshold,
                'body_threshold': self.body_threshold,
                'enable_sweep': self.enable_sweep,
                **(self.factor_params or {})
            }
            return factor.compute_signal(symbol, ohlcv, params=params)

        # 2. 兜底旧版硬编码链路 (保证 100% 向后兼容)
        if len(ohlcv) < self.min_history_bars:
            return None

        # 【核心物理同一】直接调用公共 build_breakout_opening_signal 函数
        d = build_breakout_opening_signal(
            symbol, ohlcv,
            hold_hours=self.hold_hours,
            wick_threshold=self.wick_threshold,
            body_threshold=self.body_threshold)
        if d is None or d.empty:
            return None

        d = d.set_index('ts')

        # 砍掉未闭合的 bar (当前周期还在走)
        now_utc = datetime.now(timezone.utc)
        tf_str = getattr(self, 'timeframe', '1h') or '1h'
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

        # alpha_engine 永远返回真实信号 (FLAT/LONG/SHORT)，不做去重。
        # 去重逻辑在 engine.py 的开仓环节 (日桶)。
        # P1-FIX (2026-08-16): timestamp 用信号 bar 的闭合时刻 (而非生成时刻) —
        # engine 的迟到入场门 (P2-14, >65min 拒入) 依赖 bar 收线时间计算 bar_age,
        # 旧代码传 datetime.now() 导致 bar_age 恒为 ~0, 该门禁从未生效。
        bar_close_ts = (d.index[-1] + tf_delta).to_pydatetime()
        sl_str = f' SL@{sl_price:.4f}' if (sig_val != 0 and pd.notna(sl_price)) else ''
        return AlphaSignal(
            symbol=symbol,
            direction=direction,
            score=float(abs(sig_val)),
            confidence=0.8,
            reason=f'momentum_breakout{sl_str} bar={d.index[-1]}',
            alpha_name=self.factor_name,
            timestamp=bar_close_ts,
            sl_price=float(sl_price) if (sig_val != 0 and pd.notna(sl_price)) else None
        )
