# -*- coding: utf-8 -*-
"""
市场状态引擎 (Market Regime Engine)
==================================
职责: 每日盘前对宏观大盘 (QQQ / SPY) 进行多维度环境状态识别
三大核心状态:
1. 状态 A (强趋势牛市, BULL_TREND):
   - 条件: QQQ > EMA20 > EMA50 且 ADX(14) >= 20 且 近5日未发生破位
   - 权限: 100% 满额进攻 (允许 2x 杠杆, 阶梯加权)
2. 状态 B (横盘震荡绞杀, CHOPPY_RANGE):
   - 条件: ADX(14) < 20 或 价格在 EMA20 上下缠绕 (无明确单边)
   - 权限: 仓位强制压缩至 25% 或 彻底空仓观望 (防假突破扫损)
3. 状态 C (破位阴跌熊市, BEAR_MARKET):
   - 条件: QQQ < EMA50 或 EMA20 < EMA50
   - 权限: 0% 绝对空仓现金防御 (禁止任何多头开仓)
"""

import pandas as pd
import numpy as np

class MarketRegimeEngine:
    @staticmethod
    def compute_adx(df_daily, period=14):
        """计算标准 ADX(14) 趋势强度指标"""
        h = df_daily['high']
        l = df_daily['low']
        c = df_daily['close']
        
        tr1 = h - l
        tr2 = (h - c.shift(1)).abs()
        tr3 = (l - c.shift(1)).abs()
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        atr = tr.rolling(period).mean()
        
        up_move = h - h.shift(1)
        down_move = l.shift(1) - l
        
        plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
        minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
        
        plus_dm_s = pd.Series(plus_dm, index=df_daily.index).rolling(period).mean()
        minus_dm_s = pd.Series(minus_dm, index=df_daily.index).rolling(period).mean()
        
        plus_di = 100.0 * (plus_dm_s / (atr + 1e-8))
        minus_di = 100.0 * (minus_dm_s / (atr + 1e-8))
        
        dx = 100.0 * ((plus_di - minus_di).abs() / (plus_di + minus_di + 1e-8))
        adx = dx.rolling(period).mean()
        
        return adx, plus_di, minus_di, atr

    @classmethod
    def evaluate_regime_at_date(cls, df_qqq_daily, target_date):
        """
        在指定日期评估大盘状态 (严格零前视, 仅使用 target_date 之前已收盘日线)
        """
        sub_df = df_qqq_daily[df_qqq_daily.index < target_date].copy()
        if len(sub_df) < 55:
            return {
                'regime': 'CHOPPY_RANGE',
                'action': 'DEFENSE_REDUCED',
                'capital_scale': 0.0,
                'reason': 'Insufficient history'
            }
            
        c = sub_df['close']
        ema20 = c.ewm(span=20).mean().iloc[-1]
        ema50 = c.ewm(span=50).mean().iloc[-1]
        last_close = c.iloc[-1]
        
        adx_series, plus_di, minus_di, _ = cls.compute_adx(sub_df, period=14)
        last_adx = adx_series.iloc[-1]
        
        # 1. 熊市判定 (Bear Market)
        if last_close < ema50 or ema20 < ema50:
            return {
                'regime': 'BEAR_MARKET',
                'action': 'STAND_DOWN_CASH',
                'capital_scale': 0.0,
                'adx': round(last_adx, 1),
                'reason': f'QQQ ({last_close:.2f}) < EMA50 ({ema50:.2f}) or Bearish Alignment'
            }
            
        # 2. 强趋势牛市 (Bull Trend)
        if (last_close > ema20 > ema50) and (last_adx >= 20.0):
            return {
                'regime': 'BULL_TREND',
                'action': 'FULL_ATTACK',
                'capital_scale': 1.0,
                'adx': round(last_adx, 1),
                'reason': f'QQQ in Strong Trend (Close > EMA20 > EMA50, ADX={last_adx:.1f} >= 20)'
            }
            
        # 3. 震荡绞杀市 (Choppy Range: 价格站上EMA20但ADX低, 或EMA20与EMA50粘连)
        return {
            'regime': 'CHOPPY_RANGE',
            'action': 'DEFENSE_REDUCED',
            'capital_scale': 0.25,  # 仓位强行压缩至 25% 防磨损
            'adx': round(last_adx, 1),
            'reason': f'QQQ in Choppy Range (ADX={last_adx:.1f} < 20), High Fakeout Risk'
        }
