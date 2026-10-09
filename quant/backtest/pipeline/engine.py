"""
模块化回测管道调度引擎 (PipelineBacktestEngine)
==============================================
调度四阶段算子管道 (Universe -> Gate -> Signal -> Exit)，
支持滚动窗口盲测、多标的组合等权/加权聚合、时序防前视切片及指标计算。
"""
import copy
from typing import Dict, List, Optional, Any
import numpy as np
import pandas as pd

from quant.config.paths import get_db_path
from quant.backtest.pipeline.types import (
    UniverseAsset,
    GateDecision,
    BacktestTrade,
    PeriodResult,
    BacktestResult,
)
from quant.backtest.pipeline.base import (
    BacktestContext,
    BaseUniverseOperator,
    BaseGateOperator,
    BaseSignalOperator,
    BaseExitOperator,
)
from quant.backtest.presets import REAL_PARAM_HASH
import quant.universe.rolling_backtest as rb


class PipelineBacktestEngine:
    """标准流水线回测引擎"""

    def __init__(
        self,
        universe: BaseUniverseOperator,
        gate: BaseGateOperator,
        signal: BaseSignalOperator,
        exit: BaseExitOperator,
        initial_capital: float = 500.0,
        pool_size: int = 5,
        forward_days: int = 14,
        rotation_days: int = 14,
        warmup_bars: int = 200,
        db_path_ohlcv: Optional[str] = None,
        db_path_alpha: Optional[str] = None,
        catalog: Optional[Any] = None,
        context: Optional[BacktestContext] = None,
        backend: Optional[str] = None,
    ):
        self.universe = universe
        self.gate = gate
        self.signal = signal
        self.exit = exit
        if backend and hasattr(self.exit, 'backend'):
            self.exit.backend = backend.lower()
        self.backend = getattr(self.exit, 'backend', 'python')
        self.initial_capital = initial_capital
        self.pool_size = pool_size
        self.forward_days = forward_days
        self.rotation_days = rotation_days
        self.warmup_bars = warmup_bars
        self.db_path_ohlcv = db_path_ohlcv
        self.db_path_alpha = db_path_alpha
        self.catalog = catalog
        self.context = context

    def run(self) -> BacktestResult:
        """执行端到端管道回测"""
        # 1. 构建回测上下文
        context = self.context or BacktestContext(
            db_path_ohlcv=self.db_path_ohlcv,
            db_path_alpha=self.db_path_alpha,
            catalog=self.catalog,
        )

        # 2. 准备历史评估日期并执行 U-1 贪心防重叠过滤
        if context.eval_df is None:
            context.eval_df = rb.load_eval_data()
        eval_dates_all = sorted(context.eval_df['eval_date'].unique())

        min_gap_days = max(self.forward_days, self.rotation_days)
        eval_dates = []
        last_kept = None
        for ed in eval_dates_all:
            if last_kept is not None and (ed - last_kept).days < min_gap_days:
                continue
            eval_dates.append(ed)
            last_kept = ed

        # 3. 滚动逐期推进
        portfolio_equity = self.initial_capital
        all_periods: List[PeriodResult] = []
        all_trades_raw: List[Dict[str, Any]] = []
        all_bar_equity = []
        all_bar_timestamps = []

        for p_idx, ed in enumerate(eval_dates, start=5):  # 对齐官方基准 Period 5 起始标号
            # --- Phase 1: 选池 ---
            pool = self.universe.select(eval_date=ed, context=context, pool_size=self.pool_size)
            if len(pool) < self.pool_size:
                # 候选不足跳过
                continue

            # --- Phase 2: 门禁评估 ---
            decision = self.gate.evaluate(eval_date=ed, universe=pool, context=context)

            start_ts_ms = int(ed.timestamp() * 1000)
            end_ts_ms = int((ed + pd.Timedelta(days=self.forward_days)).timestamp() * 1000)

            if not decision.passed:
                # 门禁阻断，当期收益归零，资金不变化
                all_periods.append(PeriodResult(
                    period_idx=p_idx,
                    eval_date=ed,
                    gate_decision=decision,
                    selected_assets=pool,
                    period_ret=0.0,
                    cumulative_equity=portfolio_equity,
                    total_trades=0,
                    trades=[],
                ))
                continue

            # --- Phase 3 & 4: 信号生成与出场模拟 ---
            sym_results = []
            period_trades = []

            for asset in pool:
                sym = asset.symbol
                ohlcv = context.get_ohlcv(sym)
                if ohlcv.empty or len(ohlcv) < 150:
                    continue

                # 窗口数据与 Warmup 切片
                df_win = ohlcv[(ohlcv['ts'] >= start_ts_ms) & (ohlcv['ts'] < end_ts_ms)].copy()
                if len(df_win) < 24:
                    continue

                warmup = ohlcv[ohlcv['ts'] < start_ts_ms].tail(self.warmup_bars)
                if len(warmup) < 50:
                    continue

                full = pd.concat([warmup, df_win]).reset_index(drop=True)
                full['ts'] = pd.to_datetime(full['ts'].astype('int64'), unit='ms', utc=True).astype(str)

                # 阶段三: 信号生成
                sig_df = self.signal.generate(symbol=sym, ohlcv_window=full, context=context)
                if sig_df is None or len(sig_df) < 10:
                    continue

                # 窗口截断 (防前视保障)
                d = sig_df.set_index('ts')
                start_dt = pd.Timestamp(start_ts_ms, unit='ms', tz='UTC')
                end_dt = pd.Timestamp(end_ts_ms, unit='ms', tz='UTC')
                d = d[(d.index >= start_dt) & (d.index < end_dt)]
                if len(d) < 10:
                    continue

                # 阶段四: 出场状态机撮合
                stats, trades, eq = self.exit.simulate(
                    df_window=d,
                    signal_series=d['signal'],
                    sl_prices=d.get('sl_price'),
                )

                if len(eq) >= 2:
                    sym_results.append({
                        'symbol': sym,
                        'eq': eq,
                        'trades': trades,
                        'n_trades': stats['Trades'],
                        'ret': stats['TotalRet%'],
                    })
                    for t in trades:
                        t_copy = copy.deepcopy(t)
                        t_copy['symbol'] = sym
                        period_trades.append(t_copy)
                        all_trades_raw.append(t_copy)

            if not sym_results:
                all_periods.append(PeriodResult(
                    period_idx=p_idx,
                    eval_date=ed,
                    gate_decision=GateDecision(passed=False, reason="NO_DATA"),
                    selected_assets=pool,
                    period_ret=0.0,
                    cumulative_equity=portfolio_equity,
                    total_trades=0,
                    trades=[],
                ))
                continue

            # --- 组合等权聚合 ---
            all_eq = {r['symbol']: r['eq'] for r in sym_results}
            all_idx = None
            for eq in all_eq.values():
                if all_idx is None:
                    all_idx = eq.index
                else:
                    all_idx = all_idx.intersection(eq.index)

            if all_idx is None or len(all_idx) < 5:
                continue

            weight = 1.0 / float(self.pool_size)
            portfolio_rets = pd.Series(0.0, index=all_idx)
            for eq in all_eq.values():
                aligned = eq.reindex(all_idx).ffill()
                portfolio_rets += weight * aligned.pct_change().fillna(0.0)

            week_eq = np.cumprod(1.0 + portfolio_rets.values)
            week_ret = float(week_eq[-1] - 1.0)
            bar_level_equity = portfolio_equity * week_eq
            all_bar_equity.append(bar_level_equity)
            all_bar_timestamps.extend(list(all_idx))
            portfolio_equity *= (1.0 + week_ret)

            # 记录周期结果
            all_periods.append(PeriodResult(
                period_idx=p_idx,
                eval_date=ed,
                gate_decision=decision,
                selected_assets=pool,
                period_ret=week_ret,
                cumulative_equity=portfolio_equity,
                total_trades=sum(r['n_trades'] for r in sym_results),
                trades=[self._dict_to_trade(t) for t in period_trades],
            ))

        # 4. 指标统计
        total_ret_pct = (portfolio_equity - self.initial_capital) / self.initial_capital * 100.0

        if all_bar_equity:
            bar_eq = np.concatenate([np.array([self.initial_capital])] + all_bar_equity)
        else:
            bar_eq = np.array([self.initial_capital, portfolio_equity])
        peak_bar = np.maximum.accumulate(bar_eq)
        mdd_pct = float(((bar_eq - peak_bar) / peak_bar).min() * 100.0)

        n_trades = len(all_trades_raw)
        win_trades = [t for t in all_trades_raw if t.get('capital_return', 0) > 0]
        loss_trades = [t for t in all_trades_raw if t.get('capital_return', 0) < 0]
        win_rate = (len(win_trades) / n_trades * 100.0) if n_trades > 0 else 0.0

        tot_win = sum(t.get('capital_return', 0) for t in win_trades)
        tot_loss = abs(sum(t.get('capital_return', 0) for t in loss_trades))
        pf = (tot_win / tot_loss) if tot_loss > 0 else 0.0

        avg_win = (tot_win / len(win_trades) * 100.0) if win_trades else 0.0
        avg_loss = (tot_loss / len(loss_trades) * 100.0) if loss_trades else 0.0
        payoff = (avg_win / avg_loss) if avg_loss > 0 else 0.0

        # 构建对齐的绝对时间序列 (首点对齐至首个周期起点前一小时)
        if all_bar_timestamps and len(all_bar_timestamps) == len(bar_eq) - 1:
            first_dt = pd.to_datetime(all_bar_timestamps[0], utc=True) - pd.Timedelta(hours=1)
            full_ts = [str(first_dt)] + [str(t) for t in all_bar_timestamps]
        elif len(all_bar_timestamps) == len(bar_eq):
            full_ts = [str(t) for t in all_bar_timestamps]
        else:
            full_ts = [f"bar_{i}" for i in range(len(bar_eq))]

        # 构建净值曲线 DataFrame
        eq_df = pd.DataFrame({
            'timestamp': full_ts,
            'equity': bar_eq,
            'peak': peak_bar,
            'drawdown_pct': ((bar_eq - peak_bar) / peak_bar) * 100.0,
        })

        all_trades_obj = [self._dict_to_trade(t) for t in all_trades_raw]

        operator_names = {
            'universe': self.universe.name,
            'gate': self.gate.name,
            'signal': self.signal.name,
            'exit': self.exit.name,
        }

        return BacktestResult(
            initial_capital=self.initial_capital,
            final_equity=portfolio_equity,
            total_ret_pct=total_ret_pct,
            mdd_pct=mdd_pct,
            total_trades=n_trades,
            win_rate_pct=win_rate,
            profit_factor=pf,
            payoff_ratio=payoff,
            avg_win_pct=avg_win,
            avg_loss_pct=avg_loss,
            periods=all_periods,
            trades=all_trades_obj,
            equity_curve=eq_df,
            operator_names=operator_names,
            config_fingerprint=REAL_PARAM_HASH,
        )

    def _dict_to_trade(self, t: Dict[str, Any]) -> BacktestTrade:
        """字典转换为强类型 BacktestTrade (深度兼容 Python 与 Rust 字典键名)"""
        raw_et = t.get('entry_time')
        raw_xt = t.get('exit_time')
        entry_ts = pd.to_datetime(raw_et, utc=True) if raw_et is not None else None
        exit_ts = pd.to_datetime(raw_xt, utc=True) if raw_xt is not None else None

        pos_val = t.get('pos')
        if pos_val is None:
            pos_val = t.get('direction', 1)

        exit_type = t.get('exit_type') or t.get('exit_reason', 'unknown')
        pnl_val = t.get('pnl_pct')
        if pnl_val is None:
            pnl_val = t.get('net_return', 0.0)

        return BacktestTrade(
            symbol=t.get('symbol', 'UNKNOWN'),
            entry_idx=t.get('entry_idx', 0),
            exit_idx=t.get('exit_idx', 0),
            entry_time=entry_ts,
            exit_time=exit_ts,
            pos=pos_val,
            entry_price=t.get('entry_price', 0.0),
            exit_price=t.get('exit_price', 0.0),
            exit_type=exit_type,
            bars_held=t.get('bars_held', 0),
            pnl_pct=pnl_val,
            capital_return=t.get('capital_return', 0.0),
            mae=t.get('mae', 0.0),
            mfe=t.get('mfe', 0.0),
            initial_stop=t.get('initial_stop', 0.0),
            funding_paid=t.get('funding_paid', 0.0),
        )
