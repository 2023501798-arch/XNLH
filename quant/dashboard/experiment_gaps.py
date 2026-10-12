"""回测实验字段完整性判定 (T-BT-06)

纯函数, 无 IO / 无 Flask 依赖 — 面板与测试共用同一处实现。
按实际字段分别判定, 不打包成一句"完整": 任一字段缺失都不被其他项的齐备掩盖。
"""
import json
from typing import Any, Dict, Optional, Tuple

# 新代码 (>= 581ad42) 才写入这三个键; 更早的记录没有。
REQUIRED_CONFIG_KEYS = ('run_config', 'data_manifest', 'periods')


def config_payload(detail: Optional[Dict[str, Any]]) -> Tuple[Optional[Dict], Optional[str]]:
    """解析 config_json。

    返回 (payload, parse_error): 坏 JSON 时 payload 为 None 且 parse_error 非空,
    供调用方区分"记录不存在"与"数据读取/解析失败" — 两者提示与 HTTP 状态都不同。
    """
    raw = detail.get('config_json') if isinstance(detail, dict) else None
    if not raw:
        return {}, None
    try:
        payload = json.loads(raw)
    except Exception as exc:
        return None, f'{type(exc).__name__}: {exc}'
    return (payload if isinstance(payload, dict) else {}), None


def field_gaps(detail: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """字段完整性 — 按实际字段分别判定。

    三类字段各自独立上报:
      * 来源签名   : run_config / data_manifest / periods (新代码才写)
      * 数据覆盖   : periods[].data_coverage (含 requested_end / assets)
      * 交易明细   : entry_time / exit_time / initial_stop / funding_paid

    只统计 detail 中真实存在的字段: 列表行没有 trades/equity_curve
    (list_experiments 不查这两张表), 相应项不出现而不是谎报 0。

    注意 funding_paid=0 是**有效值** (该期无资金费), 只有 None 才算未记录;
    旧库经 ALTER TABLE 补的列默认 0, 不能冒充原始记录 — 由
    `stop_funding_look_migrated` 单独标记这一形态。
    """
    payload, parse_error = config_payload(detail)
    gaps: Dict[str, Any] = {'config_parse_error': parse_error}
    if detail is None:
        gaps['record_missing'] = True
        return gaps
    if payload is None:
        gaps['config_unreadable'] = True
        return gaps

    gaps['config_unreadable'] = False
    gaps['missing_config_keys'] = [k for k in REQUIRED_CONFIG_KEYS if not payload.get(k)]
    gaps['has_source_signature'] = bool(payload.get('data_manifest'))
    gaps['backtest_version'] = (payload.get('run_config') or {}).get('version')

    # 轮换日期筛选 (eval_dates) 与实际回放区间分别取, 不互相顶替
    schedule = (payload.get('run_config') or {}).get('schedule') or {}
    eval_dates = schedule.get('eval_dates') or []
    gaps['eval_dates'] = [str(d)[:10] for d in eval_dates]
    periods = payload.get('periods') or []
    gaps['periods_total'] = len(periods)

    # 数据覆盖: 任一 period 缺 data_coverage 或 assets 即记为缺失
    coverage_missing = [p.get('period_idx') for p in periods
                        if not (p.get('data_coverage') or {}).get('assets')]
    gaps['periods_without_coverage'] = coverage_missing
    gaps['has_coverage'] = bool(periods) and not coverage_missing

    if 'trades' in detail:
        trades = detail.get('trades') or []
        gaps['trades_total'] = len(trades)
        gaps['trades_without_time'] = sum(
            1 for t in trades if not t.get('entry_time') or not t.get('exit_time'))
        # initial_stop / funding_paid: 0 是有效值, 只有 None 才算未记录
        gaps['trades_without_stop'] = sum(
            1 for t in trades if t.get('initial_stop') is None)
        gaps['trades_without_funding'] = sum(
            1 for t in trades if t.get('funding_paid') is None)
        # 后补列的默认值痕迹: 全为 0 且时间也缺, 视为迁移默认而非原始记录
        gaps['stop_funding_look_migrated'] = bool(trades) and (
            gaps['trades_without_stop'] == 0 and gaps['trades_without_funding'] == 0
            and all(not t.get('initial_stop') and not t.get('funding_paid') for t in trades)
            and gaps['trades_without_time'] == len(trades))

    if 'equity_curve' in detail:
        curve = detail.get('equity_curve') or []
        gaps['curve_points'] = len(curve)
        gaps['curve_collapsed'] = bool(curve) and all(
            not str(c.get('ts') or '').strip() for c in curve)
        dated = [c for c in curve if str(c.get('ts') or '').strip()]
        gaps['curve_first_ts'] = dated[0]['ts'] if dated else None
        gaps['curve_last_ts'] = dated[-1]['ts'] if dated else None
    return gaps
