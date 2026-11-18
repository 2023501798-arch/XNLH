"""
Alpha Factor Template — 即插即用量化因子标准样板
===================================================
本文件为 XNLH 策略因子的官方标准参考实现。
任何新策略开发仅需复制本文件，修改阿尔法信号计算逻辑，无需触碰底层交易设施。

【极简 3 步接入规范】:
  1. 继承 BaseFactor，并在类前加上 @FactorRegistry.register 装饰器。
  2. 实现 name 属性 (唯一英文标识) 与 min_history_bars (最少回看 K 线数量)。
  3. 实现 compute_signal(symbol, ohlcv_df, params) 纯函数计算并返回 AlphaSignal。

装上后直接具备的能力:
  - AlphaEngine 动态调度 (无需改写引擎循环)
  - Dashboard 实时可视化因子元数据与信号监控
  - 自动继承所有风控门禁 (Drawdown, MaxLoss, TimeStop, EOD ForceClose)
"""

from typing import Dict, Any, Optional
from datetime import datetime, timezone
import pandas as pd

from trading.models import AlphaSignal, Direction
from trading.factor_base import BaseFactor, FactorRegistry


@FactorRegistry.register
class TemplateMomentumFactor(BaseFactor):
    """
    参考示例: 经典动量突破因子 (Momentum Breakout)
    规则:
      - 价格突破过去 N 根周期的最高价买入做多，跌破最低价卖出做空。
      - 动态止损: 突破价 - 2 * ATR。
    """

    @property
    def name(self) -> str:
        """全局唯一标识符，可在 .env 中通过 TRADING_FACTOR=template_momentum 挂载"""
        return "template_momentum"

    @property
    def min_history_bars(self) -> int:
        """至少需要的历史 1H K 线根数"""
        return 48

    def compute_signal(
        self,
        symbol: str,
        ohlcv_df: pd.DataFrame,
        params: Optional[Dict[str, Any]] = None,
    ) -> Optional[AlphaSignal]:
        """
        纯计算信号函数 (Pure Function, 严禁包含网络或文件写 I/O)
        """
        if ohlcv_df is None or len(ohlcv_df) < self.min_history_bars:
            return None

        # 1. 解析可调超参数 (支持运行时动态注入)
        p = params or {}
        lookback = int(p.get("lookback", 20))
        atr_period = int(p.get("atr_period", 14))
        atr_multiplier = float(p.get("atr_multiplier", 2.0))

        # 2. 确保按时间升序排序并过滤掉当前未收盘的最后 1 根 Bar
        df = ohlcv_df.sort_values("ts").copy()
        now_utc = datetime.now(timezone.utc)
        current_hour = now_utc.replace(minute=0, second=0, microsecond=0)
        
        # 若传入的 ts 为字符串或带时区对象，统一转换为纳秒时间对比
        df["dt"] = pd.to_datetime(df["ts"], utc=True)
        if len(df) >= 2 and df["dt"].iloc[-1] >= current_hour:
            df = df.iloc[:-1]

        if len(df) < lookback + atr_period:
            return None

        # 3. 计算技术指标 (Donchian 通道与 ATR)
        close = df["close"]
        high = df["high"]
        low = df["low"]

        # 前 N 根 Bar (不含当前 Bar) 的通道极值
        hh = high.iloc[-(lookback + 1):-1].max()
        ll = low.iloc[-(lookback + 1):-1].min()

        # ATR 简单均值
        prev_close = close.shift(1)
        tr = pd.concat([
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs()
        ], axis=1).max(axis=1)
        atr = tr.iloc[-atr_period:].mean()

        latest_close = close.iloc[-1]
        last_bar_ts = df["dt"].iloc[-1].to_pydatetime()
        # 信号生效的时刻为该 Bar 收线闭合时间
        signal_ts = last_bar_ts + pd.Timedelta(hours=1)

        # 4. 生成方向与止损价格
        if latest_close > hh:
            direction = Direction.LONG
            sl_price = latest_close - atr_multiplier * atr
            score = 1.0
            confidence = 0.85
            reason = f"Breakout Above HH({hh:.2f}) SL@{sl_price:.2f}"
        elif latest_close < ll:
            direction = Direction.SHORT
            sl_price = latest_close + atr_multiplier * atr
            score = 1.0
            confidence = 0.85
            reason = f"Breakout Below LL({ll:.2f}) SL@{sl_price:.2f}"
        else:
            # 无突破信号，保持 FLAT
            return AlphaSignal(
                symbol=symbol,
                direction=Direction.FLAT,
                score=0.0,
                confidence=0.0,
                reason="Inside Channel",
                alpha_name=self.name,
                timestamp=signal_ts,
                sl_price=None,
            )

        return AlphaSignal(
            symbol=symbol,
            direction=direction,
            score=score,
            confidence=confidence,
            reason=reason,
            alpha_name=self.name,
            timestamp=signal_ts,
            sl_price=float(sl_price),
        )
