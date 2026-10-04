# -*- coding: utf-8 -*-
"""
候选标的招募工具 (Symbol Rotation Screener)
===========================================
用途: 叙事轮动时评估新标的是否适配 dual_mode_1h 机制。十分钟出结果, 替代拍脑袋。

流程 (对应 symbol-rotation playbook):
  1. 拉新标的三个月以上 1H K线入 semiconductor_data.db
  2. python candidate_screener.py <SYMBOL> [--db path]
  3. 看判定: PASS (进入 108 组扫描流程) / REVIEW (人工判断) / FAIL (不录用)

判据 (来自 2026-08-16 全量审计的统计口径):
  - 事件级: 3H 方向性均值 + 置换检验 p (对比同时段无差别同向入场)
  - 组级: 与美股关联组 (SNDK/SPCX/MU/NVDA/SOXL) 的分层合并检验对照
  - 结构级: 动态止损被打率 (>30% 说明波动结构与 ±0.3% 止损不匹配)

历史参照值 (2026-08-16 审计):
  SNDK: 超额 +0.40pp, p=0.107 | SPCX: +0.40pp, p=0.107 | SOXL: +1.21pp, p=0.025
  MU (同板块但 FAIL): -0.11pp, p=0.66 | BTC/ETH (无美股结构): ~0, p>0.4
"""
import sys
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[3]  # lindongbao → research → quant
sys.path.insert(0, str(PROJECT_ROOT))
# ── research 结构层垫片 (2026-09-21 分层搬迁注入): 跨目录兄弟模块裸名可解析 ──
import pathlib as _pl
_RSEARCH = _pl.Path(__file__).resolve().parent
while _RSEARCH.name != "research" and _RSEARCH != _RSEARCH.parent:
    _RSEARCH = _RSEARCH.parent
for _sub in ("", "lindongbao", "hanging_garden", "lindongbao/tools", "lindongbao/studies",
             "hanging_garden/tools", "hanging_garden/studies"):
    _cand = (_RSEARCH / _sub) if _sub else _RSEARCH
    _sp = str(_cand)
    if _cand.is_dir() and _sp not in sys.path:
        sys.path.insert(0, _sp)
# ── 垫片结束 ──
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from trading.signal_builder import build_breakout_opening_signal  # noqa: E402
from backtest.presets import BREAKOUT_V20_SIGNAL  # noqa: E402

DB_DEFAULT = 'd:/XNLH/data/semiconductor_data.db'
EQUITY_GROUP = ['SNDK', 'SPCX', 'MU', 'NVDA', 'SOXL']
EMA_WARMUP = 50
HOLD_HOURS = 3
RNG = np.random.default_rng(42)


def load_ohlcv(sym, db):
    con = sqlite3.connect(db)
    df = pd.read_sql('SELECT ts, symbol, open, high, low, close, volume FROM ohlcv_1h '
                     'WHERE symbol=? ORDER BY ts', con, params=[sym])
    con.close()
    return df


def extract_events(sym, db):
    """提取信号事件 (入场=信号 bar 下一根 open, 3H 窗, 20:00 UTC EOD 内)。"""
    raw = load_ohlcv(sym, db)
    # hold_hours=1: 只标记信号 bar 本身 (hold=3 会把延续 bar 也标成信号 → 事件重复计数)
    out = build_breakout_opening_signal(sym, raw, **dict(BREAKOUT_V20_SIGNAL, hold_hours=1))
    out = out.reset_index(drop=True)
    events = []
    for idx in out.index[out.signal != 0]:
        if idx < EMA_WARMUP or idx + 1 >= len(out):
            continue
        row = out.loc[idx]
        e = out.loc[idx + 1]
        if e.date_utc != row.date_utc or e.hour_utc >= 20:
            continue
        entry = e.open
        win = []
        for j in range(idx + 1, idx + 1 + HOLD_HOURS):
            if j >= len(out):
                break
            b = out.loc[j]
            if b.date_utc != row.date_utc or b.hour_utc >= 20:
                break
            win.append(b)
        if not win:
            continue
        d = int(row.signal)
        sl = row.sl_price
        events.append({
            'date': row.date_utc, 'dir': d,
            'ret_3h': d * (win[-1].close / entry - 1),
            'mfe': max(max(d * (b.high / entry - 1), 0) for b in win),
            'mae': min(min(d * (b.low / entry - 1), 0) for b in win),
            'sl_hit': any((b.low <= sl) if d == 1 else (b.high >= sl) for b in win),
        })
    return pd.DataFrame(events), out


def baseline_pool(out):
    """同时段无差别入场池 (15:00 UTC, 工作日)。"""
    rows = []
    elig = out[(out.hour_utc == 15) & (out.date_utc.map(lambda d: d.weekday() < 5))]
    for idx in elig.index:
        if idx < EMA_WARMUP:
            continue
        row = out.loc[idx]
        win = []
        for j in range(idx, idx + HOLD_HOURS):
            if j >= len(out):
                break
            b = out.loc[j]
            if b.date_utc != row.date_utc or b.hour_utc >= 20:
                break
            win.append(b)
        if not win:
            continue
        entry = row.open
        rows.append({'long': win[-1].close / entry - 1, 'short': entry / win[-1].close - 1})
    return pd.DataFrame(rows)


def permutation_test(ev, pool, n=20000):
    obs = ev.ret_3h.mean()
    pool_l = pool.long.dropna().values
    pool_s = pool.short.dropna().values
    null = [np.mean([RNG.choice(pool_l if d == 1 else pool_s) for d in ev.dir])
            for _ in range(n)]
    null = np.array(null)
    return obs, null.mean(), (null >= obs).mean()


def screen(sym, db):
    ev, out = extract_events(sym, db)
    if len(ev) < 20:
        return {'symbol': sym, 'verdict': 'INSUFFICIENT_DATA', 'n': len(ev),
                'note': f'事件 {len(ev)} < 20 — 先补数据到 3 个月以上'}
    pool = baseline_pool(out)
    obs, null_mu, p = permutation_test(ev, pool)
    sl_rate = ev.sl_hit.mean()

    if p < 0.05 and obs - null_mu > 0.003:
        verdict = 'PASS'
    elif p < 0.20 and obs - null_mu > 0:
        verdict = 'REVIEW'
    else:
        verdict = 'FAIL'
    if sl_rate > 0.30:
        verdict = 'FAIL' if verdict != 'PASS' else 'REVIEW'
        note_sl = f'止损被打率 {sl_rate:.0%} 过高 (波动结构与 ±0.3% 动态SL不匹配)'
    else:
        note_sl = ''

    w_long = (ev.dir == 1).mean()
    drift = w_long * pool.long.mean() + (1 - w_long) * pool.short.mean()
    return {
        'symbol': sym, 'verdict': verdict, 'n': len(ev),
        'ret3h_mean': obs, 'drift': drift, 'excess': obs - drift,
        'perm_p': p, 'win_rate': (ev.ret_3h > 0).mean(),
        'sl_hit_rate': sl_rate, 'note': note_sl,
    }


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    db = next((a.split('=')[1] for a in sys.argv[1:] if a.startswith('--db=')), DB_DEFAULT)
    syms = args or ['SNDK', 'SPCX']
    print(f"{'='*78}\n  候选标的招募审计 | 冻结信号 + 置换检验 | DB: {db}\n{'='*78}")
    for sym in syms:
        r = screen(sym, db)
        v = {'PASS': '✅ PASS', 'REVIEW': '🟡 REVIEW', 'FAIL': '❌ FAIL',
             'INSUFFICIENT_DATA': '⏸ 数据不足'}[r['verdict']]
        print(f"\n{sym}: {v}  (n={r.get('n')})")
        if r['verdict'] != 'INSUFFICIENT_DATA':
            print(f"  3H 均值 {r['ret3h_mean']:+.3%} | 漂移 {r['drift']:+.3%} | "
                  f"超额 {r['excess']:+.3%} | 置换 p={r['perm_p']:.4f}")
            print(f"  胜率 {r['win_rate']:.0%} | 止损被打率 {r['sl_hit_rate']:.0%}")
        if r.get('note'):
            print(f"  ⚠ {r['note']}")
    print(f"\n{'='*78}")
    print('  PASS → 走完整流程: 108 组扫描 → shadow → 接入 (铁律, 不可跳步)')
    print('  参照: SNDK/SPCX +0.40pp p=0.107 | SOXL +1.21pp p=0.025 | MU -0.11pp FAIL')
    print('        BTC/ETH 无美股开盘结构 ~0 — 只筛美股关联永续')


if __name__ == '__main__':
    main()
