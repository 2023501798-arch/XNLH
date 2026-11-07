"""check_breadth.judge() 单元测试 — 合成宇宙验证状态机语义。

构造: 60 标的 × 60 天 (日频价格, 写成 24 根/小时的 1H bar):
  - 30 个稳健标的 (100 + 0.01*day, 恒在 20 日线上方)
  - 30 个崩盘标的 (day<38: 100 + 0.5*day 上方; day>=38: 50 崩至下方)
已知解: day38 起崩盘标的跌破 20 日线 (B 100%→50%), 7d 前参照 100% →
day38 唯一触发日 (2026-07-09); day59 判定 = ON + needs_human (38→59 超 7
天无恢复); day34 判定 = OFF (崩盘前)。
"""
import sqlite3
import sys
import os
from datetime import datetime, timedelta, timezone

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, '..', '..'))

import importlib.util
_CB = os.path.abspath(os.path.join(_HERE, '..', 'scripts', 'check_breadth.py'))
_spec = importlib.util.spec_from_file_location('check_breadth_test_mod', _CB)
cb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cb)

BASE = datetime(2026, 6, 1, tzinfo=timezone.utc)


def _mk_db(path, n_sym=60, n_days=60, crash_day=38):
    conn = sqlite3.connect(path)
    conn.execute(
        'CREATE TABLE ohlcv_1h (ts TEXT, symbol TEXT, open REAL, high REAL, '
        'low REAL, close REAL, volume REAL, PRIMARY KEY (ts, symbol))')
    rows = []
    for si in range(n_sym):
        sym = f'SYM{si:03d}'
        crasher = si >= n_sym // 2
        for d in range(n_days):
            price = 50.0 if (crasher and d >= crash_day) else 100.0 + d * (0.5 if crasher else 0.01)
            for h in range(24):
                ts = (BASE + timedelta(days=d, hours=h)).strftime('%Y-%m-%d %H:%M:%S')
                rows.append((ts, sym, price, price, price, price, 100.0))
    conn.executemany('INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', rows)
    conn.commit()
    conn.close()
    return str(path)


def test_judge_off_before_crash(tmp_path):
    db = _mk_db(tmp_path / 'b.db')
    res = cb.judge(db_path=db, day='2026-07-05', align_universe=False)   # day 34, 崩盘前 (合成宇宙不对齐 HL)
    assert res['state'] == 'OFF'
    assert res['new_trigger'] is False
    assert res['cycle'] is None
    assert abs(res['b_now'] - 1.0) < 0.01          # 全员在线上方


def test_judge_on_after_crash(tmp_path):
    """B 恒 50% 的「浅急坠」场景 —— 旧口径下的死锁定格。

    T-68 (2026-09-15) 行为变更: 旧单通道口径要求"跌破 30%"才能恢复, 而本场景
    B 恒 50% 永不满足 → resume 恒为 None → 门禁无限期 ON (死锁), 唯一出口是
    人工执行 "7 天无恢复" 重判条款 —— 旧断言 needs_human is True 正是该死锁的
    证据。新双通道口径下, "不再急坠"通道会在 7 日回撤修复后自然放行。
    """
    db = _mk_db(tmp_path / 'b.db')
    # 恢复前（触发日 07-09 之后）: 门禁 ON, 且双通道已算出恢复日
    res = cb.judge(db_path=db, day='2026-07-11', exclude_low_vol_pct=0.0,
                   align_universe=False)
    assert res['state'] == 'ON'
    assert res['cycle']['trigger'] == '2026-07-09'  # day 38 唯一触发日
    assert res['cycle']['below_30'] is None        # 全程未跌破 30%
    assert res['cycle']['resume'] is not None, '双通道下应算出恢复日 (旧口径恒为 None)'
    assert res['needs_human'] is False, '恢复日已知 → 不再需要人工重判'
    # 最新日（day 59）: 已过恢复日 → 转 OFF（旧口径下此处永久 ON + needs_human）
    res2 = cb.judge(db_path=db, exclude_low_vol_pct=0.0, align_universe=False)
    assert res2['state'] == 'OFF', '★ 死锁已解: 旧口径下此处永久 ON'
    assert res2['cycle'] is None
    assert res2['needs_human'] is False
    assert abs(res2['b_now'] - 0.5) < 0.01
    assert res2['n_elig'] == 60


def test_judge_confirmation_window_not_early(tmp_path):
    """确认期防抖: 恢复日之前必须保持 ON, 恢复日当天才转 OFF（缺陷 B 的教训）。

    缺陷 B（2026-08 实证）: 旧口径"首次微升即恢复"导致门禁在灾难最深处放行。
    新口径的连续确认必须真正生效 —— 恢复日的前一天仍需 ON。
    """
    db = _mk_db(tmp_path / 'b.db')
    res = cb.judge(db_path=db, day='2026-07-11', exclude_low_vol_pct=0.0,
                   align_universe=False)
    resume = datetime.fromisoformat(res['cycle']['resume'])
    assert resume > datetime(2026, 7, 11), '恢复日应晚于检查日'

    d_before = (resume - timedelta(days=1)).date().isoformat()
    r2 = cb.judge(db_path=db, day=d_before, exclude_low_vol_pct=0.0,
                  align_universe=False)
    assert r2['state'] == 'ON', '恢复日前一天仍须 ON（确认期内不放行）'

    r3 = cb.judge(db_path=db, day=resume.date().isoformat(),
                  exclude_low_vol_pct=0.0, align_universe=False)
    assert r3['state'] == 'OFF', '恢复日当天转 OFF'


def test_judge_fail_on_empty(tmp_path):
    p = str(tmp_path / 'empty.db')
    conn = sqlite3.connect(p)
    conn.execute('CREATE TABLE ohlcv_1h (ts TEXT, symbol TEXT, close REAL)')
    conn.commit()
    conn.close()
    res = cb.judge(db_path=p, align_universe=False)
    assert res['state'] == 'FAIL'
    assert res['reason']


def test_judge_exclude_low_vol_behavior(tmp_path):
    """验证 exclude_low_vol_pct 能正确识别并排除低波标的。"""
    db = _mk_db(tmp_path / 'b.db')
    # 1. 0% 剔除: 维持全量 60 标的
    res_raw = cb.judge(db_path=db, exclude_low_vol_pct=0.0, align_universe=False)
    assert res_raw['n_elig'] == 60

    # 2. 30% 剔除: 稳健标的波动率极低，18 个被过滤，有效标的数降为 42
    res_filtered = cb.judge(db_path=db, exclude_low_vol_pct=0.30, align_universe=False)
    assert res_filtered['n_elig'] == 42
    # 在 day 59 最新日: 崩盘标的价格平盘 21 天 vol=0, 成为最低波被剔除 18 个, 剩下 12 崩盘 + 30 稳健
    # 站上均线比例 = 30 / 42 = 71.43%
    assert abs(res_filtered['b_now'] - (30.0 / 42.0)) < 0.01


def test_judge_channel1_recovery_timing():
    """验证通道 1: 跌破 30% 当日即为最低点时, 反弹首日必须计入第 1 天确认。"""
    import pandas as pd
    # 构造 post 序列:
    # 09-10 触发 (50%), 09-15 跌破 30% (26.5%), 09-16 首升 (44.9%), 09-17 续升 (57.1%)
    post = pd.Series({
        pd.Timestamp('2026-09-10'): 0.50,
        pd.Timestamp('2026-09-11'): 0.515,
        pd.Timestamp('2026-09-12'): 0.50,
        pd.Timestamp('2026-09-13'): 0.309,
        pd.Timestamp('2026-09-14'): 0.382,
        pd.Timestamp('2026-09-15'): 0.265,  # below 30% 且为最低点
        pd.Timestamp('2026-09-16'): 0.449,  # 自最低点回升 18.4pp (>10pp) 且真实上行 -> 第 1 天确认
        pd.Timestamp('2026-09-17'): 0.571,  # 续升 -> 第 2 天确认 (达成)
    })
    below, rise, min_b = cb._resolve(post)
    assert below == pd.Timestamp('2026-09-15')
    assert rise == pd.Timestamp('2026-09-17'), f"应在 09-17 达成 2 日确认, 实际为 {rise}"
    assert abs(min_b - 0.265) < 1e-4




def _mk_dying_db(path, n_sym=60, n_days=80, dead=18, last_day=49):
    """Everything rises; `dead` symbols stop updating after `last_day`, as delisted names do."""
    conn = sqlite3.connect(path)
    conn.execute(
        'CREATE TABLE ohlcv_1h (ts TEXT, symbol TEXT, open REAL, high REAL, '
        'low REAL, close REAL, volume REAL, PRIMARY KEY (ts, symbol))')
    rows = []
    for si in range(n_sym):
        for d in range(last_day + 1 if si < dead else n_days):
            price = 100.0 + d * (0.1 + si * 0.01)
            for h in range(24):
                ts = (BASE + timedelta(days=d, hours=h)).strftime('%Y-%m-%d %H:%M:%S')
                rows.append((ts, f'SYM{si:03d}', price, price, price, price, 100.0))
    conn.executemany('INSERT OR REPLACE INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', rows)
    conn.commit()
    conn.close()
    return str(path)


def _day(n):
    return (BASE + timedelta(days=n)).replace(tzinfo=None)


def test_dead_symbols_block_breadth_forever_by_default(tmp_path):
    b, _, _, _ = cb.load_breadth(_mk_dying_db(tmp_path / 'd.db'), align_universe=False)
    assert b.index[-1] == _day(49)


def test_dead_symbols_leave_the_universe_after_the_grace_period(tmp_path):
    db = _mk_dying_db(tmp_path / 'd.db')
    b, _, n_elig, _ = cb.load_breadth(db, align_universe=False, exclude_low_vol_pct=0.0, dead_after_days=7)
    # Within the grace period a mass stop still looks like a partial refresh and stays invalid.
    assert b.index[-1] == _day(79)
    assert all(_day(d) not in b.index for d in range(50, 56))
    assert _day(56) in b.index
    # Dead names are out of the denominator, so they do not read as "below the average".
    assert int(n_elig[_day(79)]) == 42
    assert b[_day(79)] == 1.0


def test_dropping_dead_symbols_does_not_look_ahead(tmp_path):
    import pandas as pd
    db = _mk_dying_db(tmp_path / 'd.db')
    full, _, _, _ = cb.load_breadth(db, align_universe=False, dead_after_days=7)
    asof = pd.Timestamp(_day(45), tz='UTC')
    earlier, _, _, _ = cb.load_breadth(db, align_universe=False, dead_after_days=7, asof=asof)
    assert earlier.index[-1] < _day(45)
    pd.testing.assert_series_equal(earlier, full.loc[earlier.index], check_freq=False)


def test_backtest_gate_keeps_working_after_symbols_die(tmp_path):
    import pandas as pd
    from types import SimpleNamespace
    from quant.backtest.pipeline.operators.gate import BreadthGateOperator
    from quant.backtest.pipeline.types import UniverseAsset
    db = _mk_dying_db(tmp_path / 'd.db')
    context = SimpleNamespace(extra={}, db_path_alpha=db, data_dir=None)
    decision = BreadthGateOperator(db).evaluate(pd.Timestamp(_day(79) + timedelta(days=1), tz='UTC'), [UniverseAsset('A')], context)
    assert decision.reason == 'ACTIVE' and decision.passed
