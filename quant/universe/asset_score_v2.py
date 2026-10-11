"""
AssetScore v2 — 三层选股引擎
===============================
"选最强的，而不是追最近最强的。"

三层各自职责清晰，不揉成一个神秘 Score:

  1. LongTerm Strength — 主排序键
     全历史 (上线~T-1): PF + Expectancy + WinRate + Stability + 交易数 + MDD
     问题: v2.0 在这个标的上有没有长期结构性优势?
     输出: 0~100 percentile rank, 用于排序

  2. Recent Health — 只负责淘汰坏掉的
     30D/60D/90D: Exp + PF + Trend
     问题: 过去很强，但最近是不是已经坏了?
     输出: PASS / FAIL (不参与排名, 只踢人)

  3. ATR 链式重排层
     当日: ATR percentile (已通过 OOS 验证, Z>3)
     L_score 相近的标的归为同档, 同档内按 ATR 百分位链式重排
     该到什么分就到什么分, 不限单次交换

最终流程:
  Universe 144
      -> 全历史质量排名 (LongTerm percentile rank)
      -> 取强者池 Top 30
      -> Recent Health 淘汰正在坏掉的 (PASS/FAIL)
      -> ATR 链式重排 (同档内按 ATR 完整排序)
      -> 剩下的按 LongTerm 排序
      -> Top 5 (No-Trade: 断崖自动截断)

数据源:
  L: asset_scores 表全历史 (eval_date < T, 严格排他防前视)
  R: rolling_eval 表最近评估 (eval_date < T)
  C: context_features 表当日 (eval_date = T)
"""
import sqlite3
import numpy as np
from datetime import datetime, timezone
from typing import Optional, List, Dict
from .config import _DB_PATH, _STOCK_PERP_DB_PATH, ASSET_SCORE_V2


# ===== 横截面 Percentile Rank =====

def _percentile_rank(values: np.ndarray) -> np.ndarray:
    """将原始值数组转为 0~100 的横截面 percentile rank

    rank = (count of values <= v) / (n - 1) * 100

    所有指标都在同一尺度 (0~100)，可以直接加权。
    """
    if len(values) == 0:
        return np.array([])
    if len(values) == 1:
        return np.array([50.0])
    sorted_vals = np.sort(values)
    ranks = np.empty_like(values, dtype=float)
    for i, v in enumerate(values):
        n_below = np.searchsorted(sorted_vals, v, side='right')
        ranks[i] = (n_below - 1) / (len(values) - 1) * 100.0
    return ranks


# ===== 第一层: LongTerm Strength (主排序) =====

def _compute_long_term_raw(symbol: str, eval_date: str, conn) -> Optional[dict]:
    """计算全历史原始指标

    数据源: asset_scores + rolling_eval 表, eval_date < T (严格排他, 防前视)
    全历史 = 从首次评估到 T-1 日的所有评估记录

    子指标:
      pf          — 30D PF 的中位数 (抗异常值)
      expectancy  — 30D expectancy 的均值
      win_rate    — 所有评估的平均胜率
      stability   — 正期望率 (n_positive / n_evals)
      sample_size — 评估次数
      mdd         — 全历史平均 MDD (越小越好)

    Returns: dict or None (数据不足)
    """
    # asset_scores 表: expectancy_30d, pf_30d, quality_score, lifecycle
    rows = conn.execute('''
        SELECT expectancy_30d, pf_30d, quality_score, lifecycle
        FROM asset_scores
        WHERE symbol=? AND eval_date < ?
        ORDER BY eval_date
    ''', (symbol, eval_date)).fetchall()

    if not rows:
        return None

    exps = [float(r['expectancy_30d']) for r in rows if r['expectancy_30d'] is not None]
    pfs = [float(r['pf_30d']) for r in rows if r['pf_30d'] is not None and float(r['pf_30d']) < 999]

    if not exps:
        return None

    n_evals = len(exps)
    n_positive = sum(1 for e in exps if e > 0)

    # PF: 中位数 (抗异常)
    pf_median = float(np.median(pfs)) if pfs else 0.0
    # Expectancy: 均值
    avg_exp = float(np.mean(exps))
    # Win rate: 从 rolling_eval 拿
    wr_rows = conn.execute('''
        SELECT win_rate FROM rolling_eval
        WHERE symbol=? AND window='30D' AND eval_date < ?
        ORDER BY eval_date
    ''', (symbol, eval_date)).fetchall()
    win_rate = float(np.mean([r['win_rate'] for r in wr_rows if r['win_rate'] is not None])) if wr_rows else 0.0
    # Stability: 正期望率
    positive_rate = n_positive / n_evals if n_evals > 0 else 0.0
    # MDD: 从 rolling_eval 拿
    mdd_rows = conn.execute('''
        SELECT mdd FROM rolling_eval
        WHERE symbol=? AND window='30D' AND eval_date < ?
        ORDER BY eval_date
    ''', (symbol, eval_date)).fetchall()
    mdds = [float(r['mdd']) for r in mdd_rows if r['mdd'] is not None]
    avg_mdd = float(np.mean(mdds)) if mdds else 0.0

    return {
        'pf': pf_median,
        'expectancy': avg_exp,
        'win_rate': win_rate,
        'stability': positive_rate,
        'sample_size': float(n_evals),
        'mdd': avg_mdd,
        # 元数据
        'n_evals': n_evals,
        'n_positive': n_positive,
    }


def _compute_long_term_rank(raw_list: List[dict], cfg: dict) -> List[float]:
    """对全历史原始指标做横截面 percentile rank, 加权汇总为 L_score (0~100)

    L_score 是排序键, 不是"综合分"。它就是"这个标的在全历史中排第几"。
    """
    if not raw_list:
        return []

    weights = cfg['long_term_metrics']
    n = len(raw_list)

    # 收集所有子指标值数组
    pfs = np.array([r['pf'] for r in raw_list])
    exps = np.array([r['expectancy'] for r in raw_list])
    wrs = np.array([r['win_rate'] for r in raw_list])
    stabs = np.array([r['stability'] for r in raw_list])
    samples = np.array([r['sample_size'] for r in raw_list])
    mdds = np.array([r['mdd'] for r in raw_list])

    # Percentile rank (0~100)
    pf_ranks = _percentile_rank(pfs)
    exp_ranks = _percentile_rank(exps)
    wr_ranks = _percentile_rank(wrs)
    stab_ranks = _percentile_rank(stabs)
    sample_ranks = _percentile_rank(samples)
    # MDD: 越小越好, 所以取反 (100 - rank)
    mdd_ranks = 100.0 - _percentile_rank(mdds)

    scores = []
    for i in range(n):
        s = (
            weights['pf'] * pf_ranks[i]
            + weights['expectancy'] * exp_ranks[i]
            + weights['win_rate'] * wr_ranks[i]
            + weights['stability'] * stab_ranks[i]
            + weights['sample_size'] * sample_ranks[i]
            + weights['mdd'] * mdd_ranks[i]
        )
        scores.append(round(s, 1))

    return scores


# ===== 第二层: Recent Health (只淘汰) =====

def _vol_key_variants(symbol: str) -> list:
    """一个符号在选股链路里可能出现的所有名字形式 (2026-09-29 修: 门禁失明)。

    历史成因: universe.db symbols 表存 HL 全名 (XYZ-NCLD), 而 alpha_os.db 的
    ohlcv_1h 存裸名 (NCLD) — 门禁查找 symbol in vol_percentile_map 因此恒 False,
    对全部 HIP-2 (XYZ-) 标的静默失效 (2026-09-29 实测: NCLD pct=14 / SOFTBANK
    pct=37 进生产池)。binance 时代的 USDT 后缀形式一并覆盖。
    """
    if not symbol:
        return []
    base = symbol[:-4] if symbol.endswith('USDT') else symbol
    out = {symbol, base, base + 'USDT'}
    if base.startswith('XYZ-'):
        out.add(base[4:])          # XYZ-NCLD -> NCLD
        out.add(base[4:] + 'USDT')  # binance 时代的裸名 USDT 形式
    else:
        out.add('XYZ-' + base)     # NCLD -> XYZ-NCLD
    return [s for s in out if s]


def _extend_vol_map_with_aliases(vol_percentile_map: dict, alias_rows) -> None:
    """用 symbols 表的 (symbol, base_asset) 把库侧百分位补注册到宇宙侧名字。

    2026-09-29 第二层修复: HL 短代码与 alpha_os 全名是两套名字 (XYZ-SKHX ->
    SKHYNIX, XYZ-SMSN -> SAMSUNG), 仅靠前缀/USDT 变体覆盖不到 — 实测 119 个宇宙
    符号中 17 个在成交额表里无条目 (含旧池成员 SMSN), 门禁被静默跳过。
    symbols.base_asset 存的正是库侧名字, 用它补注册。
    """
    if not vol_percentile_map or not alias_rows:
        return
    for a_sym, a_base in alias_rows:
        if not a_sym or not a_base:
            continue
        pct = None
        for k in _vol_key_variants(a_base):
            if k in vol_percentile_map:
                pct = vol_percentile_map[k]
                break
        if pct is None:
            continue
        for k in _vol_key_variants(a_sym):
            vol_percentile_map[k] = pct


def _lookup_vol_pct(vol_percentile_map: dict, symbol: str):
    """按归一化形式查成交额百分位; 查不到返回 None (调用方按无数据处理)。"""
    if not vol_percentile_map or not symbol:
        return None
    for key in _vol_key_variants(symbol):
        if key in vol_percentile_map:
            return vol_percentile_map[key]
    return None


def build_vol_percentile_map(eval_date: str = None, conn=None, *, asof=None,
                             db_path_alpha=None) -> dict:
    """构建 24H 成交额百分位映射表 (用于流动性门禁)。

    fail-closed: 门禁无法计算 = 宁可不选股, 不带病放行。
    主源 alpha_os.db + 兜底 stock_perp.db, 双双失败则抛出 RuntimeError。
    返回包含各名字变体 (XYZ- 全名/裸名/USDT) 及别名 (base_asset) 的百分位字典。
    """
    if eval_date is None:
        eval_date = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    import pandas as pd
    df_vol = None
    errors = []
    try:
        from quant.config.paths import get_db_path
        alpha_db = db_path_alpha or get_db_path('alpha_os.db')
        # ts 是 1H bar 的开盘时间，决策时刻尚未闭合的 bar 不可见。
        ed_str = (pd.to_datetime(asof, utc=True) - pd.Timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S') if asof is not None else f"{eval_date} 23:59:59"
        comparison = '<='
        conn_alpha = sqlite3.connect(f"file:{alpha_db}?mode=ro", uri=True)
        try:
            sample = conn_alpha.execute('SELECT ts FROM ohlcv_1h WHERE ts IS NOT NULL LIMIT 1').fetchone()
            if sample and isinstance(sample[0], (int, float)):
                ed_str = int(pd.to_datetime(ed_str, utc=True).timestamp() * 1000)
            df_vol = pd.read_sql(f"""
            SELECT symbol, sum(close * volume) as vol_24h
            FROM (
                SELECT symbol, close, volume,
                       row_number() over (partition by symbol order by ts desc) as rn
                FROM ohlcv_1h
                WHERE ts {comparison} ?
            )
            WHERE rn <= 24
            GROUP BY symbol
            """, conn_alpha, params=(ed_str,))
        finally:
            conn_alpha.close()
    except Exception as e1:
        errors.append(f'alpha_os: {type(e1).__name__}: {str(e1)[:120]}')
        df_vol = None

    if (df_vol is None or df_vol.empty) and db_path_alpha is None:
        try:
            conn_sp = sqlite3.connect(_STOCK_PERP_DB_PATH)
            cursor_sp = conn_sp.cursor()
            sp_tables = [r[0] for r in cursor_sp.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            if 'ohlcv_1h' in sp_tables:
                ed_str = (pd.to_datetime(asof, utc=True) - pd.Timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S') if asof is not None else f"{eval_date} 23:59:59"
                sample = conn_sp.execute('SELECT ts FROM ohlcv_1h WHERE ts IS NOT NULL LIMIT 1').fetchone()
                if sample and isinstance(sample[0], (int, float)):
                    ed_str = int(pd.to_datetime(ed_str, utc=True).timestamp() * 1000)
                comparison = '<='
                df_vol = pd.read_sql(f"""
                    SELECT symbol, sum(close * volume) as vol_24h
                    FROM (
                        SELECT symbol, close, volume,
                               row_number() over (partition by symbol order by ts desc) as rn
                        FROM ohlcv_1h
                        WHERE ts {comparison} ?
                    )
                    WHERE rn <= 24
                    GROUP BY symbol
                """, conn_sp, params=(ed_str,))
            elif 'ohlcv' in sp_tables:
                ed_dt = pd.to_datetime(asof if asof is not None else eval_date, utc=True)
                if asof is not None:
                    ed_dt -= pd.Timedelta(hours=1)
                eval_ts_ms = int(ed_dt.timestamp() * 1000)
                comparison = '<='
                df_vol = pd.read_sql(f"""
                    SELECT symbol, sum(close * volume) as vol_24h
                    FROM (
                        SELECT symbol, close, volume,
                               row_number() over (partition by symbol order by ts desc) as rn
                        FROM ohlcv
                        WHERE interval='1h' AND ts {comparison} ?
                    )
                    WHERE rn <= 24
                    GROUP BY symbol
                """, conn_sp, params=(eval_ts_ms,))
            conn_sp.close()
        except Exception as e2:
            errors.append(f'hyperliquid_1h: {type(e2).__name__}: {str(e2)[:120]}')
            df_vol = None

    if df_vol is None or df_vol.empty:
        _msg = (f'[volume-gate] 24H 成交额查询双源失败, 流动性门禁不可用 — '
                f'中止选股 (fail-closed): {"; ".join(errors) or "两源均返回空"}')
        print(f'CRITICAL: {_msg}')
        if asof is None:
            try:
                from trading.alert import TelegramAlert
                TelegramAlert().error(_msg)
            except Exception:
                pass
        raise RuntimeError(_msg)

    vol_percentile_map = {}
    if not df_vol.empty:
        v_vals = sorted([(r['symbol'], float(r['vol_24h'])) for _, r in df_vol.iterrows()],
                        key=lambda x: x[1])
        n_vol = len(v_vals)
        if n_vol > 1:
            for idx, (sym, val) in enumerate(v_vals):
                pct = idx / (n_vol - 1) * 100.0
                for key in _vol_key_variants(sym):
                    vol_percentile_map[key] = pct

    # 别名补注册
    close_conn = False
    if conn is None:
        conn = sqlite3.connect(_DB_PATH)
        close_conn = True
    try:
        alias_rows = conn.execute('SELECT symbol, base_asset FROM symbols').fetchall()
        _extend_vol_map_with_aliases(vol_percentile_map, alias_rows)
    except Exception:
        pass
    finally:
        if close_conn:
            conn.close()

    return vol_percentile_map


def _check_recent_health(symbol: str, eval_date: str, conn, cfg: dict,
                         vol_percentile_map: dict = None) -> dict:
    """检查近期健康度与流动性门禁: PASS / FAIL

    只踢人, 不抬人。不能因为最近牛就把平庸标的扶成冠军。

    淘汰条件 (任一满足 = FAIL):
      1. 近 30D 期望 < min_exp_30d (严重恶化)
      2. 近 30D PF < min_pf_30d (严重恶化)
      3. 近期趋势斜率 < max_decay_trend (持续恶化)
      4. 24H 成交额百分位 < min_volume_percentile (流动性不足, 相对全库)
         — 2026-09-29 修复前对 XYZ- 前缀的 HIP-2 标静默失效, 见 _vol_key_variants

    Returns:
        {
            'pass': bool,
            'exp_30d': float,
            'pf_30d': float,
            'trend': float,
            'reason': str,
        }
    """
    thresholds = cfg['recent_health']

    # 取最近的 30D rolling_eval (严格 < T, 防前视)
    rows = conn.execute('''
        SELECT window, expectancy, pf, trades
        FROM rolling_eval
        WHERE symbol=? AND window='30D' AND eval_date < ?
        ORDER BY eval_date DESC
        LIMIT 1
    ''', (symbol, eval_date)).fetchall()

    exp_30d = None
    pf_30d = None
    trades_30d = None
    for r in rows:
        exp_30d = float(r['expectancy']) if r['expectancy'] is not None else None
        pf_30d = float(r['pf']) if r['pf'] is not None else None
        trades_30d = int(r['trades']) if r['trades'] is not None else None

    # Trend: 历史 30D expectancy 序列斜率 (用最近 5 次, 不是最早 5 次)
    hist_rows = conn.execute('''
        SELECT expectancy FROM rolling_eval
        WHERE symbol=? AND window='30D' AND eval_date < ?
        ORDER BY eval_date DESC
        LIMIT 5
    ''', (symbol, eval_date)).fetchall()

    trend = 0.0
    if len(hist_rows) >= 2:
        # DB 返回 DESC (最新在前), 翻转为 ASC (时间顺序) 再拟合
        exps_hist = [float(r['expectancy']) for r in reversed(hist_rows) if r['expectancy'] is not None]
        if len(exps_hist) >= 2:
            x = np.arange(len(exps_hist), dtype=float)
            y = np.array(exps_hist, dtype=float)
            if np.std(x) > 0:
                trend = float(np.polyfit(x, y, 1)[0])

    # 判断 PASS / FAIL
    # U-2 修复: 无 30D 评估记录时 (exp/pf 为 None) 不做数值比较, 直接判 NEW/DATA-INSUFFICIENT,
    # 既不静默误杀 (旧版 pf=0 恒 FAIL) 也不崩溃 (上一版 None<float TypeError)
    if exp_30d is None or pf_30d is None:
        return {
            'pass': False,
            'exp_30d': None,
            'pf_30d': None,
            'trend': round(trend, 4),
            'reason': 'FAIL: no_30d_eval (insufficient history)',
        }

    reasons = []
    # T-74 (2026-09-20): 30D 交易笔数不足时, exp/pf 是统计噪声而非标的真实劣化,
    # **不得用作淘汰判据** —— 否则 6~7 笔里输两把就把标的判死。
    # 实测: KORU 2026-09-19 T=8 / 胜率 25% / exp=-1.00%; SAMSUNG T=7 / exp=-0.10%。
    # 成因: 09-15 Mode A(插针)退役后信号数腰斩, 窗口内交易数由 ~20 笔降至 ~7 笔;
    #       且窗口按自然日滚动, 周末无新交易补入会进一步萎缩样本。
    # 注意: 样本不足时**不写入 reasons**(reasons 非空即判 FAIL), 仅作备注输出。
    min_trades = thresholds.get('min_trades_30d', 0)
    low_sample = (trades_30d is not None and min_trades > 0 and trades_30d < min_trades)
    if low_sample:
        note = f"[LOW_SAMPLE trades_30d={trades_30d}<{min_trades}: exp/pf 判据豁免]"
    else:
        note = ""
        if exp_30d < thresholds['min_exp_30d']:
            reasons.append(f"exp_30d={exp_30d:.3f}<{thresholds['min_exp_30d']}")
        if pf_30d < thresholds['min_pf_30d']:
            reasons.append(f"pf_30d={pf_30d:.2f}<{thresholds['min_pf_30d']}")
    if trend < thresholds['max_decay_trend']:
        reasons.append(f"trend={trend:.4f}<{thresholds['max_decay_trend']}")

    min_vol_pctile = thresholds.get('min_volume_percentile', 0.0)
    if min_vol_pctile > 0:
        sym_vol_pct = _lookup_vol_pct(vol_percentile_map, symbol)
        if sym_vol_pct is None:
            reasons.append("vol_pctile=None (无法获取成交额数据，拒绝准入)")
        elif sym_vol_pct < min_vol_pctile:
            reasons.append(f"vol_pctile={sym_vol_pct:.1f}<{min_vol_pctile} (流动性不足)")

    passed = len(reasons) == 0
    if passed:
        reason_str = ("PASS " + note).strip()
    else:
        reason_str = "FAIL: " + "; ".join(reasons) + ("  " + note if note else "")

    return {
        'pass': passed,
        'exp_30d': round(exp_30d, 4),
        'pf_30d': round(pf_30d, 3),
        'trend': round(trend, 4),
        'trades_30d': trades_30d,          # T-74: 样本量可观测, 便于判断期望是否可信
        'low_sample': low_sample,          # T-74: True = exp/pf 判据已豁免
        'reason': reason_str,
    }


# ===== 第三层: ATR 链式重排层 =====

def _get_atr_info(symbol: str, eval_date: str, conn,
                  atr_percentile_map: dict = None) -> dict:
    """获取 ATR 信息 (用于链式重排层)

    ATR 已通过 OOS 验证 (Z>3)。
    L_score 相近 (差 <= tie_range) 的标的归为同档, 同档内按 ATR 链式交换 (pct_diff 门槛)。
    """
    row = conn.execute('''
        SELECT atr_pct FROM context_features
        WHERE symbol=? AND eval_date=?
    ''', (symbol, eval_date)).fetchone()

    if not row or row['atr_pct'] is None:
        return {'atr_pct': 0.0, 'atr_percentile': 50.0}

    atr_val = float(row['atr_pct'])
    if atr_percentile_map and symbol in atr_percentile_map:
        pctile = atr_percentile_map[symbol]
    else:
        pctile = 50.0

    return {
        'atr_pct': round(atr_val, 6),
        'atr_percentile': round(pctile, 1),
    }


# ===== 主函数 =====

def compute_asset_scores(eval_date: str,
                           symbols: List[str] = None,
                           db_path: str = None,
                           pool_size: int = None,
                           min_evals: int = None,
                           vol_percentile_map: dict = None,
                           context_before: str = None,
                           read_only: bool = False) -> List[dict]:
    """计算所有标的的三层评估

    流程:
      1. 获取所有有足够数据的标的
      2. 计算全历史原始指标 -> 横截面 percentile rank -> L_score
      3. 按 L_score 降序, 取 Top 30 (强者池)
      4. 对强者池做 Recent Health 检查 (PASS/FAIL) — 只踢坏掉的
      5. 剩下的按 L_score 排序, ATR 做链式重排 (同档内按 ATR 百分位链式交换, pct_diff 门槛)
      6. No-Trade: 断崖自动截断
      7. 滞后换血: 不疯狂换标的

    Returns:
        List[dict], 按 L_score 降序, 只包含通过所有检查的标的
    """
    cfg = ASSET_SCORE_V2
    # U-4 修复: 允许调用方覆盖最低评估次数门槛 (CLI --min-evals 此前被静默忽略)
    effective_min_evals = min_evals if min_evals is not None else cfg['min_evals']
    source = db_path or _DB_PATH
    conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True) if read_only else sqlite3.connect(source)
    conn.row_factory = sqlite3.Row
    # P# 修复 (2026-08-22 回炉): 主函数连接改由 try/finally 保证关闭 — 原实现仅在
    #   空结果早退与正常收尾两处 close, 中途抛异常会泄漏 sqlite 连接。
    try:
        # 日级特征没有发布时刻；零点回测保守地只采用此前评估日。
        context_date = eval_date
        if context_before is not None:
            context_date = conn.execute('SELECT max(eval_date) FROM context_features WHERE eval_date < ?',
                                        (context_before,)).fetchone()[0] or ''
        # 获取所有标的
        if symbols is None:
            symbols = [r[0] for r in conn.execute(
                'SELECT symbol FROM symbols ORDER BY symbol').fetchall()]

        # ===== Step 1: 计算全历史原始指标 =====
        raw_list = []
        for sym in symbols:
            lt = _compute_long_term_raw(sym, eval_date, conn)
            if lt is None:
                continue
            if lt['n_evals'] < effective_min_evals:
                continue
            raw_list.append({
                'symbol': sym,
                'long_term': lt,
            })

        if not raw_list:
            return []

        # ===== Step 2: 横截面 percentile rank -> L_score =====
        lt_raws = [r['long_term'] for r in raw_list]
        l_scores = _compute_long_term_rank(lt_raws, cfg)

        for i, r in enumerate(raw_list):
            r['L_score'] = l_scores[i]

        # 按 L_score 降序
        raw_list.sort(key=lambda x: -x['L_score'])

        # ===== Step 3: 取强者池 Top N =====
        strong_pool = raw_list[:cfg['strong_pool_size']]

        # ===== 计算 ATR 百分位映射 =====
        # 当日所有标的的 ATR -> 百分位
        atr_rows = conn.execute('''
            SELECT symbol, atr_pct FROM context_features
            WHERE eval_date=?
        ''', (context_date,)).fetchall()

        atr_percentile_map = {}
        if atr_rows:
            atr_vals = sorted([(r['symbol'], float(r['atr_pct'])) for r in atr_rows if r['atr_pct'] is not None],
                              key=lambda x: x[1])
            n_atr = len(atr_vals)
            if n_atr > 1:
                for idx, (sym, val) in enumerate(atr_vals):
                    atr_percentile_map[sym] = idx / (n_atr - 1) * 100.0

        # ===== 计算 24H 成交额百分位映射 (用于流动性门禁) =====
        if vol_percentile_map is None:
            min_vol_pctile = cfg.get('recent_health', {}).get('min_volume_percentile', 0.0)
            if min_vol_pctile > 0:
                vol_percentile_map = build_vol_percentile_map(eval_date=eval_date, conn=conn)
            else:
                vol_percentile_map = {}

        # ===== Step 4: Recent Health & Liquidity 淘汰 =====
        survivors = []
        for r in strong_pool:
            sym = r['symbol']
            health = _check_recent_health(sym, eval_date, conn, cfg, vol_percentile_map)
            r['recent_health'] = health
            # 记录 ATR 信息 (不做门禁!)
            atr_info = _get_atr_info(sym, context_date, conn, atr_percentile_map)
            r['atr_info'] = atr_info
            if health['pass']:
                survivors.append(r)
            # else: 被淘汰, 不进入下一步

        # ===== Step 5: 按 L_score 排序, ATR 链式重排 =====
        # L_score 差 <= tie_range 的标的是"同档", 同档内做链式 ATR 重排
        # i 是锚点, j 向下扫描所有同档标的, ATR 百分位差 > pct_diff 时交换到 i 位置
        # 交换后 survivors[i] 变成新标的, 继续跟后面的比 (链式传播)
        # 这保证: L_score 差 > tie_range 的标的永远不会被越过 (跨档不交换)
        tie_range = cfg.get('context_reorder_range', 5.0)
        pct_diff = cfg.get('context_pct_diff', 20.0)
        survivors.sort(key=lambda x: -x['L_score'])

        # 链式重排: i 是锚点, j 向下扫描同档标的
        for i in range(len(survivors) - 1):
            j = i + 1
            while j < len(survivors) and survivors[i]['L_score'] - survivors[j]['L_score'] <= tie_range:
                if survivors[j]['atr_info']['atr_percentile'] > survivors[i]['atr_info']['atr_percentile'] + pct_diff:
                    survivors[i], survivors[j] = survivors[j], survivors[i]
                j += 1

        final_candidates = survivors

        # ===== Step 6: No-Trade 断崖截断 =====
        result = []
        for i, r in enumerate(final_candidates):
            if r['L_score'] < cfg['min_long_term_rank']:
                break
            if i > 0:
                gap = result[-1]['L_score'] - r['L_score']
                if gap > cfg['no_trade_gap']:
                    break  # 断崖: 之后的都不选
            result.append(r)

        # 上限: pool_size (外部传参优先, 否则用 config 冻结值)
        final_pool_size = pool_size if pool_size is not None else cfg['pool_size']
        result = result[:final_pool_size]
    finally:
        conn.close()

    # 格式化输出
    output = []
    for i, r in enumerate(result):
        output.append({
            'rank': i + 1,
            'symbol': r['symbol'],
            'eval_date': eval_date,
            'L_score': r['L_score'],
            'recent_health': r['recent_health']['reason'],
            'atr_percentile': r['atr_info']['atr_percentile'],
            'atr_pct': r['atr_info']['atr_pct'],
            # 原始指标 (可解释性)
            'lt_pf': round(r['long_term']['pf'], 3),
            'lt_exp': round(r['long_term']['expectancy'], 4),
            'lt_win_rate': round(r['long_term']['win_rate'], 3),
            'lt_stability': round(r['long_term']['stability'], 3),
            'lt_n_evals': r['long_term']['n_evals'],
            'lt_n_positive': r['long_term']['n_positive'],
            'lt_mdd': round(r['long_term']['mdd'], 3),
            'rt_exp_30d': r['recent_health']['exp_30d'],
            'rt_pf_30d': r['recent_health']['pf_30d'],
            'rt_trend': r['recent_health']['trend'],
            'ctx_atr_pct': r['atr_info']['atr_pct'],
            'ctx_atr_percentile': r['atr_info']['atr_percentile'],
        })

    return output


def select_pool(eval_date: str, pool_size: int = None,
                db_path: str = None) -> List[dict]:
    """选股主函数: 返回 Top N 生产池

    与 rolling_backtest.py 的 select_pool 接口一致,
    方便盲测直接调用。

    Returns:
        List[dict]: 按 L_score 降序, 每个标的包含 symbol + L_score
    """
    results = compute_asset_scores(eval_date, db_path=db_path, pool_size=pool_size)
    # pool_size already applied inside compute_asset_scores (No-Trade truncation + final cut)
    if pool_size and len(results) > pool_size:
        results = results[:pool_size]
    return results


def run_selection(eval_date: str = None, db_path: str = None):
    """执行完整选股流程并打印报告"""
    if eval_date is None:
        eval_date = datetime.now(timezone.utc).strftime('%Y-%m-%d')

    print(f"\n{'=' * 100}")
    print(f"  AssetScore v2 - Three-Layer Selection ({eval_date})")
    print(f"  Layer 1: LongTerm Strength (rank)")
    print(f"  Layer 2: Recent Health (eliminate)")
    print(f"  Layer 3: ATR chain reorder")
    print(f"{'=' * 100}")

    results = compute_asset_scores(eval_date, db_path=db_path)

    # 统计淘汰情况
    conn = sqlite3.connect(db_path or _DB_PATH)
    conn.row_factory = sqlite3.Row
    total_symbols = len(conn.execute('SELECT symbol FROM symbols').fetchall())
    conn.close()

    print(f"\n  Universe: {total_symbols} symbols")
    print(f"  Final pool: {len(results)} symbols")

    if results:
        print(f"\n  {'#':>3}  {'Symbol':14s} {'L_score':>7} {'Health':8s} {'ATR':8s} "
              f"{'LT_Exp':>8} {'LT_PF':>6} {'Evals':>5} {'Pos':>4}")
        print("  " + "-" * 90)
        for r in results:
            health_short = "PASS" if "PASS" in r['recent_health'] else "FAIL"
            ctx_short = f"P{r['atr_percentile']:.0f}"
            print(f"  {r['rank']:3d}  {r['symbol']:14s} {r['L_score']:7.1f} "
                  f"{health_short:8s} {ctx_short:8s} "
                  f"{r['lt_exp']:+7.3f}% {r['lt_pf']:6.2f} "
                  f"{r['lt_n_evals']:5d} {r['lt_n_positive']:4d}")

    return results


if __name__ == '__main__':
    run_selection()
