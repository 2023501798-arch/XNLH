"""
模块化回测管道调度引擎 (PipelineBacktestEngine)
==============================================
调度四阶段算子管道 (Universe -> Gate -> Signal -> Exit)，
支持滚动窗口盲测、多标的组合等权/加权聚合、时序防前视切片及指标计算。
"""
import copy
import os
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
from quant.backtest.pipeline.provenance import fingerprint, operator_config, frame_manifest, file_manifest, code_manifest, source_versions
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
        db_path_universe: Optional[str] = None,
        gate_refresh_hours: Optional[int] = None,
        gate_refresh_offset_hours: float = 0.0,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        data_dir: Optional[str] = None,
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
        self.db_path_universe = db_path_universe
        self.catalog = catalog
        self.context = context
        self.data_dir = data_dir
        if not np.isfinite(initial_capital) or initial_capital <= 0:
            raise ValueError('initial_capital 必须为有限正数')
        if any(not isinstance(value, int) or value <= 0 for value in (pool_size, forward_days, rotation_days, warmup_bars)):
            raise ValueError('pool_size / forward_days / rotation_days / warmup_bars 必须为正整数')
        if gate_refresh_hours is not None and (not isinstance(gate_refresh_hours, int) or gate_refresh_hours <= 0):
            raise ValueError('gate_refresh_hours 必须为正整数或 None')
        if not np.isfinite(gate_refresh_offset_hours) or gate_refresh_offset_hours < 0:
            raise ValueError('gate_refresh_offset_hours 必须为有限非负数')
        self.gate_refresh_hours = gate_refresh_hours
        self.gate_refresh_offset_hours = gate_refresh_offset_hours
        self.start_date = pd.to_datetime(start_date, utc=True) if start_date else None
        self.end_date = pd.to_datetime(end_date, utc=True) if end_date else None
        if self.start_date is not None and self.end_date is not None and self.start_date > self.end_date:
            raise ValueError('start_date 不能晚于 end_date')

    def run(self) -> BacktestResult:
        """执行端到端管道回测"""
        # 1. 构建回测上下文
        context = self.context or BacktestContext(
            db_path_ohlcv=self.db_path_ohlcv,
            db_path_alpha=self.db_path_alpha,
            db_path_universe=self.db_path_universe,
            catalog=self.catalog,
            data_dir=self.data_dir,
        )
        context.extra.pop('breadth_asof', None)

        # 2. 准备历史评估日期并执行 U-1 贪心防重叠过滤
        source_paths = {}
        if context.db_path_ohlcv and os.path.isfile(context.db_path_ohlcv):
            source_paths['ohlcv'] = context.db_path_ohlcv
        if context.db_path_alpha and os.path.isfile(context.db_path_alpha):
            source_paths['alpha'] = context.db_path_alpha
        if context.db_path_universe and os.path.isfile(context.db_path_universe):
            source_paths['universe'] = context.db_path_universe
        gate_source = getattr(self.gate, '_db_path_alpha', None)
        if gate_source is not None and os.path.isfile(gate_source):
            source_paths['gate'] = gate_source

        # 行情数据源校验：必须具备 SQLite 文件或可用 catalog
        if not context.db_path_ohlcv and context.catalog is None:
            raise FileNotFoundError("未配置行情数据源: 缺少 db_path_ohlcv 且无可用 catalog")

        initial_versions = source_versions(source_paths.values())
        if context.eval_df is None:
            if not context.db_path_universe or not os.path.isfile(context.db_path_universe):
                raise FileNotFoundError(f"回测评估数据源不存在: universe.db={context.db_path_universe}")
            context.eval_df = rb.load_eval_data(context.db_path_universe)
        if context.eval_df.empty:
            raise ValueError(f'回测评估日为空: source={context.db_path_universe}')
        files = {}
        sources = {}
        for key, path in source_paths.items():
            resolved = os.path.realpath(path)
            if resolved not in files:
                files[resolved] = file_manifest(path)
                wal = resolved + '-wal'
                if os.path.exists(wal):
                    files[resolved]['wal'] = file_manifest(wal)
            sources[key] = files[resolved]
        if context.catalog is not None:
            sources['catalog'] = {
                'type': 'duckdb_catalog',
                'base_dir': os.path.realpath(context.catalog.base_dir),
            }
        data_manifest = {'evaluation': frame_manifest(context.eval_df), 'ohlcv': {}, 'sources': sources}
        data_manifest['code'] = code_manifest()
        eval_dates_all = sorted(context.eval_df['eval_date'].unique())
        eval_dates_all = [pd.to_datetime(ed, utc=True) for ed in eval_dates_all
                          if (self.start_date is None or pd.to_datetime(ed, utc=True) >= self.start_date)
                          and (self.end_date is None or pd.to_datetime(ed, utc=True) <= self.end_date)]
        if not eval_dates_all:
            raise ValueError('指定日期范围内没有可用评估日')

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

        for ed in eval_dates:
            # --- Phase 1: 选池 ---
            pool = self.universe.select(eval_date=ed, context=context, pool_size=self.pool_size)
            if len(pool) < self.pool_size:
                # 候选不足跳过
                continue
            p_idx = len(all_periods) + 5
            weights = {asset.symbol: float(asset.weight) for asset in pool}
            if len(weights) != len(pool) or any(not np.isfinite(w) or w < 0 for w in weights.values()) or sum(weights.values()) > 1 + 1e-12:
                raise ValueError(f"无效组合权重: eval_date={ed}, weights={weights}")

            # --- Phase 2: 门禁评估 ---
            decision = self.gate.evaluate(eval_date=ed, universe=pool, context=context)

            start_ts_ms = int(ed.timestamp() * 1000)
            end_ts_ms = int((ed + pd.Timedelta(days=self.forward_days)).timestamp() * 1000)

            gate_history = [{'asof': pd.to_datetime(ed, utc=True).isoformat(), 'passed': decision.passed,
                             'reason': decision.reason, 'metadata': decision.metadata}]
            if self.gate_refresh_hours is not None:
                origin = pd.to_datetime(ed, utc=True).normalize() + pd.Timedelta(hours=self.gate_refresh_offset_hours)
                ticks = pd.date_range(origin, pd.to_datetime(end_ts_ms, unit='ms', utc=True),
                                      freq=pd.Timedelta(hours=self.gate_refresh_hours), inclusive='left')
                for tick in ticks:
                    if tick <= pd.to_datetime(ed, utc=True):
                        continue
                    state = self.gate.evaluate(tick, pool, context)
                    gate_history.append({'asof': tick.isoformat(), 'passed': state.passed,
                                         'reason': state.reason, 'metadata': state.metadata})

            if not any(item['passed'] for item in gate_history):
                # 门禁阻断，当期收益归零，资金不变化
                all_bar_equity.append(np.array([portfolio_equity, portfolio_equity]))
                all_bar_timestamps.extend([pd.to_datetime(start_ts_ms, unit='ms', utc=True),
                                           pd.to_datetime(end_ts_ms, unit='ms', utc=True) - pd.Timedelta(hours=1)])
                all_periods.append(PeriodResult(
                    period_idx=p_idx,
                    eval_date=ed,
                    gate_decision=decision,
                    selected_assets=pool,
                    period_ret=0.0,
                    cumulative_equity=portfolio_equity,
                    total_trades=0,
                    trades=[],
                    gate_history=gate_history,
                ))
                continue

            # --- Phase 3 & 4: 信号生成与出场模拟 ---
            sym_results = []
            period_trades = []
            coverage = {'requested_end': pd.to_datetime(end_ts_ms, unit='ms', utc=True).isoformat(), 'assets': {}}

            for asset in pool:
                sym = asset.symbol
                if weights[sym] == 0:
                    continue
                ohlcv = context.get_ohlcv(sym)
                coverage['assets'][sym] = {'bars': 0, 'observed_end': None, 'ends_before_window': True}
                if sym not in data_manifest['ohlcv']:
                    data_manifest['ohlcv'][sym] = frame_manifest(ohlcv)
                    data_manifest['ohlcv'][sym]['source'] = context.extra.get('ohlcv_sources', {}).get(f'{sym}_1h', 'in-memory')
                if ohlcv.empty or len(ohlcv) < 150:
                    continue

                # 窗口数据与 Warmup 切片
                df_win = ohlcv[(ohlcv['ts'] >= start_ts_ms) & (ohlcv['ts'] < end_ts_ms)].copy()
                last_close = pd.to_datetime(int(df_win['ts'].max()), unit='ms', utc=True) + pd.Timedelta(hours=1) if not df_win.empty else None
                coverage['assets'][sym] = {'bars': len(df_win), 'observed_end': last_close.isoformat() if last_close is not None else None,
                                           'ends_before_window': last_close is None or last_close.value // 10**6 < end_ts_ms}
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

                if self.gate_refresh_hours is not None:
                    # Apply state at each execution bar, without rewriting the strategy signal.
                    states = pd.Series([item['passed'] for item in gate_history],
                                       index=pd.to_datetime([item['asof'] for item in gate_history], utc=True))
                    d = d.copy()
                    d['entry_allowed'] = states.reindex(d.index, method='ffill').fillna(False).astype(bool)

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

            if not sym_results:
                all_bar_equity.append(np.array([portfolio_equity, portfolio_equity]))
                all_bar_timestamps.extend([pd.to_datetime(start_ts_ms, unit='ms', utc=True),
                                           pd.to_datetime(end_ts_ms, unit='ms', utc=True) - pd.Timedelta(hours=1)])
                all_periods.append(PeriodResult(
                    period_idx=p_idx,
                    eval_date=ed,
                    gate_decision=GateDecision(passed=False, reason="NO_DATA"),
                    selected_assets=pool,
                    period_ret=0.0,
                    cumulative_equity=portfolio_equity,
                    total_trades=0,
                    trades=[],
                    gate_history=gate_history,
                    data_coverage=coverage,
                ))
                continue

            # 各标的持有本期分配的资金；未交易资金留现金，不虚构逐 bar 再平衡。
            all_eq = {r['symbol']: r['eq'] for r in sym_results}
            all_idx = None
            for eq in all_eq.values():
                if all_idx is None:
                    all_idx = eq.index
                else:
                    all_idx = all_idx.union(eq.index)

            if all_idx is None or len(all_idx) < 5:
                continue

            all_idx = all_idx.sort_values()
            portfolio_curve = pd.Series(1.0, index=all_idx)
            for symbol, eq in all_eq.items():
                aligned = eq.reindex(all_idx).ffill().fillna(1.0)
                if not np.isfinite(aligned).all() or (aligned < 0).any():
                    raise ValueError(f"无效净值: symbol={symbol}, eval_date={ed}")
                portfolio_curve += weights[symbol] * (aligned - 1.0)

            week_eq = portfolio_curve.values
            week_ret = float(week_eq[-1] - 1.0)
            bar_level_equity = portfolio_equity * week_eq
            asset_pnl = {symbol: float(portfolio_equity * weights[symbol] * (eq.iloc[-1] - 1))
                         for symbol, eq in all_eq.items()}
            all_bar_equity.append(bar_level_equity)
            all_bar_timestamps.extend(list(all_idx))
            portfolio_equity *= (1.0 + week_ret)
            all_trades_raw.extend(period_trades)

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
                gate_history=gate_history,
                data_coverage=coverage,
                asset_pnl=asset_pnl,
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
            full_ts = [first_dt.strftime('%Y-%m-%d %H:%M:%S')] + [pd.to_datetime(t, utc=True).strftime('%Y-%m-%d %H:%M:%S') for t in all_bar_timestamps]
        elif len(all_bar_timestamps) == len(bar_eq):
            full_ts = [pd.to_datetime(t, utc=True).strftime('%Y-%m-%d %H:%M:%S') for t in all_bar_timestamps]
        else:
            anchor = pd.to_datetime(eval_dates[0], utc=True) if eval_dates else pd.Timestamp('1970-01-01', tz='UTC')
            end = pd.to_datetime(eval_dates[-1], utc=True) + pd.Timedelta(days=self.forward_days) if eval_dates else anchor + pd.Timedelta(hours=1)
            full_ts = [anchor.strftime('%Y-%m-%d %H:%M:%S'), end.strftime('%Y-%m-%d %H:%M:%S')]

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
        run_config = {
            'version': 'backtest-causal-v1',
            'operators': {key: operator_config(op) for key, op in {
                'universe': self.universe, 'gate': self.gate,
                'signal': self.signal, 'exit': self.exit}.items()},
            'schedule': {'initial_capital': self.initial_capital, 'pool_size': self.pool_size,
                         'forward_days': self.forward_days, 'rotation_days': self.rotation_days,
                         'warmup_bars': self.warmup_bars,
                         'eval_dates': [pd.Timestamp(ed).isoformat() for ed in eval_dates]},
            'actual_backend': getattr(self.exit, 'last_backend', self.backend),
            'aggregation': 'fixed-capital-sleeves',
            'gate_schedule': 'rotation-start',
            'gate_refresh_hours': self.gate_refresh_hours,
            'gate_refresh_offset_hours': self.gate_refresh_offset_hours,
            'gate_source_policy': 'historical-bars-universe' if type(self.gate).__name__ == 'BreadthGateOperator' else 'operator-defined',
        }
        if self.gate_refresh_hours is not None:
            run_config['gate_schedule'] = 'scheduled-entry-only'
        final_versions = source_versions(source_paths.values())
        if final_versions != initial_versions:
            # SQLite 的空 WAL 生命周期/只读连接清理会改 mtime；内容未变不能误报。
            changed = []
            for path, recorded in files.items():
                current = file_manifest(path)
                wal = file_manifest(path + '-wal') if os.path.exists(path + '-wal') and os.path.getsize(path + '-wal') > 0 else None
                recorded_wal = recorded.get('wal')
                if recorded_wal and recorded_wal.get('size') == 0:
                    recorded_wal = None
                if current != {key: value for key, value in recorded.items() if key != 'wal'} or wal != recorded_wal:
                    changed.append(path)
            if changed:
                raise RuntimeError(f'回测输入数据库在运行期间变化: {changed}；请使用固定离线快照重跑。')
        data_manifest['fingerprint'] = fingerprint(data_manifest)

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
            config_fingerprint=fingerprint(run_config),
            run_config=run_config,
            data_manifest=data_manifest,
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
            entry_idx=int(t.get('entry_idx', 0)),
            exit_idx=int(t.get('exit_idx', 0)),
            entry_time=entry_ts,
            exit_time=exit_ts,
            pos=int(pos_val),
            entry_price=float(t.get('entry_price', 0.0)),
            exit_price=float(t.get('exit_price', 0.0)),
            exit_type=exit_type,
            bars_held=int(t.get('bars_held', 0)),
            pnl_pct=float(pnl_val),
            capital_return=float(t.get('capital_return', 0.0)),
            mae=float(t.get('mae', 0.0)),
            mfe=float(t.get('mfe', 0.0)),
            initial_stop=float(t.get('initial_stop', 0.0)),
            funding_paid=float(t.get('funding_paid', 0.0)),
        )
