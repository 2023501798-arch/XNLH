"""
Alpha Decay Monitor

每日计算 rolling 指标，检测 alpha 是否衰减。

衰减标准:
- 连续 60 天 |rolling IC| < 0.01 → 警告
- 连续 60 天 rolling PF < 1.0 → 警告
- 连续 60 天 rolling WR < 50% → 警告

用法:
    from risk.decay_monitor import DecayMonitor
    monitor = DecayMonitor(db)
    report = monitor.check('BTC_ret6h_MR')
"""

import pandas as pd
import numpy as np
from scipy import stats
from typing import Dict, Optional
import logging

logger = logging.getLogger('decay_monitor')


class DecayMonitor:
    """Alpha 衰减检测器"""

    def __init__(self, db=None, lookback_days: int = 60):
        self.db = db
        self.lookback_days = lookback_days

    def check(self, strategy: str, close: pd.Series = None,
              feature: pd.Series = None, fwd_period: int = 6) -> Dict:
        """
        检查一个 alpha 的衰减状态

        Args:
            strategy: 策略名称 (用于查 DB)
            close: 价格序列 (用于计算 rolling IC)
            feature: 特征序列
            fwd_period: forward period (bars)

        Returns:
            dict: status, warnings, metrics
        """
        warnings = []
        metrics = {}

        # 方法1: 从 DB 查交易记录
        if self.db:
            trades = self.db.get_trades(strategy=strategy, limit=1000)
            if len(trades) >= 30:
                trade_metrics = self._check_trades(trades)
                metrics.update(trade_metrics)
                if trade_metrics.get('rolling_pf', 1) < 1.0:
                    warnings.append('PF < 1.0 (recent trades losing)')
                if trade_metrics.get('rolling_wr', 50) < 50:
                    warnings.append('WR < 50% (recent trades)')

        # 方法2: 从 feature 计算 rolling IC
        if close is not None and feature is not None:
            ic_metrics = self._check_ic(feature, close, fwd_period)
            metrics.update(ic_metrics)
            if abs(ic_metrics.get('rolling_ic', 1)) < 0.01:
                warnings.append('|rolling IC| < 0.01 (alpha fading)')

        # 判断状态
        if not warnings:
            status = 'HEALTHY'
        elif len(warnings) == 1:
            status = 'WARNING'
        else:
            status = 'DECAYING'

        return {
            'strategy': strategy,
            'status': status,
            'warnings': warnings,
            'metrics': metrics,
        }

    def _check_trades(self, trades: list) -> Dict:
        """从交易记录计算 rolling 指标"""
        if not trades:
            return {}

        # 取最近 lookback_days 的交易
        df = pd.DataFrame(trades)
        if 'entry_time' in df.columns:
            df['entry_time'] = pd.to_datetime(df['entry_time'])
            cutoff = df['entry_time'].max() - pd.Timedelta(days=self.lookback_days)
            recent = df[df['entry_time'] >= cutoff]
        else:
            recent = df.tail(max(30, len(df) // 4))

        if len(recent) < 10:
            return {'trade_count': len(recent)}

        returns = recent['return_pct'].values if 'return_pct' in recent.columns else []
        if len(returns) == 0:
            return {}

        wins = returns[returns > 0]
        losses = returns[returns <= 0]

        return {
            'rolling_trades': len(recent),
            'rolling_wr': round(len(wins) / len(returns) * 100, 1),
            'rolling_pf': round(abs(wins.sum() / losses.sum()), 2) if losses.sum() != 0 else 999,
            'rolling_avg_ret': round(returns.mean(), 4),
            'rolling_win_avg': round(wins.mean(), 4) if len(wins) > 0 else 0,
            'rolling_loss_avg': round(losses.mean(), 4) if len(losses) > 0 else 0,
        }

    def _check_ic(self, feature: pd.Series, close: pd.Series,
                  fwd_period: int) -> Dict:
        """计算 rolling IC"""
        fwd_ret = close.pct_change(fwd_period).shift(-fwd_period)
        valid = pd.concat([feature, fwd_ret], axis=1).dropna()

        if len(valid) < 100:
            return {}

        # 滚动 IC (60 天窗口)
        window = min(self.lookback_days * 6, len(valid) // 2)  # 假设 4H 数据
        if window < 30:
            return {}

        rolling_ics = []
        for i in range(window, len(valid)):
            chunk = valid.iloc[i - window:i]
            ic, _ = stats.spearmanr(chunk.iloc[:, 0], chunk.iloc[:, 1])
            if not np.isnan(ic):
                rolling_ics.append(ic)

        if not rolling_ics:
            return {}

        recent_ic = np.mean(rolling_ics[-30:]) if len(rolling_ics) >= 30 else np.mean(rolling_ics)

        return {
            'rolling_ic': round(recent_ic, 4),
            'rolling_ic_std': round(np.std(rolling_ics), 4),
            'ic_history_len': len(rolling_ics),
        }

    def check_all(self, strategies: Dict[str, Dict]) -> list:
        """
        批量检查所有 alpha

        Args:
            strategies: {'name': {'close': Series, 'feature': Series, 'fwd': int}}

        Returns:
            list of check results
        """
        results = []
        for name, params in strategies.items():
            result = self.check(
                strategy=name,
                close=params.get('close'),
                feature=params.get('feature'),
                fwd_period=params.get('fwd', 6),
            )
            results.append(result)
            if result['status'] != 'HEALTHY':
                logger.warning(f"Alpha {name}: {result['status']} - {result['warnings']}")
        return results
