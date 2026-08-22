"""
Symbol Registry — 慢速轮换状态机
===================================

UNSEEN → QUALIFIED → SHADOW → PRODUCTION → DECAY → QUARANTINE → (back to QUALIFIED)

核心原则:
  1. 入选快 — 新机会当天可进 Shadow
  2. 出选慢 — 生产标的必须连续多次恶化才退出
  3. 滞后机制 — 新标的 Score > 当前最低 + 10 才候选替换
  4. 连续确认 — 连续 2 次评估都满足条件才执行

轮换条件 (两边同时满足):
  - 新标的: 足够优秀 (Score > current_min + margin)
  - 老标的: 足够差 (Score < exit_floor, 连续 N 次)
"""
# P# 修复 (2026-08-22 回炉): 引入 os 供 _count_1h_bars 检查 stock_perp.db 存在性 (修复清单 #10)
import os
from datetime import datetime, timezone
from typing import Optional, List
from .db import (
    get_all_symbols, get_symbols_by_state, update_symbol_state,
    get_latest_eval, get_symbol_info, get_score_history,
    get_latest_scores, get_latest_score,
)
from .config import GATES, ROTATION
from .momentum_selector import compute_momentum_score


def _days_since(state_since: str) -> int:
    if not state_since:
        return 0
    try:
        dt = datetime.fromisoformat(state_since.replace('Z', '+00:00'))
        return (datetime.now(timezone.utc) - dt).days
    except Exception:
        return 0


def _check_consecutive_scores(symbol: str, min_score: float, n: int) -> bool:
    """检查连续 N 次评估是否都达标 (用 final_score)"""
    history = get_score_history(symbol, limit=n)
    if len(history) < n:
        return False
    return all(h.get('final_score', h.get('quality_score', 0)) >= min_score for h in history)


def _check_consecutive_low(symbol: str, max_score: float, n: int) -> bool:
    """检查连续 N 次评估是否都低于门槛 (用 final_score)"""
    history = get_score_history(symbol, limit=n)
    if len(history) < n:
        return False
    return all(h.get('final_score', h.get('quality_score', 0)) < max_score for h in history)


# ===== 入选转换 (快) =====

# P# 修复 (2026-08-22 回炉): 首次让 GATES['unseen_to_qualified']['min_bars']=720 承诺生效 —
#   此前晋级检查从不核对 K 线数量, 新标的可在数据不足时晋级。bar 数查询复用
#   rolling_engine._load_1h_data 同源访问方式 (selection/stock_perp.db 的 ohlcv 表,
#   interval='1h'), 只做 COUNT 不加载全量行。
def _count_1h_bars(symbol: str) -> int:
    """统计标的在 stock_perp.db 的 1H K线数量"""
    import sqlite3
    from .config import _STOCK_PERP_DB_PATH
    if not os.path.exists(_STOCK_PERP_DB_PATH):
        return 0
    conn = sqlite3.connect(_STOCK_PERP_DB_PATH)
    try:
        n = conn.execute(
            "SELECT COUNT(*) FROM ohlcv WHERE symbol=? AND interval='1h'",
            (symbol,)
        ).fetchone()[0]
    finally:
        conn.close()
    return n


def _check_unseen_to_qualified(symbol: str, evals: list) -> Optional[tuple]:
    """UNSEEN → QUALIFIED: 有足够数据就晋级"""
    g = GATES['unseen_to_qualified']
    e90 = next((e for e in evals if e['window'] == '90D'), None)
    if not e90:
        return None
    # P# 修复 (2026-08-22 回炉): 数据量门槛首次生效 — 1H bar 数 < min_bars 不晋级
    bars = _count_1h_bars(symbol)
    if bars < g.get('min_bars', 0):
        return None
    # 用 signal_count 作为 bar_count 的代理
    if e90['signal_count'] >= g['min_signals'] or (e90['trades'] > 0):
        return 'QUALIFIED', f"signals={e90['signal_count']}, trades={e90['trades']}, bars={bars}"
    return None


def _check_qualified_to_shadow(symbol: str) -> Optional[tuple]:
    """QUALIFIED → SHADOW: Quality Score 达标 + 连续确认"""
    g = GATES['qualified_to_shadow']
    if _check_consecutive_scores(symbol, g['min_quality_score'], g['sustained_evals']):
        latest = get_latest_score(symbol)
        if latest and latest['quality_score'] >= g['min_quality_score']:
            return 'SHADOW', f"Score={latest['quality_score']:.1f} (连续{g['sustained_evals']}次达标)"
    return None


def _check_shadow_to_production(symbol: str) -> Optional[tuple]:
    """SHADOW → PRODUCTION: 高分 + 连续 3 次确认"""
    g = GATES['shadow_to_production']
    if _check_consecutive_scores(symbol, g['min_quality_score'], g['sustained_evals']):
        latest = get_latest_score(symbol)
        if latest:
            # 检查无重大 decay
            if g['no_major_decay'] and latest['decay_score'] < -0.3:
                return None
            return 'PRODUCTION', f"Score={latest['quality_score']:.1f} (连续{g['sustained_evals']}次达标)"
    return None


# ===== 退出转换 (慢) =====

def _check_production_to_decay(symbol: str) -> Optional[tuple]:
    """PRODUCTION → DECAY: 连续 2 次低分 + 多窗口同时恶化"""
    g = GATES['production_to_decay']

    # 条件 1: 连续 N 次低于 floor
    if not _check_consecutive_low(symbol, g['quality_score_below'], g['consecutive_low_evals']):
        return None

    # 条件 2: 多窗口同时恶化 (30D 和 60D 的 PF 都 < 1.0)
    evals = get_latest_eval(symbol)
    e30 = next((e for e in evals if e['window'] == '30D'), None)
    e60 = next((e for e in evals if e['window'] == '60D'), None)

    multi_degrade = False
    if e30 and e60:
        if e30['pf'] < 1.0 and e60['pf'] < 1.0:
            multi_degrade = True

    if not multi_degrade:
        return None

    latest = get_latest_score(symbol)
    score_val = latest['quality_score'] if latest else 0
    return 'DECAY', f"Score={score_val:.1f} (<{g['quality_score_below']} 连续{g['consecutive_low_evals']}次, 30D+60D双恶化)"


# P# 修复 (2026-08-22 回炉): 删除未使用形参 days_in_state (grep 全部调用点仅
#   evaluate_transitions 一处传实参, 函数体从未读取); 如实说明现状:
#   DECAY→QUARANTINE 无观察期(天数)门槛, 仅按连续 N 次评估仍低分判定。
def _check_decay_to_quarantine(symbol: str) -> Optional[tuple]:
    """DECAY → QUARANTINE: 持续恶化 (无观察期 — 不检查在 DECAY 状态停留的天数)"""
    g = GATES['decay_to_quarantine']

    # 连续 N 次评估仍在 decay 范围
    history = get_score_history(symbol, limit=g['sustained_decay_evals'])
    if len(history) < g['sustained_decay_evals']:
        return None

    if all(h['quality_score'] < ROTATION['exit_score_floor'] for h in history):
        return 'QUARANTINE', f"Score持续低于{ROTATION['exit_score_floor']} ({g['sustained_decay_evals']}次评估)"
    return None


def _check_quarantine_to_qualified(symbol: str) -> Optional[tuple]:
    """QUARANTINE → QUALIFIED: 恢复"""
    g = GATES['quarantine_to_qualified']
    if _check_consecutive_scores(symbol, g['min_quality_score'], g['sustained_evals']):
        latest = get_latest_score(symbol)
        if latest:
            return 'QUALIFIED', f"Score恢复到{latest['quality_score']:.1f} (连续{g['sustained_evals']}次达标)"
    return None


# ===== 生命周期优先级轮换 =====

# 生命周期优先级 (7 状态):
# 进场偏好: RISING > MATURE > EMERGING
# 出场偏好: WEAK > DECAYING
# NEW 只进 Shadow, 不进 Production
# QUARANTINE 禁止重新进入
LIFECYCLE_RANK = {
    'RISING': 7,
    'MATURE': 6,
    'EMERGING': 5,
    'NEW': 3,
    'DECAYING': 2,
    'WEAK': 1,
    'QUARANTINE': 0,
    'UNKNOWN': 0,  # 向后兼容
}

# 生产池准入: 只有这些状态的标的可以进 Production
PRODUCTION_ELIGIBLE = {'RISING', 'MATURE', 'EMERGING'}
# Shadow 准入: NEW 也可以进 Shadow 积累数据
SHADOW_ELIGIBLE = {'RISING', 'MATURE', 'EMERGING', 'NEW'}


def _check_rotation():
    """检查是否需要替换生产池中的标的

    动量选股版轮换:
    1. 计算所有标的的 momentum_score = 正期望次数 × 平均Exp
    2. 生产池中找 momentum_score 最低的标的
    3. 非生产池中找 momentum_score 最高的候选
    4. 候选 momentum_score > 当前最低 + replacement_margin 才换
       (P# 修复 2026-08-22 回炉: 原"×倍数"表述与 config.py 加性定义不符, 已改正)
    5. Lifecycle 过滤: 候选必须是 RISING/MATURE/EMERGING
    """
    from .momentum_selector import select_production_pool

    all_scores = get_latest_scores()
    if not all_scores:
        return []

    # 用 momentum_score 排序所有标的
    all_momentum = []
    for s in all_scores:
        sym = s['symbol']
        ms = compute_momentum_score(sym)
        ms['state'] = s.get('state', 'UNSEEN')
        all_momentum.append(ms)

    # 分生产池和非生产池
    prod = [m for m in all_momentum if m['state'] == 'PRODUCTION' and m['qualified']]
    candidates = [m for m in all_momentum if m['state'] != 'PRODUCTION' and m['qualified']]
    # Lifecycle 过滤候选
    candidates = [m for m in candidates if m['lifecycle'] in PRODUCTION_ELIGIBLE]

    if not prod or not candidates:
        return []

    # 生产池: momentum_score 最低的
    prod_min = min(prod, key=lambda x: x['momentum_score'])

    # 非生产池: momentum_score 最高的
    cand_max = max(candidates, key=lambda x: x['momentum_score'])

    # 滞后机制: 候选必须比当前最低高 margin 分
    margin = ROTATION['replacement_margin']
    if prod_min['momentum_score'] > 0:
        # P# 修复 (2026-08-22 回炉): config.py 定义 replacement_margin=10 为加性分差
        #   ("当前最低 + 10 才候选替换"), report.py 也按 "+N points" 展示;
        #   原乘性 ×(1+margin/100) 抬高门槛且随分值放大, 口径错误, 改为加性。
        required = prod_min['momentum_score'] + margin
    else:
        # 当前最低是负的, 候选需要正分且至少达到绝对门槛
        # 修复: 不能只要正分就换, 避免少数次幸运正期望替换多次正期望
        required = max(0.0, ROTATION.get('momentum_min_score', 0.1))

    if cand_max['momentum_score'] < required:
        return []

    # 连续确认: 候选最近 N 次评估的 final_score 必须都达到 momentum_min_score 门槛
    confirm_n = ROTATION.get('consecutive_confirm', 2)
    if confirm_n > 1:
        cand_history = get_score_history(cand_max['symbol'], limit=confirm_n)
        if len(cand_history) < confirm_n:
            return []  # 候选历史不足, 不换
        # 检查候选最近 N 次评估是否都达标 (final_score 优先, 回退到 quality_score)
        min_confirm_score = ROTATION.get('exit_score_floor', 45)
        for h in cand_history:
            score_val = h.get('final_score', h.get('quality_score', 0))
            if score_val < min_confirm_score:
                return []  # 候选最近某次评估不达标, 不换
    reason = (
        f"动量轮换: {cand_max['symbol']}(动量分={cand_max['momentum_score']:+.2f} "
        f"正{cand_max['n_positive']}/{cand_max['n_evals']}次) "
        f"替换 {prod_min['symbol']}(动量分={prod_min['momentum_score']:+.2f})"
    )

    update_symbol_state(prod_min['symbol'], 'DECAY',
        f"被替换: 动量分={prod_min['momentum_score']:+.2f}")
    update_symbol_state(cand_max['symbol'], 'PRODUCTION',
        f"动量晋升: 动量分={cand_max['momentum_score']:+.2f}")

    return [{
        'action': 'replace',
        'out': prod_min['symbol'],
        'in': cand_max['symbol'],
        'reason': reason,
    }]


def evaluate_transitions(allow_rotation: bool = True):
    """评估所有标的状态转换 + 检查轮换

    P# 修复 (2026-08-22 回炉): 新增 allow_rotation 形参 — False 时只做状态转换评估、
      跳过池子轮换动作 (_check_rotation), 使 run_daily 可单独按 rotation_days 节流轮换
      而状态机照常运转; 默认 True 保持原有调用方行为不变。
    """
    all_symbols = get_all_symbols()

    transitions = []
    for sym_info in all_symbols:
        symbol = sym_info['symbol']
        state = sym_info['state']
        days = _days_since(sym_info.get('state_since', ''))

        evals = get_latest_eval(symbol)
        if not evals and state != 'UNSEEN':
            continue

        new_state = None
        reason = ''

        if state == 'UNSEEN':
            result = _check_unseen_to_qualified(symbol, evals)
            if result:
                new_state, reason = result

        elif state == 'QUALIFIED':
            result = _check_qualified_to_shadow(symbol)
            if result:
                new_state, reason = result

        elif state == 'SHADOW':
            result = _check_shadow_to_production(symbol)
            if result:
                new_state, reason = result

        elif state == 'PRODUCTION':
            result = _check_production_to_decay(symbol)
            if result:
                new_state, reason = result

        elif state == 'DECAY':
            # P# 修复 (2026-08-22 回炉): 同步删除已移除形参 days_in_state 对应的实参
            result = _check_decay_to_quarantine(symbol)
            if result:
                new_state, reason = result

        elif state == 'QUARANTINE':
            result = _check_quarantine_to_qualified(symbol)
            if result:
                new_state, reason = result

        if new_state and new_state != state:
            update_symbol_state(symbol, new_state, reason)
            transitions.append({
                'symbol': symbol,
                'from': state,
                'to': new_state,
                'reason': reason,
            })
            print(f"  {symbol}: {state} → {new_state} ({reason})")

    # 检查轮换 (循环调用, 支持一次评估替换多个标的)
    # 每次替换 1 对, 然后重新检查是否还有替换需求
    # 上限 production_pool_size 防止极端情况全部替换
    rotations = []
    max_rotations = ROTATION.get('production_pool_size', 10)
    # P# 修复 (2026-08-22 回炉): 轮换动作受 allow_rotation 门控, 与状态转换评估解耦
    if allow_rotation:
        for _ in range(max_rotations):
            r = _check_rotation()
            if not r:
                break
            rotations.extend(r)
            for item in r:
                print(f"  ROTATION: {item['reason']}")

    return transitions + rotations


def get_production_symbols() -> list:
    return get_symbols_by_state('PRODUCTION')


def get_shadow_symbols() -> list:
    return get_symbols_by_state('SHADOW')


def get_state_summary() -> dict:
    all_symbols = get_all_symbols()
    summary = {}
    for s in all_symbols:
        state = s['state']
        if state not in summary:
            summary[state] = []
        summary[state].append(s['stock_code'])
    return summary


if __name__ == '__main__':
    t = evaluate_transitions()
    print(f"\nTransitions: {len(t)}")
