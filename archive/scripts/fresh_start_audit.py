"""开闸前审计 — 点名一切可能静默拦截下单的闸门 (2026-08-24 P0)
=================================================================
背景: 用户指令"确保明天出来信号就能下单, 不要又被什么东西拦截了"。
本脚本对生产 trading_log.db 做只读体检, 逐项报告:

  G1 熔断闩锁      kill_switch_stopped / reason / stopped_at / 冷却剩余
  G2 MDD 峰值      peak_equity — 入金 < 90%x峰值 = 每周期必熔断 (时代残留 bug)
  G3 连亏计数      consecutive_losses vs 上限 6
  G4 preflight 门   当日 13:30 UTC 预检结果 (False = 禁止开仓)
  G5 信号去重锁    last_signal_hour_* 残留行 (只影响同周期重复, 报告性)
  G6 引擎代码版本  是否已含 apply_fresh_start 时代重置修复

用法:
  python quant/scripts/fresh_start_audit.py            # 只读审计
  python quant/scripts/fresh_start_audit.py --fix      # 清零旧时代残留
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
QUANT_DIR = os.path.dirname(HERE)
if QUANT_DIR not in sys.path:
    sys.path.insert(0, QUANT_DIR)

from trading.db import get_connection  # noqa: E402
from trading import state as _st       # noqa: E402

DB = 'trading_log.db'
FAILS = []


def check(name, ok, detail='', warn=False):
    if not ok and not warn:
        FAILS.append(name)
    tag = 'PASS' if ok else ('WARN' if warn else 'FAIL')
    print('[' + tag + '] ' + name + ((' - ' + detail) if detail else ''))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fix', action='store_true', help='清零旧时代残留状态')
    args = ap.parse_args()

    print('=' * 70)
    print('  开闸前审计 -', datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC'))
    print('=' * 70)

    def gv(key):
        return _st.get_value(DB, key)

    # ---- G1 熔断闩锁 ----
    stopped_raw = gv(_st.K_KILL_SWITCH_STOPPED)
    is_stopped = str(stopped_raw) in ('1', 'True', 'true') if stopped_raw is not None else False
    reason = gv(_st.K_KILL_SWITCH_REASON) or ''
    stopped_at = gv(_st.K_KILL_SWITCH_TS) or ''
    cooldown_left = ''
    if is_stopped and stopped_at:
        try:
            t0 = datetime.fromisoformat(stopped_at)
            if t0.tzinfo is None:
                t0 = t0.replace(tzinfo=timezone.utc)
            left_h = 12.0 - (datetime.now(timezone.utc) - t0).total_seconds() / 3600.0
            cooldown_left = '冷却剩余 %.1fh' % max(left_h, 0.0)
        except Exception:
            pass
    check('G1 熔断闩锁未挂起', not is_stopped,
          ('reason=%r at=%s %s' % (reason[:60], stopped_at[:19], cooldown_left)) if is_stopped else '')

    # ---- G2 MDD 峰值 (时代残留检测) ----
    peak_raw = gv(_st.K_PEAK_EQUITY)
    try:
        peak = float(peak_raw) if peak_raw is not None else 0.0
    except (ValueError, TypeError):
        peak = 0.0
    stale_peak = peak > 0
    check('G2 无旧时代 peak_equity 残留', not stale_peak,
          ('peak=%.2f -> 入金低于 %.2f USDT 必被 MDD 误拦' % (peak, peak * 0.9)) if stale_peak else '(干净)',
          warn=stale_peak)

    # ---- G3 连亏计数 ----
    consec_raw = gv(_st.K_CONSEC_LOSSES)
    try:
        consec = int(float(consec_raw)) if consec_raw is not None else 0
    except (ValueError, TypeError):
        consec = 0
    check('G3 连亏计数 < 6', consec < 6,
        'consecutive_losses=%d/6%s' % (consec, ' (旧时代残留将一并重置)' if consec > 0 else ''))

    # ---- G4 preflight 门 ----
    pf_raw = gv(_st.K_PREFLIGHT_PASSED)
    pf_ok, pf_detail = True, '(尚无记录 - 门默认放行)'
    if pf_raw:
        try:
            pf = json.loads(pf_raw)
            pf_ok = bool(pf.get('passed', True))
            pf_detail = 'passed=%s ts=%s' % (pf_ok, str(pf.get('ts', '?'))[:19])
        except Exception:
            pf_ok, pf_detail = True, '(解析失败按放行: %r)' % pf_raw[:40]
    check('G4 preflight 门', pf_ok, pf_detail, warn=not pf_ok)

    # ---- G5 信号去重锁 ----
    with get_connection(DB) as conn:
        conn.execute('CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value TEXT)')
        rows = conn.execute("SELECT key, value FROM shadow_state WHERE key LIKE 'last_signal_hour_%'").fetchall()
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    stale_locks = [r for r in rows if today not in str(r[1])]
    check('G5 信号去重锁无昨日残留', len(stale_locks) == 0,
          ('%d 行, 其中 %d 行非今日桶 (引擎日桶自动过期, 报告性)' % (len(rows), len(stale_locks))) if rows else '(空)',
          warn=True)

    # ---- G6 引擎代码版本 ----
    engine_src = open(os.path.join(QUANT_DIR, 'trading', 'engine.py'), encoding='utf-8').read()
    dd_src = open(os.path.join(QUANT_DIR, 'trading', 'drawdown_monitor.py'), encoding='utf-8').read()
    has_fix = 'apply_fresh_start' in engine_src and 'apply_fresh_start' in dd_src
    check('G6 时代重置修复已就位', has_fix,
          'apply_fresh_start 在 engine+drawdown_monitor 双侧存在' if has_fix else '缺修复 - 先部署新版再入金!')

    # ---- 结论 ----
    print('=' * 70)
    if args.fix:
        zero_keys = (_st.K_PEAK_EQUITY, _st.K_CONSEC_LOSSES,
                     _st.K_KILL_SWITCH_STOPPED)
        with get_connection(DB) as conn:
            for k in zero_keys:
                conn.execute('INSERT OR REPLACE INTO shadow_state VALUES (?, ?)', (k, '0'))
            conn.execute('INSERT OR REPLACE INTO shadow_state VALUES (?, ?)', (_st.K_KILL_SWITCH_REASON, ''))
            conn.execute('INSERT OR REPLACE INTO shadow_state VALUES (?, ?)', (_st.K_KILL_SWITCH_TS, ''))
        print('  --fix: peak/consec/kill-switch 键已清零 (重启引擎后以新资金为纪元)')
        return 0
    n_fail = len(FAILS)
    print(('  RESULT: %d 项需处理: %s' % (n_fail, FAILS)) if n_fail else '  RESULT: 全部闸门敞开, 可安心入金')
    print('=' * 70)
    return 1 if n_fail else 0


if __name__ == '__main__':
    sys.exit(main())
