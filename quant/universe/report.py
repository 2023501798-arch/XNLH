"""
Daily Universe Report v2 — 生命周期分组
=========================================
按 Lifecycle 分组展示, 不再只按分数排名。

  RISING    ⭐ — 中高分 + 上升趋势 (最值得关注)
  MATURE    — 高分 + 平坦 (已经很强)
  EMERGING  — 中低分 + 上升趋势 (开始改善)
  DECAYING  — 高/中分 + 下降趋势 (正在衰退)
  WEAK      — 低分 + 下降 (淘汰)
"""
from datetime import datetime, timezone
from .db import (
    get_all_symbols, get_symbols_by_state, get_latest_score,
    get_latest_eval, get_state_history, save_daily_report,
    get_latest_scores,
)
from .config import ROTATION


def _format_symbol_line(symbol: str, score: dict, evals: list) -> str:
    """格式化单行报告"""
    stock = symbol.replace('USDT', '')
    sc = score.get('quality_score', 0) if score else 0
    trend = score.get('quality_trend', 0) if score else 0
    lc = score.get('lifecycle', '???') if score else '???'
    trend_str = score.get('trend_scores', '') if score else ''
    breakdown = score.get('score_breakdown', '') if score else ''

    e30 = next((e for e in evals if e['window'] == '30D'), None)
    if e30:
        stats = f"PF={e30['pf']:.2f} Exp={e30['expectancy']:+.2f}% T={e30['trades']} WR={e30['win_rate']:.0f}%"
    else:
        stats = "no data"

    return (f"  {stock:<16s} Q={sc:>5.1f}  G={trend:>+5.1f}  [{lc:<8s}]  "
            f"Scores: {trend_str:<30s}  {stats}  [{breakdown[:70]}]")


def generate_daily_report():
    """生成每日报告 — 按生命周期分组"""
    now = datetime.now(timezone.utc)
    date_str = now.strftime('%Y-%m-%d')

    all_symbols = get_all_symbols()
    all_scores = {s['symbol']: s for s in get_latest_scores()}

    # 按生命周期分组
    lifecycle_groups = {
        'RISING': [],
        'MATURE': [],
        'EMERGING': [],
        'DECAYING': [],
        'WEAK': [],
        'UNKNOWN': [],
    }

    for sym_info in all_symbols:
        symbol = sym_info['symbol']
        score = all_scores.get(symbol, {})
        lc = score.get('lifecycle', 'UNKNOWN') if score else 'UNKNOWN'
        if lc not in lifecycle_groups:
            lifecycle_groups[lc] = []
        lifecycle_groups[lc].append((sym_info, score))

    # 按状态机分组
    states = ['PRODUCTION', 'SHADOW', 'QUALIFIED', 'UNSEEN', 'DECAY', 'QUARANTINE']
    counts = {}
    lines = []

    lines.append("=" * 90)
    lines.append(f"  DAILY UNIVERSE REPORT v2 — {date_str}")
    lines.append(f"  Total symbols: {len(all_symbols)}  |  Frozen Strategy + Adaptive Universe")
    lines.append("=" * 90)

    # === Lifecycle 分组展示 ===
    lines.append(f"\n{'─' * 90}")
    lines.append("  ASSET LIFECYCLE MATRIX")
    lines.append(f"{'─' * 90}")
    lines.append(f"  {'':>2s}Quality Score")
    lines.append(f"  {'':>2s}    High ↑     ② Mature/Rising    ① Decaying")
    lines.append(f"  {'':>2s}    Mid  │   ⭐ RISING / Emerging    Decaying/Weak")
    lines.append(f"  {'':>2s}    Low  ↓   Emerging              Weak")
    lines.append(f"  {'':>2s}           {'─'*20}→ Trend")
    lines.append(f"  {'':>2s}           Negative          Positive")

    for lc in ['RISING', 'MATURE', 'EMERGING', 'DECAYING', 'WEAK', 'UNKNOWN']:
        group = lifecycle_groups.get(lc, [])
        if not group:
            continue

        # 按分数排序
        group.sort(key=lambda x: -x[1].get('quality_score', 0))

        emoji = {'RISING': '⭐', 'MATURE': '✓', 'EMERGING': '↗', 'DECAYING': '↘', 'WEAK': '✗', 'UNKNOWN': '?'}[lc]
        lines.append(f"\n  {emoji} {lc} ({len(group)}):")

        for sym_info, score in group:
            symbol = sym_info['symbol']
            evals = get_latest_eval(symbol)
            lines.append(_format_symbol_line(symbol, score, evals))
            # 生命周期原因
            reason = score.get('lifecycle_reason', '') if score else ''
            if reason:
                lines.append(f"  {'':>18s}  └─ {reason}")

    # === 状态机池展示 ===
    lines.append(f"\n{'─' * 90}")
    lines.append("  POOL STATUS")
    lines.append(f"{'─' * 90}")

    for state in states:
        syms = get_symbols_by_state(state)
        if not syms:
            continue

        counts[state.lower()] = len(syms)
        lines.append(f"\n  {state} ({len(syms)}):")

        for sym_info in sorted(syms, key=lambda s: -all_scores.get(s['symbol'], {}).get('quality_score', 0)):
            symbol = sym_info['symbol']
            score = all_scores.get(symbol, {})
            evals = get_latest_eval(symbol)
            lines.append(_format_symbol_line(symbol, score, evals))

    # === 最近状态变化 ===
    lines.append(f"\n{'─' * 90}")
    lines.append("  RECENT STATE CHANGES:")
    lines.append(f"{'─' * 90}")

    has_changes = False
    for sym_info in all_symbols:
        symbol = sym_info['symbol']
        history = get_state_history(symbol)
        if history:
            latest = history[-1]
            if latest.get('timestamp', '').startswith(date_str):
                stock = symbol.replace('USDT', '')
                lines.append(f"  {stock:<16s} {latest['from_state']} → {latest['to_state']}  ({latest['reason']})")
                has_changes = True

    if not has_changes:
        lines.append("  (no changes today)")

    # === 轮换参数 ===
    lines.append(f"\n{'─' * 90}")
    lines.append("  ROTATION PARAMETERS:")
    lines.append(f"{'─' * 90}")
    lines.append(f"  Eval frequency: {ROTATION['eval_frequency']}")
    lines.append(f"  Replacement margin: +{ROTATION['replacement_margin']} points")
    lines.append(f"  Consecutive confirm: {ROTATION['consecutive_confirm']} evals")
    lines.append(f"  Exit score floor: {ROTATION['exit_score_floor']}")
    lines.append(f"  Lifecycle priority: {' > '.join(ROTATION['lifecycle_priority'])}")

    lines.append("\n" + "=" * 90)

    content = '\n'.join(lines)
    print(content)

    save_daily_report(date_str, content, counts)

    return content


if __name__ == '__main__':
    generate_daily_report()
