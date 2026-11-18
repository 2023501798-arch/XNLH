"""
标准滚动回测 — 无前视
====================

这个脚本模拟真实交易: 每期 T 日用截至 T 日的所有历史评估数据选 Top N,
然后在 T~T+N 天的真实窗口里用 SLTPEngine v2.0 跑回测。
标的随评估更新自动更换, 收益复利拼接。

铁律 (无前视保障):
  1. 选股只用 eval_date < T 的评估数据 (严格排他, T 当天不可见)
  2. 回测窗口 [T, T+forward_days) — 选股时 T 日之后数据完全未知
  3. 信号生成只用 bar i-1 及之前的数据 (SLTPEngine 防前视时序)
  4. EMA/wick/body 指标都是当前 bar 及历史, 不涉及未来
  5. 不允许任何形式的事后选股或参数调整

数据流:
  universe.db asset_scores (eval_date < T, 截断式回测期望值)
    → [momentum] 按 eval_date < T 过滤 → 统计正期望次数 × 平均Exp → 排序 → Top N
    → [v2]      按 eval_date < T → 三层架构 (LongTerm rank + Recent Health + ATR 链式重排) → Top N
    → [atr]     context_features eval_date = T → 按 ATR 百分位排序 → Top N
    → stock_perp.db OHLCV → T~T+N 窗口 → SLTPEngine v2.0 回测
    → 逐 bar 收益率 → 等权组合 → 复利拼接 → 总账户曲线

用法:
  python -m quant.universe.rolling_backtest                              # 默认 Top 10, 7 天窗口 (旧版)
  python -m quant.universe.rolling_backtest --pool 5 --days 14 --mode v2   # AssetScore v2, Top 5, 14D
  python -m quant.universe.rolling_backtest --pool 5 --days 14 --mode atr   # 纯 ATR 基线
"""
import sys
import os
import sqlite3
import argparse
from contextlib import closing
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import timedelta

# 路径设置
_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)

if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)
if _PROJECT_DIR not in sys.path:
    sys.path.insert(0, _PROJECT_DIR)

from quant.backtest.engine import SLTPEngine
from quant.backtest.presets import BREAKOUT_V20, BREAKOUT_V20_SIGNAL
from quant.trading.signal_builder import build_breakout_opening_signal
try:
    from trading.factor_base import FactorRegistry, BaseFactor
except ImportError:
    from quant.trading.factor_base import FactorRegistry, BaseFactor
import quant.trading.factors  # 自动注册所有可用因子
from quant.universe.config import _STOCK_PERP_DB_PATH, _DB_PATH, ASSET_SCORE_V2


def load_eval_data(db_path=None):
    """加载历史评估数据 — 从 universe.db 读取 (与生产 momentum_selector 完全同源)
    
    数据来源: asset_scores 表
    每行 = 一个标的在一个评估日的 30D 窗口截断式回测结果
    expectancy_30d = 过去 30 天的 v2.0 回测期望值 (不是未来结果)
    
    这样选股用的信号 = 生产环境实际用的信号, 不再有口径差异
    """
    import sqlite3 as _sql
    conn = _sql.connect(f"file:{db_path or _DB_PATH}?mode=ro", uri=True)
    conn.row_factory = _sql.Row
    rows = conn.execute('''
        SELECT symbol, eval_date, expectancy_30d, lifecycle, quality_score
        FROM asset_scores
        ORDER BY symbol, eval_date
    ''').fetchall()
    conn.close()
    
    df = pd.DataFrame([dict(r) for r in rows])
    # P# 修复 (2026-08-22 回炉): asset_scores 为空表时 df 无任何列, df['eval_date'] 直接 KeyError;
    #   提前抛出明确错误引导先运行 run_daily。
    if df.empty:
        raise ValueError("universe.db asset_scores 为空, 先运行 run_daily")
    df['eval_date'] = pd.to_datetime(df['eval_date'], utc=True)
    df['expectancy'] = pd.to_numeric(df['expectancy_30d'], errors='coerce')
    return df


def select_pool(eval_date, eval_df, pool_size=10, min_evals=2):
    """选股 (旧版 Momentum): 用截至 eval_date 的所有历史评估数据选 Top N
    
    无前视: 只用 eval_date < T 的数据 (严格排他, T 当天不可见)
    
    选股信号: asset_scores.expectancy_30d = 过去 30 天截断式回测期望值
    与生产 momentum_selector.py 完全同源
    
    排序逻辑:
      momentum_score = n_positive × avg_expectancy
    + Lifecycle 门禁: 只有 RISING/MATURE/EMERGING 可进生产池
    """
    hist = eval_df[eval_df['eval_date'] < eval_date].copy()  # 严格 < : 排除 T 当天 (防前视)
    if hist.empty:
        return []
    
    stats = []
    for sym, g in hist.groupby('symbol'):
        exps = g['expectancy'].values
        n_evals = len(exps)
        n_positive = sum(1 for e in exps if e > 0)
        avg_exp = float(np.mean(exps))
        momentum_score = n_positive * avg_exp
        
        # Lifecycle 门禁: 取最近一次的 lifecycle
        latest_lc = g.iloc[-1]['lifecycle'] if 'lifecycle' in g.columns else 'UNKNOWN'
        
        stats.append({
            'symbol': sym,
            'n_evals': n_evals,
            'n_positive': n_positive,
            'avg_exp': avg_exp,
            'momentum_score': momentum_score,
            'lifecycle': latest_lc,
        })
    
    # 过滤: 至少 min_evals 次评估
    stats = [s for s in stats if s['n_evals'] >= min_evals]
    
    # Lifecycle 门禁: 只有 RISING/MATURE/EMERGING 可进生产池
    stats = [s for s in stats if s['lifecycle'] in ('RISING', 'MATURE', 'EMERGING')]
    
    # 按 momentum_score 降序 (与 momentum_selector.py 一致)
    stats.sort(key=lambda x: -x['momentum_score'])
    
    return stats[:pool_size]


def select_pool_v2(eval_date, eval_df, pool_size=10, min_evals=2,
                   db_path=None, atr_gate=True, db_path_alpha=None):
    """选股 (AssetScore v2): 三层架构
    
    1. LongTerm Strength — 全历史主排序 (percentile rank 0~100)
    2. Recent Health — 只淘汰坏掉的 (PASS/FAIL)
    3. ATR 链式重排 — 同档内按 ATR 百分位链式重排
    
    最终按 LongTerm 排序, 不揉成神秘 Score。
    No-Trade: 断崖自动截断, 不强制选满 N 个。
    
    无前视: eval_date < T 的数据用于选股, context 用 eval_date = T 当日。
    """
    from quant.universe.asset_score_v2 import compute_asset_scores
    
    # eval_date 是 pandas Timestamp, 转成 string
    ed_str = eval_date.strftime('%Y-%m-%d') if hasattr(eval_date, 'strftime') else str(eval_date)[:10]
    
    # 使用 eval_date 严格 < T 的数据 (与旧版 select_pool 一致)
    # 但 context_features 用 eval_date = T 当日 (当日 ATR 是已知的)
    # U-4 修复: min_evals 真正透传 (此前 CLI --min-evals 在 v2 模式被静默忽略)
    from quant.universe.asset_score_v2 import build_vol_percentile_map
    with closing(sqlite3.connect(f"file:{db_path or _DB_PATH}?mode=ro", uri=True)) as conn:
        vol_map = build_vol_percentile_map(ed_str, conn=conn, asof=eval_date,
                                            db_path_alpha=db_path_alpha)
    results = compute_asset_scores(ed_str, db_path=db_path, pool_size=pool_size,
                                   min_evals=min_evals, vol_percentile_map=vol_map,
                                   context_before=ed_str, read_only=True)
    
    # 转成与旧版兼容的格式
    pool = []
    for r in results:
        pool.append({
            'symbol': r['symbol'],
            'n_evals': r['lt_n_evals'],
            'n_positive': r['lt_n_positive'],
            'avg_exp': r['lt_exp'],  # 保持 % 口径 (与 asset_scores 表一致)
            'momentum_score': r['L_score'],  # 用 L_score 作为排序键
            'lifecycle': 'V2',  # 标记来源
            'L_score': r['L_score'],
            'recent_health': r['recent_health'],
            'atr_percentile': r.get('atr_percentile', 50.0),
        })
    
    if pool_size:
        pool = pool[:pool_size]
    return pool


def select_pool_mr(eval_df, ohlcv_cache, pool_size=5, asof_ts_ms=None,
                   min_bars=200, fresh_hours=48):
    """弱周期均值回归选池 (实验, 配合 weak_regime_mr 使用): 全市场近 7 日跌幅最大的 N 个标的。

    无前视: 只用 asof_ts_ms (T 日窗口起点) 之前的 bar 计算过去 7 日收益。
    只选真正下跌的标的 (ret_7d < 0); 不足 pool_size 时按实际数量返回。
    要求标的仍活跃交易 (48h 内有新 bar), 防止选中早已停更的"假跌幅"。

    返回与 v2 池兼容的 dict 结构 (avg_exp/momentum_score 携带 ret_7d, 供日志)。
    """
    if asof_ts_ms is None:
        return []
    window_ms = 7 * 24 * 3600 * 1000
    fresh_ms = fresh_hours * 3600 * 1000
    seen_ids = set()
    cands = []
    for sym in eval_df['symbol'].unique():
        df = ohlcv_cache.get(sym)
        if df is None or len(df) < min_bars or id(df) in seen_ids:
            continue
        seen_ids.add(id(df))
        ts = df['ts'].values
        close = df['close'].values
        # T 之前最后一根 bar
        j = int(np.searchsorted(ts, asof_ts_ms, side='left'))
        if j < 1:
            continue
        if asof_ts_ms - ts[j - 1] > fresh_ms:
            continue
        # T-7d 之前的最后一根 bar
        k = int(np.searchsorted(ts, asof_ts_ms - window_ms, side='left'))
        if k < 1 or j - k < 5:
            continue
        base = close[k - 1]
        if base <= 0:
            continue
        ret_7d = close[j - 1] / base - 1.0
        if ret_7d >= 0:
            continue  # 均值回归只做真正下跌的
        cands.append((sym, ret_7d))

    cands.sort(key=lambda x: x[1])  # 最跌的在前
    pool = []
    for sym, ret_7d in cands[:pool_size]:
        pool.append({
            'symbol': sym,
            'n_evals': 0,
            'n_positive': 0,
            'avg_exp': ret_7d * 100.0,  # % 口径, 供日志
            'momentum_score': ret_7d,
            'lifecycle': 'MR',
            'L_score': 0.0,
            'recent_health': None,
            'atr_percentile': 50.0,
        })
    return pool


def _breadth_above_ma20(ohlcv_cache, asof_ts_ms, min_bars=480):
    """无前视: 截至 asof_ts_ms, 全市场收盘价站上 20 日(480 根 1H)均线标的的占比。

    只统计数据长度 >= min_bars 的标的; 返回 (占比, 样本数)。
    """
    above = 0
    total = 0
    seen = set()
    win = 480
    for df in ohlcv_cache.values():
        if id(df) in seen:
            continue
        seen.add(id(df))
        if len(df) < min_bars:
            continue
        ts = df['ts'].values
        close = df['close'].values
        j = int(np.searchsorted(ts, asof_ts_ms, side='left'))
        if j < win:
            continue
        ma = float(np.mean(close[j - win:j]))
        if ma <= 0:
            continue
        if close[j - 1] >= ma:
            above += 1
        total += 1
    if total == 0:
        return float('nan'), 0
    return above / total, total


def select_pool_atr(eval_date, pool_size=10, min_evals=2, db_path=None):
    """选股 (纯 ATR 基线): 完全不看 L_score, 每周选 ATR 百分位最高的 N 个
    
    这是对三层架构的决定性检验:
    - 如果纯 ATR 基线也能跑出 +25% 以上, 三层架构的故事就塌了
    - 如果纯 ATR 明显更差, 说明 L_score 框架真的在干活
    
    无前视: 用 eval_date = T 当日的 ATR (当日 ATR 是已知的)
    """
    import sqlite3 as _sql
    _db = db_path or _DB_PATH
    conn = _sql.connect(f"file:{_db}?mode=ro", uri=True)
    conn.row_factory = _sql.Row
    
    ed_str = eval_date.strftime('%Y-%m-%d') if hasattr(eval_date, 'strftime') else str(eval_date)[:10]
    
    # 日级特征不能在当天零点使用；只读此前最近评估日。
    rows = conn.execute('''
        SELECT symbol, atr_pct
        FROM context_features
        WHERE eval_date = (SELECT max(eval_date) FROM context_features WHERE eval_date < ?)
        ORDER BY atr_pct DESC
    ''', (ed_str,)).fetchall()
    conn.close()
    
    if not rows:
        return []
    
    # 按 ATR 降序选 Top N
    pool = []
    for i, r in enumerate(rows[:pool_size]):
        pool.append({
            'symbol': r['symbol'],
            'n_evals': 0,
            'n_positive': 0,
            'avg_exp': 0.0,
            'momentum_score': 0.0,
            'lifecycle': 'ATR_ONLY',
            'atr_pct': r['atr_pct'],
        })
    
    return pool


def load_ohlcv(symbol, conn):
    """从 alpha_os.db (ohlcv_1h) 或 stock_perp.db (ohlcv) 加载 1H OHLCV"""
    # 优先查 ohlcv_1h (alpha_os.db 统一架构)
    try:
        from quant.hl.symbols import get_symbol_resolver
        resolver = get_symbol_resolver()
        hl_sym = resolver.to_hl_symbol(symbol)
        clean = resolver.from_hl_symbol(symbol)
        candidates = list(dict.fromkeys([hl_sym, symbol, clean, f"{clean}USDT"]))
        placeholders = ','.join(['?' for _ in candidates])
        df = pd.read_sql(
            f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h "
            f"WHERE symbol IN ({placeholders}) ORDER BY ts",
            conn, params=candidates)
        if not df.empty:
            if pd.api.types.is_numeric_dtype(df['ts']):
                df['ts'] = df['ts'].astype('int64')
            else:
                df['ts'] = pd.to_datetime(df['ts'], utc=True).values.astype('int64') // 10**6
            for col in ['open', 'high', 'low', 'close', 'volume']:
                df[col] = pd.to_numeric(df[col], errors='coerce')
            return df
    except Exception:
        pass

    # 兜底旧版 stock_perp.db ohlcv 表
    try:
        df = pd.read_sql(
            "SELECT ts, open, high, low, close, volume FROM ohlcv "
            "WHERE symbol=? AND interval='1h' ORDER BY ts",
            conn, params=(symbol,))
        if not df.empty:
            df['ts'] = df['ts'].astype('int64')
            for col in ['open', 'high', 'low', 'close', 'volume']:
                df[col] = pd.to_numeric(df[col], errors='coerce')
            return df
    except Exception:
        pass

    # 2026-09-01: 双源均无数据必须可见 — 静默蒸发会让"这期为什么少一只"变成考古
    print(f"[load_ohlcv] WARN: {symbol} 双源均无 1H 数据, 该标的将缺席回测")
    return pd.DataFrame()


def _supports_batch_signals(factor) -> bool:
    """检查因子对象是否具备有效的批量信号生成接口 compute_signals_df。"""
    fn = getattr(factor, 'compute_signals_df', None)
    if not callable(fn):
        return False
    # BaseFactor 基类定义了默认桩实现 (返回 None)，未显式重写时视为不支持批量接口
    cls = type(factor)
    if getattr(cls, 'compute_signals_df', None) is BaseFactor.compute_signals_df:
        return False
    try:
        from quant.trading.factor_base import BaseFactor as _AltBase
        if getattr(cls, 'compute_signals_df', None) is _AltBase.compute_signals_df:
            return False
    except Exception:
        pass
    return True


def _get_factor_from_registry(name: str):
    """从已加载的 FactorRegistry 空间获取因子实例，兼顾 trading 与 quant.trading 导入。

    按对象身份 (id) 去重:
      - 仅一侧注册或两侧引用同一对象: 返回该唯一对象
      - 两侧存在不同对象同名冲突: 明确抛出 ValueError，指出模型名及来源命名空间，禁止首命中选择
      - 未找到: 返回 None
    """
    import sys
    registries = []
    seen_reg_ids = set()

    for ns in ('trading.factor_base', 'quant.trading.factor_base'):
        mod = sys.modules.get(ns)
        if mod and hasattr(mod, 'FactorRegistry'):
            reg = mod.FactorRegistry
            if id(reg) not in seen_reg_ids:
                seen_reg_ids.add(id(reg))
                registries.append((ns, reg))

    if id(FactorRegistry) not in seen_reg_ids:
        seen_reg_ids.add(id(FactorRegistry))
        registries.append(('current_scope', FactorRegistry))

    candidates = []
    for ns, reg in registries:
        factor = reg.get(name)
        if factor is not None:
            candidates.append((ns, factor))

    if not candidates:
        return None

    # 按对象身份去重
    unique_factors = []
    seen_ids = set()
    for ns, fac in candidates:
        if id(fac) not in seen_ids:
            seen_ids.add(id(fac))
            unique_factors.append((ns, fac))

    if len(unique_factors) == 1:
        return unique_factors[0][1]

    # 存在不同对象同名冲突，明确报错并列出来源 namespace
    conflict_desc = ', '.join(f"'{ns}' ({type(fac).__name__})" for ns, fac in candidates)
    raise ValueError(
        f"策略因子模型: '{name}' 在多个注册表命名空间存在冲突的不同实现: [{conflict_desc}]，禁止歧义分发"
    )


def resolve_backtest_factor(factor_name: str):
    """解析并校验回测因子模型，防止未知或不支持批量接口的模型静默回退突破。"""
    if factor_name == 'dual_mode_1h':
        return 'dual_mode_1h'

    factor = _get_factor_from_registry(factor_name)
    if factor is None:
        raise ValueError(f"未知的策略因子模型: '{factor_name}'，未在 FactorRegistry 中注册")

    if not _supports_batch_signals(factor):
        raise ValueError(f"策略因子模型: '{factor_name}' 未实现批量接口 compute_signals_df，无法在滚动回测中使用")

    return factor


def backtest_window(symbol, ohlcv, start_ts_ms, end_ts_ms, factor_name='dual_mode_1h'):
    """在 [start_ts, end_ts) 窗口跑 v2.0 SLTPEngine 回测
    
    无前视:
      - 信号生成用 warmup (T 日之前的 200 bars) + 回测窗口数据
      - SLTPEngine: new_sig = signal.iloc[i-1] (上一 bar 信号, 本 bar 开盘执行)
      - build_breakout_opening_signal / FactorRegistry: 只用当前 bar 及历史数据
    """
    # 优先校验模型名称与批量接口契约: 参数错误在短数据提前返回前必须被识别
    resolved_factor = resolve_backtest_factor(factor_name)

    # 回测窗口数据
    df = ohlcv[(ohlcv['ts'] >= start_ts_ms) & (ohlcv['ts'] < end_ts_ms)].copy()
    if len(df) < 24:
        return None
    
    # Warmup: T 日之前的 200 bars (信号生成需要 EMA warmup)
    warmup = ohlcv[ohlcv['ts'] < start_ts_ms].tail(200)
    if len(warmup) < 50:
        return None
    
    # 拼接 warmup + 回测窗口
    full = pd.concat([warmup, df]).reset_index(drop=True)
    full['ts'] = pd.to_datetime(full['ts'].astype('int64'), unit='ms', utc=True).astype(str)
    # signal_builder 需要 base symbol 列
    base_symbol = symbol.replace('USDT', '')
    full['symbol'] = base_symbol
    
    # 生成信号 (全量, 包含 warmup — 但信号只在回测窗口内有效)
    if resolved_factor == 'dual_mode_1h':
        sig_df = build_breakout_opening_signal(base_symbol, full, **BREAKOUT_V20_SIGNAL)
    else:
        sig_df = resolved_factor.compute_signals_df(base_symbol, full, params=BREAKOUT_V20_SIGNAL)
    if sig_df is None or len(sig_df) < 10:
        return None
    
    d = sig_df.set_index('ts')
    if not isinstance(d.index, pd.DatetimeIndex):
        d.index = pd.to_datetime(d.index, utc=True)
    start_dt = pd.Timestamp(start_ts_ms, unit='ms', tz='UTC')
    end_dt = pd.Timestamp(end_ts_ms, unit='ms', tz='UTC')
    
    # 只取回测窗口 (warmup 信号被丢弃, 只用于 EMA 计算)
    d = d[(d.index >= start_dt) & (d.index < end_dt)]
    if len(d) < 10:
        return None
    
    # SLTPEngine: 信号来自 signal.iloc[i-1], 不存在前视
    engine = SLTPEngine(**BREAKOUT_V20)
    stats, trades, eq = engine.run(d, d['signal'], sl_prices=d.get('sl_price'))
    
    if len(eq) < 2:
        return None
    for trade in trades:
        trade['entry_time'] = pd.Timestamp(d.index[int(trade['entry_idx'])]).isoformat()
        trade['exit_time'] = pd.Timestamp(d.index[int(trade['exit_idx'])]).isoformat()
    return {
        'stats': stats,
        'trades': trades,
        'eq': eq,
        'n_trades': stats['Trades'],
    }


def run_rolling_backtest(pool_size=10, forward_days=7, initial_capital=500.0,
                         min_evals=2, verbose=True, selection_mode='momentum',
                         rotation_days=None, weak_regime_mr=False,
                         mr_ret_threshold=0.0, mr_detector='prev_ret',
                         breadth_gate=False, factor='dual_mode_1h'):
    """标准滚动回测主函数

    Args:
        pool_size:       生产池大小 (Top N)
        forward_days:    每期回测窗口天数
        initial_capital: 起始本金 (U)
        min_evals:       最少评估次数 (入选门槛)
        verbose:         打印详细日志
        selection_mode:  选股模式: 'momentum' (旧版) | 'v2' (三层架构) | 'atr' (纯ATR基线)
        rotation_days:   轮换间隔天 (U-1 修复: 相邻期次间隔 < max(forward_days, rotation_days)
                         时窗口重叠, 同批 bar 收益被重复计入并复利放大。
                         None = 取 config ASSET_SCORE_V2['rotation_days']; 0 = 关闭去重(旧行为))
        weak_regime_mr:  实验开关 (默认关闭): 探测器判定弱周期时, 本期切均值回归选池
                         (select_pool_mr, 全市场近7日跌幅最大 N 个)。
        mr_ret_threshold: 'prev_ret' 探测器阈值 (小数, 0.0 = 上期亏损即切)
        mr_detector:     'prev_ret' (上期收益 < 阈值) | 'breadth' (轮换日面包度 < 45%
                         且不低于 5 日前 = 震荡企稳态才切; 破位下行中不切)
        breadth_gate:    实盘同源面包度见顶拐点门禁 (触发急坠态在轮换日跳过新开仓)

    Returns:
        dict: 完整回测结果 (权益曲线、各期明细、统计)
    """
    # 入口快速防御校验模型名称
    resolve_backtest_factor(factor)

    eval_df = load_eval_data()
    eval_dates_all = sorted(eval_df['eval_date'].unique())

    # ===== U-1 修复: 轮换间隔去重叠 =====
    # 旧行为把所有 eval_date 逐期回测 [T, T+forward_days) 并复利拼接,
    # 当相邻评估日间隔 < forward_days 时窗口重叠 → 同一批 bar 的收益被重复计入。
    # 实测 universe.db 间隔为 7/7/2/7/1 天 (14 天窗口) → +42.08% 等冻结数字被系统性放大。
    # 现按 max(forward_days, rotation_days) 做贪心间隔过滤, 保证窗口互不重叠。
    from quant.universe.config import ASSET_SCORE_V2 as _CFG
    eff_rotation = rotation_days if rotation_days is not None else _CFG.get('rotation_days', 0)
    min_gap_days = max(forward_days, eff_rotation) if eff_rotation and eff_rotation > 0 else forward_days
    eval_dates = []
    skipped_overlap = []
    last_kept = None
    for ed in eval_dates_all:
        if last_kept is not None and (ed - last_kept).days < min_gap_days:
            skipped_overlap.append(ed)
            continue
        eval_dates.append(ed)
        last_kept = ed
    if verbose and skipped_overlap:
        print(f"  [U-1] overlap guard: kept {len(eval_dates)}/{len(eval_dates_all)} periods "
              f"(min_gap={min_gap_days}d), skipped {len(skipped_overlap)}: "
              + ", ".join(d.strftime('%m-%d') for d in skipped_overlap))
    
    from quant.config.paths import get_db_path
    alpha_db = get_db_path('alpha_os.db')
    active_db = alpha_db if os.path.exists(alpha_db) else _STOCK_PERP_DB_PATH
    conn = sqlite3.connect(active_db)

    # 2026-09-01: 数据截止必须显式出现在每次回测输出头 — 静默截短是数字漂移主因
    try:
        if active_db == alpha_db:
            _mx = conn.execute('SELECT MAX(ts) FROM ohlcv_1h').fetchone()[0]
        else:
            _mx = conn.execute('SELECT MAX(ts) FROM ohlcv').fetchone()[0]
        if isinstance(_mx, str):
            _cut = _mx
        elif _mx:
            _cut = pd.to_datetime(_mx, unit='ms', utc=True).strftime('%Y-%m-%d %H:%M')
        else:
            _cut = 'EMPTY'
        print(f'[data] 回测数据源: {active_db} | 最新 bar: {_cut}')
    except Exception as _e:
        print(f'[data] 数据截止探查失败: {_e}')
    
    # 预加载所有标的 OHLCV (避免重复查询)
    all_symbols = list(eval_df['symbol'].unique())
    ohlcv_cache = {}
    for sym in all_symbols:
        df_sym = load_ohlcv(sym, conn)
        if not df_sym.empty:
            ohlcv_cache[sym] = df_sym
            ohlcv_cache[sym + 'USDT'] = df_sym
            ohlcv_cache[sym.replace('USDT', '')] = df_sym
    conn.close()
    
    breadth_operator = None
    if breadth_gate:
        from quant.backtest.pipeline.base import BacktestContext
        from quant.backtest.pipeline.operators.gate import BreadthGateOperator
        from quant.backtest.pipeline.types import UniverseAsset
        breadth_context = BacktestContext(db_path_alpha=active_db)
        breadth_operator = BreadthGateOperator()

    all_periods = []
    all_weekly_rets = []
    all_bar_equity = []  # 逐 bar 绝对权益 (用于 bar 级 MDD)
    portfolio_equity = initial_capital
    prev_week_ret = None  # 弱周期探测器输入: 上一期已结算收益

    for i, ed in enumerate(eval_dates):
        # === 选股 (weak_regime_mr: 探测器判定弱周期 → 本期切均值回归) ===
        use_mr = False
        if weak_regime_mr and selection_mode == 'v2':
            if mr_detector == 'breadth':
                # 震荡企稳态探测: 轮换日面包度 < 45% 且不低于 5 日前 (止跌走平)。
                # 破位下行中 (breadth 仍在新低) 不切 — 日频状态机实证 B 态 MR 价差 -16pp。
                probe_ts = int(ed.timestamp() * 1000)
                b_now, n_now = _breadth_above_ma20(ohlcv_cache, probe_ts)
                b_5ago, _ = _breadth_above_ma20(ohlcv_cache, probe_ts - 5 * 24 * 3600 * 1000)
                use_mr = (not np.isnan(b_now) and b_now < 0.45
                          and not np.isnan(b_5ago) and b_now >= b_5ago)
            else:
                use_mr = (prev_week_ret is not None
                          and prev_week_ret < mr_ret_threshold)
        if use_mr:
            start_ts_probe = int(ed.timestamp() * 1000)
            pool = select_pool_mr(eval_df, ohlcv_cache, pool_size=pool_size,
                                  asof_ts_ms=start_ts_probe)
        elif selection_mode == 'v2':
            pool = select_pool_v2(ed, eval_df, pool_size=pool_size, min_evals=min_evals,
                                  db_path_alpha=active_db)
        elif selection_mode == 'atr':
            pool = select_pool_atr(ed, pool_size=pool_size, min_evals=min_evals)
        else:
            pool = select_pool(ed, eval_df, pool_size=pool_size, min_evals=min_evals)
        mode_used = 'MR' if use_mr else selection_mode.upper()

        min_pool_required = pool_size if pool_size is not None else 5
        if len(pool) < min_pool_required:
            if verbose:
                print(f"  Period {i+1} ({ed.strftime('%Y-%m-%d')}) [{mode_used}]: "
                      f"only {len(pool)} qualified (< {min_pool_required} full pool required), skip")
            continue
        
        # === 面包度门禁检测 (Breadth Gate: 见顶急坠态在轮换日空仓拦截) ===
        if breadth_operator is not None:
            gate_decision = breadth_operator.evaluate(ed, [UniverseAsset(p['symbol']) for p in pool], breadth_context)
            if not gate_decision.passed:
                if verbose:
                    print(f"  P{i+1:2d} {ed.strftime('%Y-%m-%d')} [{mode_used}] "
                          f"| [BREADTH GATE] {gate_decision.reason} "
                          f"| 0 traded | week_ret=+0.00% trades=0 equity={portfolio_equity:.2f}U")
                all_periods.append({
                    'period': i + 1,
                    'eval_date': ed,
                    'results': [],
                    'week_ret': 0.0,
                    'mode': 'GATE_SKIP',
                    'portfolio_equity': portfolio_equity,
                    'n_assets': 0,
                    'new_in': set(),
                    'dropped': set(),
                    'total_trades': 0,
                })
                all_bar_equity.append(np.array([portfolio_equity]))
                continue
        
        # === 回测窗口: [T, T+forward_days) ===
        start_ts = int(ed.timestamp() * 1000)
        end_ts = int((ed + timedelta(days=forward_days)).timestamp() * 1000)
        
        # 逐标的回测
        sym_results = []
        for s in pool:
            sym = s['symbol']
            ohlcv = ohlcv_cache.get(sym)
            if ohlcv is None or len(ohlcv) < 200:
                with sqlite3.connect(active_db) as conn_dyn:
                    ohlcv = load_ohlcv(sym, conn_dyn)
                    if not ohlcv.empty:
                        ohlcv_cache[sym] = ohlcv
                        ohlcv_cache[sym + 'USDT'] = ohlcv
                        ohlcv_cache[sym.replace('USDT', '')] = ohlcv
            if ohlcv is None or len(ohlcv) < 200:
                continue
            r = backtest_window(sym, ohlcv, start_ts, end_ts, factor_name=factor)
            if r is not None:
                r['symbol'] = sym
                r['momentum_score'] = s['momentum_score']
                r['n_positive'] = s['n_positive']
                r['n_evals'] = s['n_evals']
                sym_results.append(r)
        
        if not sym_results:
            if verbose:
                print(f"  Period {i+1} ({ed.strftime('%Y-%m-%d')}): no valid backtest, skip")
            continue
        
        # === 等权组合: 逐 bar 收益率 = avg(各标的 ret) ===
        all_eq = {r['symbol']: r['eq'] for r in sym_results}
        
        all_idx = None
        for eq in all_eq.values():
            if all_idx is None:
                all_idx = eq.index
            else:
                all_idx = all_idx.union(eq.index)
        
        if all_idx is None or len(all_idx) < 5:
            continue
        
        n_assets = len(sym_results)
        weight = 1.0 / (pool_size if pool_size is not None else 5)
        all_idx = all_idx.sort_values()
        portfolio_curve = pd.Series(1.0, index=all_idx)
        for eq in all_eq.values():
            aligned = eq.reindex(all_idx).ffill().fillna(1.0)
            portfolio_curve += weight * (aligned - 1.0)
        
        # 本周权益 (复利)
        week_eq = portfolio_curve.values
        portfolio_rets = portfolio_curve.pct_change().fillna(portfolio_curve.iloc[0] - 1.0)
        week_ret = float(week_eq[-1] - 1.0)
        prev_week_ret = week_ret  # 弱周期探测器: 传递给下一期
        all_weekly_rets.append(portfolio_rets.values)
        # 保存逐 bar 绝对权益 (用于 bar 级 MDD)
        period_start_equity = portfolio_equity
        bar_level_equity = period_start_equity * week_eq
        all_bar_equity.append(bar_level_equity)
        portfolio_equity *= (1.0 + week_ret)

        total_trades = sum(r['n_trades'] for r in sym_results)

        # 标的变更
        prev_syms = set(r['symbol'] for r in all_periods[-1]['results']) if all_periods else set()
        curr_syms = set(r['symbol'] for r in sym_results)
        new_in = curr_syms - prev_syms
        dropped = prev_syms - curr_syms

        if verbose:
            top5 = ', '.join(r['symbol'][:8] for r in sym_results[:5])
            if len(sym_results) > 5:
                top5 += f'...+{len(sym_results)-5}'
            print(f"  P{i+1:2d} {ed.strftime('%Y-%m-%d')} [{mode_used}] "
                  f"| {len(pool):2d} avail, {len(sym_results):2d} traded "
                  f"| {top5}")
            print(f"       week_ret={week_ret*100:+.2f}% trades={total_trades} "
                  f"equity={portfolio_equity:.2f}U")
            if new_in or dropped:
                print(f"       change: +{sorted(new_in)[:3]} -{sorted(dropped)[:3]}")
        
        all_periods.append({
            'period': i + 1,
            'eval_date': ed,
            'results': sym_results,
            'week_ret': week_ret,
            'mode': mode_used,
            'portfolio_equity': portfolio_equity,
            'n_assets': n_assets,
            'new_in': new_in,
            'dropped': dropped,
            'total_trades': total_trades,
        })
    
    # === 汇总统计 ===
    if not all_periods:
        return None
    
    # 权益曲线: 用各期复利权益拼接 (period 级)
    equity_points = [initial_capital]
    for p in all_periods:
        equity_points.append(p['portfolio_equity'])
    total_eq = np.array(equity_points)
    
    final_equity = float(total_eq[-1])
    total_pnl = final_equity - initial_capital
    total_ret = total_pnl / initial_capital * 100
    
    # MDD: 用逐 bar 权益曲线 (捕获期内回撤)
    if all_bar_equity:
        bar_eq = np.concatenate([np.array([initial_capital])] + all_bar_equity)
    else:
        bar_eq = total_eq
    peak_bar = np.maximum.accumulate(bar_eq)
    drawdown_bar = (bar_eq - peak_bar) / peak_bar
    mdd = float(drawdown_bar.min() * 100)
    
    # Sharpe: 纯对数口径, ddof=1 样本标准差
    # U-1 配套: 年化频率按实际期间间隔 (均值), 不再假设间隔恒等于 forward_days
    log_rets = np.log(total_eq[1:] / total_eq[:-1])
    n_periods = len(all_periods)
    if n_periods >= 2:
        gaps = [(all_periods[i+1]['eval_date'] - all_periods[i]['eval_date']).days
                for i in range(n_periods - 1)]
        mean_gap_days = float(np.mean(gaps))
    else:
        mean_gap_days = float(forward_days)
    periods_per_year = 365.0 / max(mean_gap_days, 1e-9)
    vol = float(np.std(log_rets, ddof=1) * np.sqrt(periods_per_year))
    ann_ret = float((final_equity / initial_capital) ** (periods_per_year / n_periods) - 1) if final_equity > 0 and n_periods > 0 else -1.0
    sharpe = float((ann_ret - 0.02) / vol) if vol > 0 else 0.0
    calmar = float(ann_ret / abs(mdd / 100)) if mdd != 0 else 0.0  # 修复: mdd=0 时返回 0 而非 inf
    
    n_pos = sum(1 for p in all_periods if p['week_ret'] > 0)
    n_neg = sum(1 for p in all_periods if p['week_ret'] <= 0)
    total_trades_all = sum(p['total_trades'] for p in all_periods)
    
    week_rets = [p['week_ret'] * 100 for p in all_periods]
    
    all_used = set()
    for p in all_periods:
        for r in p['results']:
            all_used.add(r['symbol'])
    
    summary = {
        'initial_capital': initial_capital,
        'final_equity': final_equity,
        'total_pnl': total_pnl,
        'total_ret_pct': total_ret,
        'ann_ret_pct': ann_ret * 100,
        'mdd_pct': mdd,
        'sharpe': sharpe,
        'calmar': calmar,
        'n_periods': len(all_periods),
        'n_positive_periods': n_pos,
        'n_negative_periods': n_neg,
        'avg_week_ret_pct': float(np.mean(week_rets)),
        'best_week_pct': float(max(week_rets)),
        'worst_week_pct': float(min(week_rets)),
        'total_trades': total_trades_all,
        'n_symbols_used': len(all_used),
        'equity_curve': total_eq,
        'periods': all_periods,
    }
    
    return summary


def print_report(summary, pool_size=10, forward_days=7):
    """打印标准回测报告"""
    print()
    print("=" * 100)
    print(f"  Rolling Backtest Report")
    cfg = summary.get('engine_config', BREAKOUT_V20)
    print(f"  Pool: Top {pool_size} | Window: {forward_days}D | "
          f"v2.0 (SL {cfg['fixed_sl']:.1%}, Trail {cfg['trailing_sl']:.1%}, "
          f"TP {cfg['take_profit']:.1%}, {cfg['leverage']:g}x, "
          f"reentry_block={cfg['reentry_block']})")
    print("=" * 100)
    
    print(f"\n  Initial Capital:     {summary['initial_capital']:.2f}U")
    print(f"  Final Equity:        {summary['final_equity']:.2f}U")
    print(f"  Total PnL:           {summary['total_pnl']:+.2f}U")
    print(f"  Total Return:        {summary['total_ret_pct']:+.2f}%")
    print(f"  Annualized Return:   {summary['ann_ret_pct']:+.2f}%")
    print(f"  Max Drawdown:        {summary['mdd_pct']:.2f}%")
    print(f"  Sharpe:              {summary['sharpe']:.3f}")
    print(f"  Calmar:              {summary['calmar']:.2f}")
    print(f"  Periods:             {summary['n_periods']}")
    print(f"  Win/Lose Periods:    {summary['n_positive_periods']}/{summary['n_negative_periods']}")
    print(f"  Avg Week Return:     {summary['avg_week_ret_pct']:+.2f}%")
    print(f"  Best Week:           {summary['best_week_pct']:+.2f}%")
    print(f"  Worst Week:          {summary['worst_week_pct']:+.2f}%")
    print(f"  Total Trades:        {summary['total_trades']}")
    print(f"  Symbols Used:        {summary['n_symbols_used']}")
    
    # 逐期明细
    print(f"\n  Period Details:")
    print(f"    {'P':>3} {'Date':12s} {'WeekRet':>8} {'Equity':>10} {'Assets':>6} {'Trades':>6} "
          f"{'New':>20} {'Dropped':>20}")
    print("    " + "-" * 95)
    for p in summary['periods']:
        new_str = ','.join(sorted(p['new_in'])[:3]) if p['new_in'] else '-'
        drop_str = ','.join(sorted(p['dropped'])[:3]) if p['dropped'] else '-'
        print(f"    {p['period']:3d} {p['eval_date'].strftime('%Y-%m-%d'):12s} "
              f"{p['week_ret']*100:+7.2f}% {p['portfolio_equity']:10.2f}U "
              f"{p['n_assets']:6d} {p['total_trades']:6d} {new_str:20s} {drop_str:20s}")
    
    # 标的使用频率
    print(f"\n  Symbol Usage Frequency:")
    sym_usage = {}
    for p in summary['periods']:
        for r in p['results']:
            sym = r['symbol']
            if sym not in sym_usage:
                sym_usage[sym] = {'count': 0, 'total_ret': 0.0}
            sym_usage[sym]['count'] += 1
            sym_usage[sym]['total_ret'] += r['stats']['TotalRet%']
    
    print(f"    {'Symbol':14s} {'Used':>6} {'AvgRet%':>8}")
    for sym, info in sorted(sym_usage.items(), key=lambda x: -x[1]['count'])[:15]:
        avg_r = info['total_ret'] / info['count']
        print(f"    {sym:14s} {info['count']:6d} {avg_r:+8.2f}%")


def main():
    parser = argparse.ArgumentParser(description='Standard Rolling Backtest (No Look-Ahead)')
    parser.add_argument('--pool', type=int, default=10, help='Pool size (Top N)')
    parser.add_argument('--days', type=int, default=7, help='Forward window days')
    parser.add_argument('--capital', type=float, default=500.0, help='Initial capital (U)')
    parser.add_argument('--min-evals', type=int, default=2, help='Min evaluations to qualify')
    parser.add_argument('--quiet', action='store_true', help='Suppress per-period logs')
    parser.add_argument('--mode', type=str, default='momentum',
                        choices=['momentum', 'v2', 'atr'],
                        help='Selection mode: momentum (old), v2 (three-layer), or atr (pure ATR baseline)')
    parser.add_argument('--rotation-days', type=int, default=None,
                        help='Rotation spacing days for U-1 overlap guard (default: config rotation_days; 0=legacy no-dedup)')
    parser.add_argument('--weak-regime-mr', action='store_true',
                        help='EXPERIMENT (v2 mode): detector-triggered mean-reversion pool in weak regimes')
    parser.add_argument('--mr-threshold', type=float, default=0.0,
                        help='prev_ret detector threshold as decimal (default 0.0 = previous period loss triggers MR)')
    parser.add_argument('--mr-detector', type=str, default='prev_ret',
                        choices=['prev_ret', 'breadth'],
                        help='MR trigger: prev_ret (last period ret < threshold) or breadth (breadth<45%% and stabilizing at rotation date)')
    parser.add_argument('--breadth-gate', action='store_true',
                        help='Enable Breadth Avalanche Gate filter (skip periods during market collapse)')
    parser.add_argument('--factor', type=str, default='dual_mode_1h',
                        help='Alpha factor name (registered in FactorRegistry, default: dual_mode_1h)')
    parser.add_argument('--engine', type=str, default='py',
                        choices=['py', 'rust'],
                        help='Backtest engine: py (Python SLTPEngine) or rust (Rust PyO3 supercomputing core)')
    parser.add_argument('--pools-json', type=str, default=None,
                        help='Explicit precomputed pool snapshot for Rust (not live selection)')
    parser.add_argument('--data-db', type=str, default=None,
                        help='OHLCV database path for Rust (default: configured alpha_os.db)')
    args = parser.parse_args()
    if args.pool <= 0 or args.days <= 0 or not np.isfinite(args.capital) or args.capital <= 0:
        parser.error('pool, days and capital must be positive and finite')
    if args.engine != 'rust' and (args.pools_json is not None or args.data_db is not None):
        parser.error('--pools-json/--data-db apply only to the Rust snapshot path')

    if args.engine == 'rust':
        if not args.pools_json:
            parser.error('Rust requires --pools-json explicitly: it replays a snapshot, not live selection')
        if (args.mode != 'v2' or args.factor != 'dual_mode_1h' or args.min_evals != 2
                or args.days != 14 or args.rotation_days not in (None, 14)
                or args.weak_regime_mr or args.mr_threshold != 0 or args.mr_detector != 'prev_ret'):
            parser.error('Rust snapshot supports v2/dual_mode_1h/14D only; unsupported selection flags must use --engine py')
        import time
        from quant.core.rust_accel import is_rust_available, run_rust_rolling_backtest
        if not is_rust_available():
            parser.error('Rust quant_rs is unavailable; refusing to silently change the requested engine')
        else:
            from quant.config.paths import get_db_path
            db_path = str(Path(args.data_db or get_db_path('alpha_os.db')).resolve())
            pools_path = str(Path(args.pools_json).resolve())
            if not Path(db_path).is_file() or not Path(pools_path).is_file():
                parser.error('Rust OHLCV database and explicit pool snapshot must both exist')
            print('  Selection source: explicit frozen pool snapshot (no dynamic selection)')
            print("=" * 100)
            print("  Standard Rolling Backtest (Rust PyO3 Engine — Supercomputing Core)")
            print(f"  Backtest:  Rust SLTP + Portfolio Engine, T~T+{args.days}D, {args.capital}U, Top {args.pool}")
            if args.breadth_gate:
                print("  Gate:      Breadth Gate ON (Avalanche intercept)")
            print(f"  Data:      {db_path}")
            print(f"             {pools_path}")
            print("=" * 100)
            t0 = time.perf_counter()
            summary = run_rust_rolling_backtest(
                db_path=db_path,
                pools_json_path=pools_path,
                pool_size=args.pool,
                days=args.days,
                capital=args.capital,
                mode='benchmark',
                daily_bucket=False,
                breadth_gate=args.breadth_gate,
            )
            t_ms = (time.perf_counter() - t0) * 1000.0
            print_report(summary, pool_size=args.pool, forward_days=args.days)
            print(f"  [性能] Rust PyO3 全流程耗时: {t_ms:.2f}ms\n")
            return

    mode_label = {
        'momentum': 'Momentum (n_pos x avg_exp + Lifecycle gate)',
        'v2': 'AssetScore v2 (LongTerm rank + Recent eliminate + ATR chain reorder)',
        'atr': 'Pure ATR Baseline (no L_score, top ATR percentile only)',
    }[args.mode]
    
    print("=" * 100)
    print(f"  Standard Rolling Backtest (No Look-Ahead)")
    print(f"  Selection: {mode_label}")
    print(f"  Backtest:  SLTPEngine v2.0, T~T+{args.days}D, {args.capital}U, "
          f"Top {args.pool}, 2x leverage, compound")
    if args.breadth_gate:
        print("  Gate:      Breadth Gate ON (Avalanche intercept)")
    if args.weak_regime_mr:
        print(f"  Experiment: weak_regime_mr=ON — detector={args.mr_detector}"
              + (f"(threshold {args.mr_threshold:.1%})" if args.mr_detector == 'prev_ret'
                 else "(breadth<45% & stabilizing)"))
    print(f"  Data:      universe.db asset_scores + context_features")
    print(f"             stock_perp.db (1H OHLCV)")
    print("=" * 100)
    
    summary = run_rolling_backtest(
        pool_size=args.pool,
        forward_days=args.days,
        initial_capital=args.capital,
        min_evals=args.min_evals,
        verbose=not args.quiet,
        selection_mode=args.mode,
        rotation_days=args.rotation_days,
        weak_regime_mr=args.weak_regime_mr,
        mr_ret_threshold=args.mr_threshold,
        mr_detector=args.mr_detector,
        breadth_gate=args.breadth_gate,
        factor=args.factor,
    )
    
    if summary is None:
        print("No valid backtest results.")
        return
    
    print_report(summary, pool_size=args.pool, forward_days=args.days)


if __name__ == '__main__':
    main()

