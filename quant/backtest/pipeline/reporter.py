"""
统一回测报告器 (Unified Backtest Reporter)
=========================================
为模块化管道回测提供标准工业级看板与 Markdown 报告输出。
包含:
  1. 核心指标概览与基准穿透对照卡 (Baseline Parity Card)
  2. 门禁状态与分期明细表 (Period Breakdown)
  3. 标的维度盈亏与贡献分解 (Symbol Attribution)
  4. 出场类型与微观行为审计 (Exit Types Distribution)
"""
import os
from datetime import datetime, timezone
from typing import Dict, List, Optional, Any
import numpy as np
import pandas as pd

from quant.backtest.pipeline.types import BacktestResult, BacktestTrade


# 历史定档数值保留追溯；T-BT-01 修正时序后不可当作同口径基准。
OFFICIAL_BASELINE = {
    "name": "Official Plan C Baseline",
    "total_ret_pct": 28.58,
    "mdd_pct": -4.12,
    "total_trades": 76,
    "win_rate_pct": 63.2,
    "profit_factor": 2.38,
    "final_equity": 642.88,
}


class BacktestReporter:
    """标准回测报告器服务"""

    def __init__(
        self,
        result: BacktestResult,
        experiment_id: Optional[str] = None,
        name: Optional[str] = None,
    ):
        self.result = result
        self.experiment_id = experiment_id
        self.name = name

    def generate_console_report(self) -> str:
        """生成面向控制台终端的纯文本富看板报告"""
        lines = []
        sep_double = "=" * 84
        sep_single = "-" * 84

        lines.append("")
        lines.append(sep_double)
        lines.append(f"  【XNLH 工业级量化回测综合看板】")
        if self.experiment_id:
            lines.append(f"  实验标识: {self.experiment_id} ({self.name or '未命名'})")
        if self.result.config_fingerprint:
            lines.append(f"  配置签名: {self.result.config_fingerprint}")

        ops = self.result.operator_names
        lines.append(
            f"  算子拓扑: [U] {ops.get('universe', '-')} | "
            f"[G] {ops.get('gate', '-')} | "
            f"[S] {ops.get('signal', '-')} | "
            f"[E] {ops.get('exit', '-')}"
        )
        lines.append(sep_single)

        # 1. 核心指标概览
        lines.append(f"  门禁采样: {self.result.run_config.get('gate_schedule', '未记录')}；历史行情重建不等同于历史实盘状态")
        for period in self.result.periods:
            incomplete = {symbol: item.get('observed_end') for symbol, item in period.data_coverage.get('assets', {}).items()
                          if item.get('ends_before_window')}
            if incomplete:
                lines.append(f"  未完整覆盖: Period {period.period_idx} 请求截止 {period.data_coverage.get('requested_end')}；各标的实际截止 {incomplete}")
        lines.append("  [1] 核心绩效指标 (Performance Overview)")
        lines.append(
            f"    初始本金:   ${self.result.initial_capital:<10.2f} | "
            f"期末净值:   ${self.result.final_equity:<10.2f} | "
            f"净收益率:   {self.result.total_ret_pct:+6.2f}%"
        )
        lines.append(
            f"    最大回撤:   {self.result.mdd_pct:6.2f}%     | "
            f"总交易数:   {self.result.total_trades:<6d} 笔  | "
            f"真实胜率:   {self.result.win_rate_pct:5.1f}%"
        )
        # 期望收益安全计算 (防 NaN 崩溃)
        win_rate_ratio = self.result.win_rate_pct / 100.0 if np.isfinite(self.result.win_rate_pct) else 0.0
        exp_ret = self.result.avg_win_pct * win_rate_ratio - abs(self.result.avg_loss_pct) * (1.0 - win_rate_ratio)
        exp_ret_val = exp_ret if np.isfinite(exp_ret) else 0.0

        lines.append(
            f"    获利因子:   {self.result.profit_factor:<10.2f} | "
            f"盈亏比:     {self.result.payoff_ratio:<10.2f} | "
            f"期望收益:   {exp_ret_val:+6.2f}%"
        )
        lines.append(
            f"    平均盈利:   {self.result.avg_win_pct:+6.2f}%     | "
            f"平均亏损:   {-abs(self.result.avg_loss_pct):+6.2f}%"
        )
        lines.append(sep_single)

        # 2. 官方基准对照卡 (Baseline Parity Card)
        lines.append("  [2] 历史定档参考 (不同口径，差值不代表策略改进)")
        diff_ret = self.result.total_ret_pct - OFFICIAL_BASELINE["total_ret_pct"]
        diff_mdd = self.result.mdd_pct - OFFICIAL_BASELINE["mdd_pct"]
        diff_trd = self.result.total_trades - OFFICIAL_BASELINE["total_trades"]
        diff_wr = self.result.win_rate_pct - OFFICIAL_BASELINE["win_rate_pct"]

        lines.append(f"    指标               当前实验           官方基线 (Plan C)   差异 (Δ)")
        lines.append(f"    总收益率           {self.result.total_ret_pct:+7.2f}%          {OFFICIAL_BASELINE['total_ret_pct']:+7.2f}%            {diff_ret:+7.2f}%")
        lines.append(f"    最大回撤 (MDD)     {self.result.mdd_pct:7.2f}%           {OFFICIAL_BASELINE['mdd_pct']:7.2f}%            {diff_mdd:+7.2f}%")
        lines.append(f"    交易笔数           {self.result.total_trades:7d} 笔         {OFFICIAL_BASELINE['total_trades']:7d} 笔           {diff_trd:+7d} 笔")
        lines.append(f"    胜率               {self.result.win_rate_pct:7.1f}%          {OFFICIAL_BASELINE['win_rate_pct']:7.1f}%            {diff_wr:+7.1f}%")
        lines.append(sep_single)

        # 3. 分期明细与门禁拦截状态 (Period Breakdown)
        lines.append("  [3] 分期推进与门禁状态 (Period Breakdown)")
        lines.append(f"    {'分期':<10} | {'起始时间':<12} | {'期收益':<9} | {'期末净值':<9} | {'交易数':<6} | {'门禁执行状态'}")
        lines.append(f"    {'-'*10}-|-{'-'*12}-|-{'-'*9}-|-{'-'*9}-|-{'-'*6}-|-{'-'*24}")
        for p in self.result.periods:
            dt_str = p.eval_date.strftime('%Y-%m-%d') if hasattr(p.eval_date, 'strftime') else str(p.eval_date)[:10]
            lines.append(
                f"    {f'Period {p.period_idx}':<10} | "
                f"{dt_str:<12} | "
                f"{p.period_ret * 100.0:+8.2f}% | "
                f"${p.cumulative_equity:<8.2f} | "
                f"{p.total_trades:<6d} | "
                f"{p.gate_decision.reason}"
            )
        lines.append(sep_single)

        # 4. 标的维度贡献与盈亏分解 (Symbol Attribution)
        if self.result.trades:
            sym_stats = self._calc_symbol_attribution()
            lines.append("  [4] 核心标的盈亏分布 (Top Symbols Attribution)")
            lines.append(f"    {'标的代码':<10} | {'交易数':<6} | {'胜率':<7} | {'贡献净额 ($)':<12} | {'平均收益':<8}")
            lines.append(f"    {'-'*10}-|-{'-'*6}-|-{'-'*7}-|-{'-'*12}-|-{'-'*8}")
            for item in sym_stats[:8]:  # 显示前 8 大主要标的
                lines.append(
                    f"    {item['symbol']:<10} | "
                    f"{item['trades']:<6d} | "
                    f"{item['win_rate']:5.1f}%  | "
                    f"{item['pnl_dollar']:+11.2f}  | "
                    f"{item['avg_ret']:+7.2f}%"
                )
            lines.append(sep_single)

        # 5. 出场类型与微观行为审计 (Exit Distribution)
        if self.result.trades:
            exit_stats = self._calc_exit_distribution()
            lines.append("  [5] 出场类型与微观行为审计 (Exit Distribution)")
            lines.append(f"    {'出场原因':<18} | {'笔数':<6} | {'占比':<7} | {'胜率':<7} | {'平均收益'}")
            lines.append(f"    {'-'*18}-|-{'-'*6}-|-{'-'*7}-|-{'-'*7}-|-{'-'*10}")
            for item in exit_stats:
                lines.append(
                    f"    {item['exit_type']:<18} | "
                    f"{item['count']:<6d} | "
                    f"{item['ratio']:5.1f}%  | "
                    f"{item['win_rate']:5.1f}%  | "
                    f"{item['avg_ret']:+8.2f}%"
                )
            lines.append(sep_single)

        lines.append(sep_double)
        lines.append("")
        return "\n".join(lines)

    def export_markdown_report(self, output_path: str, title: str = "XNLH 回测实验报告") -> str:
        """导出详细的标准 Markdown 报告"""
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

        ops = self.result.operator_names
        diff_ret = self.result.total_ret_pct - OFFICIAL_BASELINE["total_ret_pct"]
        diff_mdd = self.result.mdd_pct - OFFICIAL_BASELINE["mdd_pct"]
        diff_trd = self.result.total_trades - OFFICIAL_BASELINE["total_trades"]
        diff_wr = self.result.win_rate_pct - OFFICIAL_BASELINE["win_rate_pct"]

        md_content = f"""# {title}

> 生成时间: `{now_str}`  
> 配置签名: `{self.result.config_fingerprint or 'N/A'}`

---

## 1. 算子流水线配置

| 阶段 | 算子名称 | 说明 |
| :--- | :--- | :--- |
| **选池 (Universe)** | `{ops.get('universe', '-')}` | 动态资产筛选池 |
| **门禁 (Gate)** | `{ops.get('gate', '-')}` | 宏观大盘与波动过滤 |
| **信号 (Signal)** | `{ops.get('signal', '-')}` | 开仓触发逻辑 |
| **出场 (Exit)** | `{ops.get('exit', '-')}` | 状态机/微观防线 |

---

## 2. 核心绩效与历史定档参考

历史 +28.58% 使用旧决策时间与门禁行为；本表差值不可作为同数据、同口径的策略改进证据。

| 评估指标 | 当前实验 | 官方基线 (Plan C) | 相对差异 (Δ) |
| :--- | :--- | :--- | :--- |
| **总收益率** | **{self.result.total_ret_pct:+.2f}%** | +28.58% | **{diff_ret:+.2f}%** |
| **期末净值** | **${self.result.final_equity:.2f}** | $642.88 | ${self.result.final_equity - OFFICIAL_BASELINE['final_equity']:+.2f} |
| **最大回撤 (MDD)** | **{self.result.mdd_pct:.2f}%** | -4.12% | **{diff_mdd:+.2f}%** |
| **总成交笔数** | **{self.result.total_trades} 笔** | 76 笔 | {diff_trd:+d} 笔 |
| **胜率 (Win Rate)** | **{self.result.win_rate_pct:.1f}%** | 63.2% | {diff_wr:+.1f}% |
| **获利因子 (PF)** | **{self.result.profit_factor:.2f}** | 2.38 | {self.result.profit_factor - OFFICIAL_BASELINE['profit_factor']:+.2f} |
| **盈亏比 (Payoff)** | **{self.result.payoff_ratio:.2f}** | 1.39 | - |

---

## 3. 分期明细与门禁拦截状态

| 分期编号 | 起始日期 | 期收益率 | 期末资金 | 成交笔数 | 门禁状态 |
| :--- | :--- | :--- | :--- | :--- | :--- |
"""
        for p in self.result.periods:
            dt_str = p.eval_date.strftime('%Y-%m-%d') if hasattr(p.eval_date, 'strftime') else str(p.eval_date)[:10]
            reason_str = p.gate_decision.reason if p.gate_decision else "PASS"
            md_content += f"| Period {p.period_idx} | {dt_str} | {p.period_ret * 100.0:+.2f}% | ${p.cumulative_equity:.2f} | {p.total_trades} 笔 | `{reason_str}` |\n"

        if self.result.trades:
            md_content += "\n---\n\n## 4. 标的维度盈亏分布 (Top Symbols)\n\n"
            md_content += "| 标的代码 | 交易笔数 | 胜率 | 累计盈亏金额 ($) | 平均收益率 |\n"
            md_content += "| :--- | :--- | :--- | :--- | :--- |\n"
            for s in self._calc_symbol_attribution():
                md_content += f"| {s['symbol']} | {s['trades']} | {s['win_rate']:.1f}% | ${s['pnl_dollar']:+.2f} | {s['avg_ret']:+.2f}% |\n"

            md_content += "\n---\n\n## 5. 出场类型与微观行为审计\n\n"
            md_content += "| 出场类型 | 笔数 | 占比 | 胜率 | 平均单笔收益 |\n"
            md_content += "| :--- | :--- | :--- | :--- | :--- |\n"
            for e in self._calc_exit_distribution():
                md_content += f"| `{e['exit_type']}` | {e['count']} | {e['ratio']:.1f}% | {e['win_rate']:.1f}% | {e['avg_ret']:+.2f}% |\n"

        md_content += f"\n门禁采样：`{self.result.run_config.get('gate_schedule', '未记录')}`。历史行情重建不等同于历史实盘状态。\n"
        for period in self.result.periods:
            for symbol, item in period.data_coverage.get('assets', {}).items():
                if item.get('ends_before_window'):
                    md_content += f"\n- 未完整覆盖：Period {period.period_idx} / {symbol}，请求截止 `{period.data_coverage.get('requested_end')}`，实际截止 `{item.get('observed_end')}`。\n"
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(md_content)

        return os.path.abspath(output_path)

    def _calc_symbol_attribution(self) -> List[Dict[str, Any]]:
        """按标的聚合交易统计"""
        if not self.result.trades:
            return []

        df_trades = pd.DataFrame([
            {
                'symbol': t.symbol,
                'pnl_pct': t.pnl_pct,
                'capital_return': t.capital_return,
                'is_win': 1 if t.pnl_pct > 0 else 0,
            }
            for t in self.result.trades
        ])

        summary = []
        for sym, grp in df_trades.groupby('symbol'):
            n = len(grp)
            wr = (grp['is_win'].sum() / n) * 100.0 if n > 0 else 0.0
            # Period allocations and compounded starting capital determine dollar contribution.
            attributed = [period.asset_pnl[sym] for period in self.result.periods if sym in period.asset_pnl]
            pnl_dlr = float(sum(attributed)) if attributed else float('nan')
            raw_avg = grp['pnl_pct'].mean()
            avg_r = float(raw_avg * 100.0) if pd.notna(raw_avg) else 0.0
            summary.append({
                'symbol': sym,
                'trades': n,
                'win_rate': wr,
                'pnl_dollar': pnl_dlr,
                'avg_ret': avg_r,
            })

        summary.sort(key=lambda x: x['pnl_dollar'], reverse=True)
        return summary

    def _calc_exit_distribution(self) -> List[Dict[str, Any]]:
        """按出场原因聚合统计"""
        if not self.result.trades:
            return []

        total = len(self.result.trades)
        df_trades = pd.DataFrame([
            {
                'exit_type': t.exit_type,
                'pnl_pct': t.pnl_pct,
                'is_win': 1 if t.pnl_pct > 0 else 0,
            }
            for t in self.result.trades
        ])

        summary = []
        for etype, grp in df_trades.groupby('exit_type'):
            cnt = len(grp)
            ratio = (cnt / total) * 100.0
            wr = (grp['is_win'].sum() / cnt) * 100.0 if cnt > 0 else 0.0
            raw_avg = grp['pnl_pct'].mean()
            avg_r = float(raw_avg * 100.0) if pd.notna(raw_avg) else 0.0
            summary.append({
                'exit_type': etype,
                'count': cnt,
                'ratio': ratio,
                'win_rate': wr,
                'avg_ret': avg_r,
            })

        summary.sort(key=lambda x: x['count'], reverse=True)
        return summary
