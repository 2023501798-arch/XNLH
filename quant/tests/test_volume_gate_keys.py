"""
Regression Tests: 24H 成交额门禁的键名匹配 (2026-09-29 incident)
=============================================================
事故: universe.db 存 HL 全名 (XYZ-NCLD), alpha_os.db 存裸名 (NCLD) —
门禁查找 symbol in vol_percentile_map 恒 False, 对全部 XYZ- 前缀的
HIP-2 标的静默失效 (NCLD pct=14 / SOFTBANK pct=37 进生产池)。
本文件锁死修复后的行为: 任何名字形式都必须命中同一张门禁表。
"""

import os
import sys
import sqlite3

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from universe.asset_score_v2 import (
    _vol_key_variants,
    _lookup_vol_pct,
    _check_recent_health,
)


def test_key_variants_cover_all_naming_forms():
    """XYZ- 全名 / 裸名 / USDT 后缀必须互达"""
    v = set(_vol_key_variants('XYZ-NCLD'))
    assert {'XYZ-NCLD', 'NCLD', 'NCLDUSDT'} <= v
    v2 = set(_vol_key_variants('NCLD'))
    assert {'XYZ-NCLD', 'NCLD', 'NCLDUSDT'} <= v2
    v3 = set(_vol_key_variants('SNDKUSDT'))
    assert {'SNDKUSDT', 'SNDK', 'XYZ-SNDK'} <= v3


def test_lookup_resolves_across_naming_forms():
    """库名裸名建的表, 宇宙名全名必须查到 (事故核心)"""
    m = {'NCLD': 14.0}
    assert _lookup_vol_pct(m, 'XYZ-NCLD') == 14.0
    m2 = {'XYZ-NCLD': 37.0}
    assert _lookup_vol_pct(m2, 'NCLD') == 37.0
    assert _lookup_vol_pct({}, 'NCLD') is None
    assert _lookup_vol_pct(None, 'NCLD') is None


def _gate_db():
    """构造只含 rolling_eval 的内存库: exp/pf 合格、trend 平稳、样本充足"""
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    conn.execute('''CREATE TABLE rolling_eval (
        symbol TEXT, window TEXT, eval_date TEXT,
        expectancy REAL, pf REAL, trades INTEGER)''')
    # 5 次平稳递增的 30D 评估 (trend >= max_decay_trend)
    for i, (ed, exp) in enumerate([('2026-09-0%d' % d, e) for d, e in
                                   [(1, 0.010), (8, 0.011), (15, 0.012),
                                    (22, 0.013), (25, 0.014)]]):
        conn.execute(
            'INSERT INTO rolling_eval VALUES (?,?,?,?,?,?)',
            ('XYZ-NCLD', '30D', ed, exp, 1.5, 20),
        )
    conn.commit()
    return conn


def _cfg():
    import universe.config as ucfg
    return {'recent_health': dict(ucfg.ASSET_SCORE_V2['recent_health'])}


def test_volume_gate_fires_for_xyz_prefixed_symbol():
    """回归: XYZ- 前缀 + 低成交额百分位必须 FAIL (修复前静默放行)"""
    conn = _gate_db()
    vol_map = {'NCLD': 14.0}  # 库名裸名形式的映射表 (与线上同构)
    r = _check_recent_health('XYZ-NCLD', '2026-09-29', conn, _cfg(), vol_map)
    assert r['pass'] is False
    assert 'vol_pctile=14.0<50.0' in r['reason']


def test_volume_gate_passes_when_liquid():
    """百分位合格时不因流动性被踢"""
    conn = _gate_db()
    vol_map = {'NCLD': 70.0}
    r = _check_recent_health('XYZ-NCLD', '2026-09-29', conn, _cfg(), vol_map)
    assert r['pass'] is True
    assert r['reason'].startswith('PASS')


def test_extend_vol_map_with_aliases():
    """别名补注册: base_asset(库侧名) 的百分位必须补到宇宙侧名字"""
    from universe.asset_score_v2 import _extend_vol_map_with_aliases
    m = {'SKHYNIX': 90.0, 'NCLD': 14.0}
    _extend_vol_map_with_aliases(m, [('XYZ-SKHX', 'SKHYNIX'), ('XYZ-NCLD', 'NCLD'), ('XYZ-BAD', None), ('', 'X')])
    assert m['XYZ-SKHX'] == 90.0
    assert m['SKHX'] == 90.0
    assert m['XYZ-NCLD'] == 14.0
    assert 'XYZ-BAD' not in m  # base_asset 为空不动


def test_missing_symbol_in_map_is_failed():
    """映射表无此符号 (无成交额数据) 时必须拒入 (fail-closed, 宁缺毋滥)"""
    conn = _gate_db()
    r = _check_recent_health('XYZ-NCLD', '2026-09-29', conn, _cfg(), {'OTHERCO': 14.0})
    assert r['pass'] is False
    assert '无法获取成交额数据' in r['reason']

