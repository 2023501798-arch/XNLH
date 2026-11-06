"""
入场时机变体回测驱动 (E-01a / E-01b / E-02 + 控制组 C-00)
=========================================================
规格: quant/research/REGISTRY.md §一.3 (2026-11-06 冻结, 冻结后不改阈值再跑)。

四臂共用控制变量 (与 quant/scripts/run_modular_backtest.py CLI 默认逐项一致):
    选池 MomentumV2UniverseOperator(min_evals=2) / 门禁 BreadthGateOperator /
    出场 PlanCExitOperator(backend='python') / capital=500 / pool=5 /
    forward_days=14 / rotation_days=14 / warmup_bars=200。
唯一变量是开仓信号函数:
    C-00  控制组 — 生产同源 BreakoutSignalOperator (调用 build_breakout_opening_signal 原样, 不改一行)
    E-01a 允许 13:00 首根作信号 bar; 突破基准改锚前一交易日整段 session 的 max(high)/min(low)
    E-01b 允许 13:00 首根作信号 bar; 突破基准改锚前一交易日 session 最后一根 bar (含 EOD) 的 close
    E-02  入场窗口不变; 触发从收盘确认提前为盘中触及 (high>range_high); 去 body_ratio 与 close>open; 保留 EMA9 方向

执行口径 (四臂一致, SLTPEngine 契约): 信号 bar 收盘产生 → 下一根 bar 开盘价成交。
「13:00 首根入场」= 13:00 bar 作信号 bar、14:00 开盘成交; 不存在更早的无前视成交路径。

盲测集边界: 评估日 ≤ --end (默认 2026-09-15), 14 天前向窗口闭合于 2026-09-29 00:00 UTC,
严格早于盲测集起点 2026-09-29 12:00 UTC (REGISTRY 铁律 2)。驱动在运行前后各断言一次。

已知不可证范围 (E-02): 1H 数据 + 现役引擎无法模拟「突破瞬间以触价成交」;
E-02 只测信号质量 (去过滤后的假突破成本), 不测执行优化。

用法 (WSL):
    wsl -d Ubuntu-24.04 bash -lc "cd /mnt/d/XNLH && python quant/research/entry_timing_variants_20261106.py"
"""
import sys
import argparse
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

_ROOT = Path(__file__).resolve().parents[2]
for _p in (str(_ROOT), str(_ROOT / 'quant')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from quant.backtest.pipeline import (
    PipelineBacktestEngine,
    ExperimentStore,
    BacktestReporter,
    MomentumV2UniverseOperator,
    BreadthGateOperator,
    BreakoutSignalOperator,
    CustomSignalOperator,
    PlanCExitOperator,
)
from quant.backtest.engine import check_signal_causality
from quant.trading.signal_builder import classify_session, is_us_daylight_saving

DB_OHLCV = str(_ROOT / 'data' / 'hyperliquid_1h.db')
DB_ALPHA = str(_ROOT / 'data' / 'alpha_os.db')
DB_UNIVERSE = str(_ROOT / 'quant' / 'universe' / 'universe.db')
EXPERIMENT_DB = str(_ROOT / 'data' / 'experiments.db')

BLIND_SET_START = pd.Timestamp('2026-09-29 12:00:00', tz='UTC')

# 调度口径 (与 CLI 默认一致, 四臂共用)
SCHEDULE = dict(
    initial_capital=500.0,
    pool_size=5,
    forward_days=14,
    rotation_days=14,
    warmup_bars=200,
)


# ---------------------------------------------------------------- 变体信号
def _session_plan(cur_date, is_kr, allow_first_bar):
    """每个交易日的美股/韩股 session 窗口 (与生产 signal_builder.py 同口径)。

    allow_first_bar=True 时把当日首根 session 小时加入 entry_hours
    (美股 EDT 13 / EST 14; KR 不变 — 本批变体只针对美股入场时机)。
    """
    if is_kr:
        session_hours = set(range(0, 7))
        entry_hours = [1, 2, 3]
        eod_hour = 6
    elif is_us_daylight_saving(cur_date):
        session_hours = set(range(13, 21))
        entry_hours = [14, 15, 16]
        eod_hour = 20
    else:
        session_hours = set(range(14, 22))
        entry_hours = [15, 16, 17]
        eod_hour = 21
    if allow_first_bar and not is_kr:
        entry_hours = [min(session_hours)] + entry_hours
    return session_hours, entry_hours, eod_hour


def _variant_signal(
    sym,
    ohlcv_raw,
    *,
    anchor='production',
    allow_first_bar=False,
    trigger='close_confirm',
    hold_hours=3,
    body_threshold=0.55,
    wick_threshold=0.38,
    enable_sweep=False,
):
    """生产 build_breakout_opening_signal 的受控变体。

    与生产的差异仅限三个显式开关, 其余 (EMA/body_ratio/上影下影计算、会话窗口、
    EOD 强平、has_entered_today 日桶去重、hold_hours 信号延续、SL 构造) 逐行同构:
      anchor           'production'      区间 = 当日首根 session bar (与生产一致)
                       'overnight_range' 区间 = 前一交易日整段 session 的 max(high)/min(low)
                       'prev_close'      区间 = 前一交易日 session 最后一根 bar (含 EOD) 的 close
                                           (range_high = range_low = 该收盘价)
      allow_first_bar  False = 只从第二根 session bar 起评估入场 (与生产一致);
                       True  = 当日首根也可作信号 bar (须配非 production 锚, 否则首根无法突破自身区间)
      trigger          'close_confirm' = 生产 Mode B: close>range 且 body_ratio>阈值 且 close>EMA9 且 close>open
                       'touch'         = 盘中触及: high>range (空 low<range) 且 close>EMA9;
                                          去掉 body_ratio 与 close>open (规格 §一.3 E-02)
    """
    if anchor not in ('production', 'overnight_range', 'prev_close'):
        raise ValueError(f'未知 anchor: {anchor}')
    if trigger not in ('close_confirm', 'touch'):
        raise ValueError(f'未知 trigger: {trigger}')
    if anchor == 'production' and allow_first_bar:
        raise ValueError('首根入场必须配重新锚定的基准, 否则首根无法突破自身区间 (规格 §一.3)')

    base_s = str(sym).replace('USDT', '').strip().upper()
    df = ohlcv_raw.copy()
    df['symbol'] = base_s
    df = df[df['symbol'] == base_s].copy()
    if df.empty:
        return None

    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.sort_values('ts').reset_index(drop=True)
    # P0-13: 双格式时间戳会产生重复行, 必须按 ts 列去重 (与生产一致)
    if df['ts'].duplicated().any():
        df = df[~df['ts'].duplicated(keep='last')].reset_index(drop=True)

    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date
    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    df['range_len'] = df['high'] - df['low'] + 1e-6
    df['body_len'] = abs(df['close'] - df['open'])
    df['body_ratio'] = df['body_len'] / df['range_len']
    df['lower_wick_ratio'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['range_len']
    df['upper_wick_ratio'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['range_len']

    sig = pd.Series(0, index=df.index)
    sl_prices = pd.Series(np.nan, index=df.index)

    is_kr = classify_session(base_s) == 'KR'

    # 第一遍: 逐交易日算 session 窗口与三套锚 (只用当日及更早数据, 无前视)
    day_plan = {}
    for cur_date in sorted(df['date_utc'].unique()):
        if cur_date.weekday() >= 5:
            continue
        session_hours, entry_hours, eod_hour = _session_plan(cur_date, is_kr, allow_first_bar)
        day_indices = df[df['date_utc'] == cur_date].index
        session_indices = [i for i in day_indices if df.loc[i, 'hour_utc'] in session_hours]
        if len(session_indices) < 2:
            continue
        open_idx = session_indices[0]
        session_slice = df.loc[session_indices]
        day_plan[cur_date] = {
            'session_indices': session_indices,
            'entry_hours': entry_hours,
            'eod_hour': eod_hour,
            'first_high': df.loc[open_idx, 'high'],
            'first_low': df.loc[open_idx, 'low'],
            'sess_high': session_slice['high'].max(),
            'sess_low': session_slice['low'].min(),
            'last_close': session_slice['close'].iloc[-1],
        }

    # 第二遍: 逐交易日发信号 (锚只引用前一日, 因果性由 check_signal_causality 探针复验)
    plan_dates = sorted(day_plan)
    for pos, cur_date in enumerate(plan_dates):
        plan = day_plan[cur_date]
        if anchor == 'production':
            range_high, range_low = plan['first_high'], plan['first_low']
        else:
            if pos == 0:
                continue  # 窗口内没有前一交易日, 无锚不发信号
            prev_plan = day_plan[plan_dates[pos - 1]]
            if anchor == 'overnight_range':
                range_high, range_low = prev_plan['sess_high'], prev_plan['sess_low']
            else:
                range_high = range_low = prev_plan['last_close']

        has_entered_today = False
        candidates = plan['session_indices'] if allow_first_bar else plan['session_indices'][1:]

        for idx in candidates:
            hr = df.loc[idx, 'hour_utc']

            # EOD Hard Exit (与生产一致)
            if hr >= plan['eod_hour']:
                sig.loc[idx] = 0
                continue

            if has_entered_today or hr not in plan['entry_hours']:
                continue

            cur_bar = df.loc[idx]
            prev_bar = df.loc[idx - 1] if idx >= 1 else cur_bar

            # Mode A: Liquidity Sweep (默认停用, 与生产一致保留开关)
            if enable_sweep:
                is_bull_sweep = (cur_bar['lower_wick_ratio'] > wick_threshold or prev_bar['lower_wick_ratio'] > wick_threshold) and (cur_bar['close'] > cur_bar['ema_21']) and (cur_bar['close'] > cur_bar['open'])
                is_bear_sweep = (cur_bar['upper_wick_ratio'] > wick_threshold or prev_bar['upper_wick_ratio'] > wick_threshold) and (cur_bar['close'] < cur_bar['ema_21']) and (cur_bar['close'] < cur_bar['open'])
            else:
                is_bull_sweep = False
                is_bear_sweep = False

            # Mode B / 变体触发条件
            if trigger == 'close_confirm':
                is_bull_break = (cur_bar['close'] > range_high) and (cur_bar['body_ratio'] > body_threshold) and (cur_bar['close'] > cur_bar['ema_9']) and (cur_bar['close'] > cur_bar['open'])
                is_bear_break = (cur_bar['close'] < range_low) and (cur_bar['body_ratio'] > body_threshold) and (cur_bar['close'] < cur_bar['ema_9']) and (cur_bar['close'] < cur_bar['open'])
            else:  # touch: 盘中触及即发信号, 保留 EMA9 方向过滤
                is_bull_break = (cur_bar['high'] > range_high) and (cur_bar['close'] > cur_bar['ema_9'])
                is_bear_break = (cur_bar['low'] < range_low) and (cur_bar['close'] < cur_bar['ema_9'])

            if is_bull_sweep or is_bull_break:
                dir_val = 1
                sl_val = min(cur_bar['low'], prev_bar['low']) * 0.997 if is_bull_sweep else cur_bar['open'] * 0.997
                has_entered_today = True
            elif is_bear_sweep or is_bear_break:
                dir_val = -1
                sl_val = max(cur_bar['high'], prev_bar['high']) * 1.003 if is_bear_sweep else cur_bar['open'] * 1.003
                has_entered_today = True
            else:
                continue

            # Set signal for hold_hours (与生产一致)
            for h in range(hold_hours):
                target_idx = idx + h
                if target_idx < len(df) and df.loc[target_idx, 'date_utc'] == cur_date and df.loc[target_idx, 'hour_utc'] < plan['eod_hour']:
                    sig.loc[target_idx] = dir_val
                    sl_prices.loc[target_idx] = sl_val

    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df


def signal_e01a(symbol, ohlcv_window, context=None):
    """E-01a: 13:00 首根可作信号 bar; 基准 = 前一交易日整段 session max(high)/min(low)。"""
    return _variant_signal(symbol, ohlcv_window, anchor='overnight_range',
                           allow_first_bar=True, trigger='close_confirm')


def signal_e01b(symbol, ohlcv_window, context=None):
    """E-01b: 13:00 首根可作信号 bar; 基准 = 前一交易日 session 最后一根 bar (含 EOD) close。"""
    return _variant_signal(symbol, ohlcv_window, anchor='prev_close',
                           allow_first_bar=True, trigger='close_confirm')


def signal_e02(symbol, ohlcv_window, context=None):
    """E-02: 盘中触及即发信号 (high>range_high); 去 body_ratio 与 close>open; 保留 EMA9 方向。"""
    return _variant_signal(symbol, ohlcv_window, anchor='production',
                           allow_first_bar=False, trigger='touch')


ARMS = [
    ('C-00', 'control_production_signal',
     lambda: BreakoutSignalOperator(),
     ['entry-timing', 'control'],
     'C-00 控制组: 生产同源 BreakoutSignalOperator, 不改一行'),
    ('E-01a', 'e01a_first_bar_overnight_range',
     lambda: CustomSignalOperator(signal_e01a, name='E01a FirstBarEntry(anchor=prev_session_hi_lo)'),
     ['entry-timing', 'e01a'],
     'E-01a 首根可入场, 基准=前一交易日整段 session max(high)/min(low)'),
    ('E-01b', 'e01b_first_bar_prev_close',
     lambda: CustomSignalOperator(signal_e01b, name='E01b FirstBarEntry(anchor=prev_close)'),
     ['entry-timing', 'e01b'],
     'E-01b 首根可入场, 基准=前一交易日 session 最后一根 bar close'),
    ('E-02', 'e02_touch_no_body',
     lambda: CustomSignalOperator(signal_e02, name='E02 TouchEntry(no body/close confirm)'),
     ['entry-timing', 'e02'],
     'E-02 盘中触及即发信号, 去 body_ratio 与 close>open, 保留 EMA9 方向'),
]


# ---------------------------------------------------------------- 预检与工具
def preflight(end_date):
    """只读预检: 评估日数量与盲测集边界 (不建库不写数)。"""
    if not Path(DB_UNIVERSE).is_file():
        raise FileNotFoundError(f'universe.db 不存在: {DB_UNIVERSE}')
    conn = sqlite3.connect(f'file:{DB_UNIVERSE}?mode=ro', uri=True)
    try:
        n_eval = conn.execute(
            "SELECT COUNT(DISTINCT eval_date) FROM asset_scores WHERE eval_date <= ?",
            (end_date,),
        ).fetchone()[0]
        lo, hi = conn.execute('SELECT MIN(eval_date), MAX(eval_date) FROM asset_scores').fetchone()
    finally:
        conn.close()
    if n_eval == 0:
        raise ValueError(f'评估日 ≤ {end_date} 为空; asset_scores 全量区间 {lo}..{hi}')
    blind_boundary = pd.Timestamp(f'{end_date} 00:00:00', tz='UTC') + pd.Timedelta(days=SCHEDULE['forward_days'])
    if blind_boundary >= BLIND_SET_START:
        raise ValueError(
            f'前向窗口闭合于 {blind_boundary}, 已进入盲测集 (起点 {BLIND_SET_START}); '
            f'请把 --end 提前到 {BLIND_SET_START - pd.Timedelta(days=SCHEDULE["forward_days"])} 之前')
    print(f'[preflight] asset_scores 全量 {lo}..{hi}; 评估日 ≤ {end_date}: {n_eval} 个; '
          f'前向窗口闭合于 {blind_boundary} < 盲测集起点 {BLIND_SET_START} ✓')


def _probe_symbol():
    """取行情库中 bar 数最多的标的做因果探针 (只读)。"""
    conn = sqlite3.connect(f'file:{DB_OHLCV}?mode=ro', uri=True)
    try:
        sym = conn.execute(
            'SELECT symbol FROM ohlcv_1h GROUP BY symbol ORDER BY COUNT(*) DESC LIMIT 1'
        ).fetchone()[0]
    finally:
        conn.close()
    return sym


def _load_symbol_frame(sym):
    conn = sqlite3.connect(f'file:{DB_OHLCV}?mode=ro', uri=True)
    try:
        df = pd.read_sql_query(
            'SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol = ? ORDER BY ts',
            conn, params=(sym,),
        )
    finally:
        conn.close()
    df['symbol'] = sym
    return df


def run_causality_probes():
    """B1-2 因果性探针: 篡改尾部 10% 数据, 前部信号必须零变化。"""
    sym = _probe_symbol()
    df = _load_symbol_frame(sym)
    print(f'[causality] 探针标的={sym}, bars={len(df)}')
    for label, func in (('E-01a', signal_e01a), ('E-01b', signal_e01b), ('E-02', signal_e02)):
        ok = check_signal_causality(lambda frame, _f=func: _f(sym, frame), df)
        print(f'[causality] {label}: {"PASS (无前视)" if ok else "FAIL (疑似前视, 结果作废)"}')
        if not ok:
            raise RuntimeError(f'{label} 未通过因果性探针, 禁止采信其结果')


def build_engine(signal_op, end_date):
    return PipelineBacktestEngine(
        universe=MomentumV2UniverseOperator(min_evals=2),
        gate=BreadthGateOperator(),
        signal=signal_op,
        exit=PlanCExitOperator(backend='python'),
        backend='python',
        start_date=None,
        end_date=end_date,
        **SCHEDULE,
        db_path_ohlcv=DB_OHLCV,
        db_path_alpha=DB_ALPHA,
        db_path_universe=DB_UNIVERSE,
    )


def summarize(res):
    """组合层摘要 + 逐笔期望 (扣费后 capital_return 均值) 与入场小时分布。"""
    cap_rets = [t.capital_return for t in res.trades]
    expectancy = float(np.mean(cap_rets)) if cap_rets else 0.0
    entry_hours = pd.Series([t.entry_time.hour for t in res.trades if t.entry_time is not None])
    hour_hist = entry_hours.value_counts().sort_index().to_dict() if not entry_hours.empty else {}
    observed_ends = []
    for p in res.periods:
        cov = p.data_coverage or {}
        for asset_cov in (cov.get('assets') or {}).values():
            end = asset_cov.get('observed_end')
            if end:
                observed_ends.append(pd.Timestamp(end))
    max_observed_end = max(observed_ends) if observed_ends else None
    return {
        'ret_pct': res.total_ret_pct,
        'mdd_pct': res.mdd_pct,
        'trades': res.total_trades,
        'win_rate_pct': res.win_rate_pct,
        'pf': res.profit_factor,
        'payoff': res.payoff_ratio,
        'expectancy_pct': expectancy * 100.0,
        'entry_hour_hist': {int(k): int(v) for k, v in hour_hist.items()},
        'periods': len(res.periods),
        'max_observed_end': max_observed_end,
    }


def main():
    parser = argparse.ArgumentParser(description='入场时机变体回测驱动 (规格见 REGISTRY.md §一.3)')
    parser.add_argument('--end', default='2026-09-15', help='末个评估日上限 (默认 2026-09-15, 卡盲测集边界)')
    parser.add_argument('--no-save', action='store_true', help='不落 experiments.db')
    parser.add_argument('--skip-determinism', action='store_true', help='跳过同配置复跑一致性校验')
    args = parser.parse_args()

    preflight(args.end)
    run_causality_probes()

    store = None if args.no_save else ExperimentStore(EXPERIMENT_DB)
    summaries = {}

    for arm_id, arm_name, op_factory, tags, description in ARMS:
        print(f'\n=== [{arm_id}] {arm_name} 启动 ===')
        engine = build_engine(op_factory(), args.end)
        res = engine.run()

        exp_id = None
        if store is not None:
            exp_id = store.save(res, name=f'{arm_id} {arm_name}', description=description, tags=tags)

        reporter = BacktestReporter(res, experiment_id=exp_id, name=f'{arm_id} {arm_name}')
        print(reporter.generate_console_report())

        s = summarize(res)
        s['exp_id'] = exp_id
        summaries[arm_id] = s
        print(f'[summary] {arm_id}: ret={s["ret_pct"]:+.2f}% mdd={s["mdd_pct"]:.2f}% '
              f'trades={s["trades"]} wr={s["win_rate_pct"]:.1f}% pf={s["pf"]:.2f} '
              f'expectancy={s["expectancy_pct"]:+.4f}% periods={s["periods"]} '
              f'entry_hours={s["entry_hour_hist"]}')
        if s['max_observed_end'] is not None and s['max_observed_end'] >= BLIND_SET_START:
            raise RuntimeError(f'{arm_id} 实际读取到盲测集内数据 (observed_end={s["max_observed_end"]}), 结果作废')

    # 同配置复跑一致性 (E-02): 确定性校验, 不落库
    if not args.skip_determinism:
        print('\n=== [determinism] E-02 同配置复跑 (不落库) ===')
        res2 = build_engine(CustomSignalOperator(signal_e02, name='E02 TouchEntry(no body/close confirm)'), args.end).run()
        s2 = summarize(res2)
        same = all(
            summaries['E-02'][k] == s2[k]
            for k in ('ret_pct', 'mdd_pct', 'trades', 'win_rate_pct', 'pf')
        )
        print(f'[determinism] 复跑 ret={s2["ret_pct"]:+.2f}% trades={s2["trades"]} '
              f'wr={s2["win_rate_pct"]:.1f}% pf={s2["pf"]:.2f} -> {"PASS (逐项一致)" if same else "FAIL"}')
        if not same:
            raise RuntimeError('E-02 同配置复跑不一致, 结果不可信')

    # 汇总表
    print('\n=== 四臂汇总 (探索窗, 扣费后) ===')
    print(f'{"臂":<6} {"ret%":>8} {"mdd%":>7} {"trades":>7} {"wr%":>6} {"pf":>6} {"expect%":>9} {"periods":>8}')
    for arm_id, *_ in ARMS:
        s = summaries[arm_id]
        print(f'{arm_id:<6} {s["ret_pct"]:>+8.2f} {s["mdd_pct"]:>7.2f} {s["trades"]:>7d} '
              f'{s["win_rate_pct"]:>6.1f} {s["pf"]:>6.2f} {s["expectancy_pct"]:>+9.4f} {s["periods"]:>8d}')
    print('\n[done] 全部臂运行完毕; 差分归因请用 ExperimentStore.compare (需 comparable=True)。')


if __name__ == '__main__':
    main()
