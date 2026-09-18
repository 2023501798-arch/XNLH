"""
回测统计 & 报告
================
计算核心绩效指标，生成汇总报告。

指标:
- 基础: 总收益, 胜率, 盈亏比, 最大回撤
- 风险: Sharpe, Sortino, Calmar, 日均 Theta 收入
- Greeks: Delta/Gamma/Theta/Vega P&L 分解
"""

import numpy as np
import pandas as pd
from typing import List, Dict, Optional


class BacktestStats:
    """回测统计计算与报告

    Args:
        trades:       交易记录列表 (每笔为 dict)
        equity_curve: 逐日权益曲线 (pd.Series, index=date)
        initial_capital: 初始资金
    """

    def __init__(
        self,
        trades: List[Dict],
        equity_curve: pd.Series,
        initial_capital: float,
        greeks_history: Optional[pd.DataFrame] = None,
    ):
        self.trades = trades
        self.trades_df = pd.DataFrame(trades) if trades else pd.DataFrame()
        self.equity = equity_curve
        self.initial_capital = initial_capital
        self.greeks_history = greeks_history
        self._stats: Dict = {}

    def compute(self) -> Dict:
        """计算所有统计指标"""
        if self.trades_df.empty or self.equity.empty:
            # P4 修复 (2026-08-22 回炉): 零成交早退 dict 镜像正常路径全量键, 防消费方(verify.py:95)直接下标 KeyError
            self._stats = {
                'total_trades': 0,
                'wins': 0,
                'losses': 0,
                'win_rate': 0,
                'total_pnl': 0,
                'total_return_pct': 0,
                'avg_pnl': 0,
                'avg_win': 0,
                'avg_loss': 0,
                'max_win': 0,
                'max_loss': 0,
                'profit_factor': 0,
                'payoff_ratio': 0,
                'max_drawdown': 0,
                'max_drawdown_pct': 0,
                'sharpe': 0,
                'sortino': 0,
                'calmar': 0,
                'initial_capital': self.initial_capital,
                'final_equity': (
                    self.equity.iloc[-1] if not self.equity.empty
                    else self.initial_capital
                ),
            }
            return self._stats

        df = self.trades_df

        # === 基础指标 ===
        total_trades = len(df)
        wins = df[df['pnl'] > 0]
        losses = df[df['pnl'] <= 0]
        win_count = len(wins)
        loss_count = len(losses)
        win_rate = win_count / total_trades * 100 if total_trades else 0

        total_pnl = df['pnl'].sum()
        avg_pnl = df['pnl'].mean()
        avg_win = wins['pnl'].mean() if len(wins) else 0
        avg_loss = losses['pnl'].mean() if len(losses) else 0
        profit_factor = (
            abs(wins['pnl'].sum() / losses['pnl'].sum())
            if len(losses) and abs(losses['pnl'].sum()) > 1e-12  # P13 修复 (2026-08-22 回炉): 除零判据加容差, 防浮点近似零
            else float('inf') if len(wins) else 0
        )

        # 盈亏比
        payoff_ratio = abs(avg_win / avg_loss) if abs(avg_loss) > 1e-12 else float('inf')  # P13 修复 (2026-08-22 回炉): 除零判据加容差, 同上

        # === 权益曲线指标 ===
        returns = self.equity.pct_change().dropna()

        # 最大回撤
        peak = self.equity.cummax().clip(lower=self.initial_capital)
        drawdown = self.equity - peak
        max_drawdown = drawdown.min()
        max_drawdown_pct = (
            (drawdown / peak).min() * 100 if peak.max() > 0 else 0
        )

        # Sharpe (年化, 假设日频)
        if len(returns) > 1 and returns.std() > 0:
            sharpe = returns.mean() / returns.std() * np.sqrt(365)
        else:
            sharpe = 0

        # Sortino (只计下行波动率)
        downside = returns[returns < 0]
        if len(downside) > 1 and downside.std() > 0:
            sortino = returns.mean() / downside.std() * np.sqrt(365)
        else:
            sortino = 0

        # Calmar (年化收益 / 最大回撤)
        days = (self.equity.index[-1] - self.equity.index[0]).days
        calmar = 0.0
        if days > 0 and max_drawdown != 0:
            ratio = self.equity.iloc[-1] / self.initial_capital
            if ratio > 0:
                annual_return = ratio ** (365.0 / days) - 1
                calmar = annual_return / abs(max_drawdown_pct / 100)

        # 总收益率
        total_return_pct = (
            (self.equity.iloc[-1] / self.initial_capital - 1) * 100
        )

        self._stats = {
            'total_trades': total_trades,
            'wins': win_count,
            'losses': loss_count,
            'win_rate': win_rate,
            'total_pnl': total_pnl,
            'total_return_pct': total_return_pct,
            'avg_pnl': avg_pnl,
            'avg_win': avg_win,
            'avg_loss': avg_loss,
            'max_win': df['pnl'].max(),
            'max_loss': df['pnl'].min(),
            'profit_factor': profit_factor,
            'payoff_ratio': payoff_ratio,
            'max_drawdown': max_drawdown,
            'max_drawdown_pct': max_drawdown_pct,
            'sharpe': sharpe,
            'sortino': sortino,
            'calmar': calmar,
            'initial_capital': self.initial_capital,
            'final_equity': self.equity.iloc[-1],
        }

        # Greeks 分解 (可选)
        if self.greeks_history is not None and not self.greeks_history.empty:
            gh = self.greeks_history
            for greek in ['delta', 'gamma', 'theta', 'vega']:
                if greek in gh.columns:
                    self._stats[f'avg_{greek}'] = gh[greek].mean()
                    self._stats[f'max_abs_{greek}'] = gh[greek].abs().max()

        return self._stats

    @property
    def stats(self) -> Dict:
        """获取计算结果 (如未计算则自动触发)"""
        if not self._stats:
            self.compute()
        return self._stats

    def print_report(self, title: str = '期权回测报告') -> None:
        """打印汇总报告"""
        s = self.stats
        if s['total_trades'] == 0:
            print(f"\n{title}: 无交易记录")
            return

        print(f"\n{'═' * 70}")
        print(f"  {title}")
        print(f"{'═' * 70}")

        print(f"\n  ── 基础 ──")
        print(f"  交易笔数:   {s['total_trades']}")
        print(f"  胜率:       {s['win_rate']:.1f}% ({s['wins']} 胜 / {s['losses']} 负)")
        print(f"  盈亏比:     {s['payoff_ratio']:.2f}")
        print(f"  利润因子:   {s['profit_factor']:.2f}")

        print(f"\n  ── 收益 ──")
        print(f"  总 PnL:     ${s['total_pnl']:,.2f}")
        print(f"  总收益率:   {s['total_return_pct']:.1f}%")
        print(f"  平均每笔:   ${s['avg_pnl']:,.2f}")
        print(f"  最大单笔赚: ${s['max_win']:,.2f}")
        print(f"  最大单笔亏: ${s['max_loss']:,.2f}")

        print(f"\n  ── 风险 ──")
        print(f"  最大回撤:   ${s['max_drawdown']:,.2f} ({s['max_drawdown_pct']:.1f}%)")
        print(f"  Sharpe:     {s['sharpe']:.2f}")
        print(f"  Sortino:    {s['sortino']:.2f}")
        print(f"  Calmar:     {s['calmar']:.2f}")

        print(f"\n  ── 资金 ──")
        print(f"  初始资金:   ${s['initial_capital']:,.2f}")
        print(f"  最终权益:   ${s['final_equity']:,.2f}")

        # Greeks 均值
        if 'avg_delta' in s:
            print(f"\n  ── Greeks 均值 ──")
            for greek in ['delta', 'gamma', 'theta', 'vega']:
                avg_key = f'avg_{greek}'
                max_key = f'max_abs_{greek}'
                if avg_key in s:
                    print(f"  {greek.capitalize():8} 均值={s[avg_key]:+.4f}  "
                          f"最大|{greek}|={s[max_key]:.4f}")

        print(f"\n{'═' * 70}\n")

    def to_dataframe(self) -> pd.DataFrame:
        """导出交易明细 DataFrame"""
        return self.trades_df.copy()

    def __repr__(self) -> str:
        s = self.stats
        return (f"BacktestStats(trades={s['total_trades']}, "
                f"pnl=${s['total_pnl']:,.0f}, "
                f"wr={s['win_rate']:.0f}%, "
                f"sharpe={s['sharpe']:.2f})")
