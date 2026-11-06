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
    get_all_symbols, get_symbols_by_state, update_symbol_state, update_symbol_states,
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
    """统计标的在 hyperliquid_1h.db / stock_perp.db 的 1H K线数量"""
    import sqlite3
    from .config import _STOCK_PERP_DB_PATH
    if not os.path.exists(_STOCK_PERP_DB_PATH):
        return 0

    from quant.hl.symbols import get_symbol_resolver
    resolver = get_symbol_resolver()
    hl_sym = resolver.to_hl_symbol(symbol)
    clean_sym = resolver.from_hl_symbol(symbol)
    candidates = list(dict.fromkeys([hl_sym, symbol, clean_sym, f"{clean_sym}USDT"]))

    conn = sqlite3.connect(_STOCK_PERP_DB_PATH)
    try:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        placeholders = ','.join(['?' for _ in candidates])
        if 'ohlcv_1h' in tables:
            n = conn.execute(
                f"SELECT COUNT(DISTINCT ts) FROM ohlcv_1h WHERE symbol IN ({placeholders})",
                candidates
            ).fetchone()[0]
        elif 'ohlcv' in tables:
            n = conn.execute(
                f"SELECT COUNT(DISTINCT ts) FROM ohlcv WHERE symbol IN ({placeholders}) AND interval='1h'",
                candidates
            ).fetchone()[0]
        else:
            n = 0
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
    """检查是否需要替换生产池中的标的 — v2 冻结口径 (2026-08-22 验收接线)

    U-C1 修复: 冻结头条数字 (+26.92%/Sharpe 5.842) 验证的是 asset_score_v2
    三层选股器 ("Top 5 + 14D 轮换"), 而旧动量版 (n_positive×avg_exp + 加性滞后)
    只是盲测的基线对照组 (+4.66%)。生产轮换源自此切换为 select_pool:

    1. 目标池 = select_pool(今天, production_pool_size)
    2. 现生产 ∉ 目标池 → 降回 SHADOW
       (退出防线 PRODUCTION→DECAY→QUARANTINE 的每日转换评估不受影响)
    3. 目标池中尚非生产者 → 直接晋升 PRODUCTION;
       QUARANTINE/DECAY 受隔离铁律保护绝不晋升。
    动量版 "+10 分滞后" 机制随 momentum 口径退役 — 冻结定义只有 Top5+14D,
    v2 自身的 14D 窗口与健康过滤承担稳定性。momentum_selector 保留作对照实验。
    """
    from datetime import datetime as _dt, timezone as _tz
    from .asset_score_v2 import compute_asset_scores

    pool_size = ROTATION.get('production_pool_size', 5)
    today = _dt.now(_tz.utc).strftime('%Y-%m-%d')
    states = {s['symbol']: s.get('state', 'UNSEEN') for s in get_all_symbols()}
    non_promotable = ('QUARANTINE', 'DECAY')

    try:
        # 排除处于隔离/衰减状态的标的, 保证进入目标池的候选全部达到晋升生产池资格
        candidates = compute_asset_scores(today, pool_size=50)
        eligible = [r for r in candidates if states.get(r['symbol']) not in non_promotable]
        target_rows = eligible[:pool_size]
    except Exception as e:
        print(f"  [Rotation] v2 选股失败, 本期不轮换 (fail-safe): {e}")
        return []
    if not target_rows:
        return []
    target = [r['symbol'] for r in target_rows]
    lscore = {r['symbol']: r.get('L_score') for r in target_rows}

    changes = []
    state_changes = []

    for sym, st in states.items():
        if st == 'PRODUCTION' and sym not in target:
            state_changes.append((sym, 'SHADOW', f"v2轮换: 跌出目标池 Top{pool_size}"))
            changes.append({'action': 'replace', 'out': sym, 'in': None,
                            'reason': f"v2轮换跌出 Top{pool_size}"})
            print(f"  ROTATION: {sym} PRODUCTION → SHADOW (v2 跌出目标池)")

    for sym in target:
        st = states.get(sym, 'UNSEEN')
        if st not in non_promotable and st != 'PRODUCTION':
            state_changes.append((sym, 'PRODUCTION',
                f"v2轮换: 进入目标池 Top{pool_size} (L_score={lscore.get(sym)})"))
            changes.append({'action': 'replace', 'out': None, 'in': sym,
                            'reason': f"v2轮换进入 Top{pool_size}"})
            print(f"  ROTATION: {sym} {st} → PRODUCTION (v2 L_score={lscore.get(sym)})")

    update_symbol_states(state_changes)

    if not changes:
        print(f"  ROTATION: 生产池已与 v2 目标池 Top{pool_size} 一致, 无动作")

    return changes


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
            # 仅当允许轮换时才允许从 SHADOW 晋升 PRODUCTION, 保证 14D 冻结期内池成员数恒定
            if allow_rotation:
                result = _check_shadow_to_production(symbol)
                if result:
                    new_state, reason = result

        elif state == 'PRODUCTION':
            # 仅当允许轮换时才允许从 PRODUCTION 跌入 DECAY, 保证 14D 冻结期内池成员数恒定
            if allow_rotation:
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
