#!/usr/bin/env python3
"""逐 bar 权益曲线对账 (T-65)
==============================================================
背景:
  滚动组合层两侧收益差 0.04%~4.07% (期末 +17.63% vs +6.15%), 但逐笔成交
  价 100% 一致 —— 差异藏在「逐 bar 权益曲线」这个从未被对账过的盲区里。
  `compare_rust_py.py` 只对逐笔成交, 完全没有触及这条曲线。

本工具:
  同跑单标的 → 导出两侧逐 bar `eq` 序列 → 逐 bar diff
  → 定位**第一根对不齐的 bar**(差异起源), 并给出偏差分布与上下文。

用法:
    python quant/scripts/compare_equity_curves.py --symbol SAMSUNG
    python quant/scripts/compare_equity_curves.py --symbols SAMSUNG,KORU --context 3
"""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import tempfile

import numpy as np
import pandas as pd

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)
for _p in (_QUANT_DIR, _PROJECT_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from quant.backtest.engine import SLTPEngine              # noqa: E402
from quant.backtest.presets import BREAKOUT_V20           # noqa: E402
from quant.trading.signal_builder import build_breakout_opening_signal  # noqa: E402
from quant.universe.rolling_backtest import load_ohlcv    # noqa: E402

# 数据目录以 config.paths 单一事实源为准 —— 旧回退 quant/data/ 在数据迁移后指向空壳,
# 且 sqlite 连接会静默重建 0 字节桩 (2026-09-21 修复, 与 code_check/verify_integration 同款)
try:
    from config.paths import DB_ALPHA_OS as _DEFAULT_DB
except Exception:
    _DEFAULT_DB = os.path.join(_PROJECT_DIR, 'data', 'alpha_os.db')
_RUST_BIN = os.path.join(_PROJECT_DIR, 'quant-rs', 'target', 'release', 'backtest-cli')


def run_python_curve(conn, sym):
    """跑 Python SLTPEngine, 返回 (index, eq) —— index 为 UTC DatetimeIndex。"""
    df_sym = load_ohlcv(sym, conn)
    if df_sym.empty or len(df_sym) < 50:
        return None, None, None, None

    df_sym = df_sym.copy()
    base = sym.replace('USDT', '')
    df_sym['symbol'] = base

    first_ts = df_sym['ts'].iloc[0]
    if isinstance(first_ts, (int, float, np.integer, np.floating)) and first_ts > 1e11:
        df_sym['ts'] = pd.to_datetime(df_sym['ts'], unit='ms', utc=True)
    else:
        df_sym['ts'] = pd.to_datetime(df_sym['ts'], utc=True)

    sig_df = build_breakout_opening_signal(base, df_sym, hold_hours=3,
                                           wick_threshold=0.38, body_threshold=0.55)
    if sig_df is None or len(sig_df) < 10:
        return None, None, None, None

    d = sig_df.copy()
    d.index = pd.to_datetime(d['ts'], utc=True)

    cfg = BREAKOUT_V20
    engine = SLTPEngine(
        fixed_sl=cfg['fixed_sl'], trailing_sl=cfg['trailing_sl'],
        take_profit=cfg['take_profit'], pos_size=cfg['pos_size'],
        leverage=cfg['leverage'],
        # 全部取自权威预设, 严禁硬编码 —— T-65 教训: 曾硬编码 slippage=0.0001
        # (而 presets 实为 0.0003), 导致两侧"都用错值而一致", 掩盖真实差异。
        fee=cfg['fee_taker'], fee_taker=cfg['fee_taker'], fee_maker=cfg['fee_maker'],
        slippage=cfg['slippage'], stop_slippage_mult=cfg['stop_slippage_mult'],
        funding_rate_per_8h=cfg.get('funding_rate_per_8h', 0.0),
        # ★ T-65 关键: bar_hours 必须显式传 —— SLTPEngine 默认值是 6, 而权威预设
        # 为 1.0 (1H K线)。漏传会让资金费计提区间从 (T, T+1h] 变成 (T, T+6h],
        # 跨过 08:00 / 16:00 结算点而多计一次 funding —— 实测入场 bar 偏差
        # 0.0002 = funding_rate(0.0001) × sz(2.0), 与逐 bar 偏差逐位吻合。
        bar_hours=cfg['bar_hours'],
        # T-65: 三段式保本必须与权威预设一致 —— Rust 侧此前缺失该逻辑, 补齐后
        # 两侧都需显式启用, 否则对账会因"都没开"而假一致。
        be_threshold=cfg['be_threshold'], be_buffer=cfg['be_buffer'],
        max_hold=cfg['max_hold'], reentry_block=cfg['reentry_block'],
    )
    sig = d['signal'].to_numpy(dtype=int)
    if 'sl_price' in d.columns:
        slp = pd.to_numeric(d['sl_price'], errors='coerce').to_numpy(dtype=float)
    else:
        slp = np.full(len(d), np.nan)

    _stats, _trades, eq = engine.run(d, d['signal'], sl_prices=d.get('sl_price'))
    return d.index, np.asarray(eq, dtype=float), sig, slp


def run_rust_curves(symbols, db_path=None):
    """调 backtest-cli 导出权益曲线, 返回 {symbol: (timestamps, eq)}。

    ⚠ 必须显式传全套参数: CLI 的 `--pos-size` 默认是 **0.20** (= 1/pool_size),
    而 Python 蓝本 `presets.BREAKOUT_V20` 用 **1.0** (单标的满仓, 组合权重在
    组合层处理)。若不传, 两侧单标的 eq 曲线会直接差 **5 倍** —— 实测同一根 bar
    Python 跌 2.4764% / Rust 跌 0.4953%, 比值精确 5.0000 (= pool_size)。

    ⚠ 同样必须显式传 `--db-path`: 此前遗漏导致两侧读不同库 (CLI 落到旧路径空壳),
    表现为"两侧均无数据"的假跳过 —— 2026-09-21 修复。
    """
    cfg = BREAKOUT_V20
    out_path = os.path.join(tempfile.gettempdir(), 'xnlh_rust_equity_dump.json')
    cmd = [_RUST_BIN, '--symbols', ','.join(symbols),
           '--db-path', db_path or _DEFAULT_DB,
           '--pos-size', str(cfg['pos_size']),
           '--leverage', str(cfg['leverage']),
           '--fixed-sl', str(cfg['fixed_sl']),
           '--trailing-sl', str(cfg['trailing_sl']),
           '--take-profit', str(cfg['take_profit']),
           '--be-threshold', str(cfg['be_threshold']),
           '--be-buffer', str(cfg['be_buffer']),
           '--max-hold', str(cfg['max_hold']),
           '--equity-out', out_path, '--json']
    res = subprocess.run(cmd, cwd=_PROJECT_DIR, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[rust] 退出码 {res.returncode}\n{res.stderr[-800:]}")
        return {}
    with open(out_path, encoding='utf-8') as f:
        raw = json.load(f)
    out = {}
    for sym, payload in raw.items():
        idx = pd.to_datetime(payload['timestamps'], utc=True)
        eq = np.asarray(payload['equity'], dtype=float)
        sig = np.asarray(payload.get('signals', []), dtype=int)
        raw_slp = payload.get('sl_prices', [])
        slp = np.array([np.nan if v is None else v for v in raw_slp], dtype=float)
        out[sym] = (idx, eq, sig, slp)
    return out


def compare_one(sym, conn, rust_curves, context=2, tol=1e-9):
    print('=' * 92)
    print(f'  标的 {sym}')
    print('=' * 92)

    parsed = run_python_curve(conn, sym)
    if parsed[1] is None:
        print('  ⚠ Python 侧数据不足或缺信号, 跳过')
        return None
    py_idx, py_eq, py_sig, py_slp = parsed

    rs = rust_curves.get(sym)
    if rs is None:
        print('  ⚠ Rust 侧无该标的序列, 跳过')
        return None
    _rs_idx, rs_eq, rs_sig, rs_slp = rs

    print(f'  Python bars = {len(py_eq):6d}   |   Rust bars = {len(rs_eq):6d}')
    n = min(len(py_eq), len(rs_eq))
    if len(py_eq) != len(rs_eq):
        print(f'  ⚠ bar 数不同 —— 对比公共窗口 {n} 根')

    py_eq, rs_eq = py_eq[:n], rs_eq[:n]
    py_sig, rs_sig = py_sig[:n], rs_sig[:n]
    py_slp, rs_slp = py_slp[:n], rs_slp[:n]

    # ---- 第 1 层: 信号序列 (整数, 应逐 bar 完全一致) ----
    sig_bad = np.where(py_sig != rs_sig)[0]
    print(f'\n  [1/3] 信号序列    不一致 bar = {len(sig_bad)}/{n}')
    if len(sig_bad):
        f = int(sig_bad[0])
        pv = dict(zip(*[a.tolist() for a in np.unique(py_sig, return_counts=True)]))
        rv = dict(zip(*[a.tolist() for a in np.unique(rs_sig, return_counts=True)]))
        print(f'        首根不一致 #{f} ({py_idx[f]})  Python={py_sig[f]}  Rust={rs_sig[f]}')
        print(f'        分布 Python {pv}   Rust {rv}')

    # ---- 第 2 层: 动态止损价 ----
    nan_py, nan_rs = np.isnan(py_slp), np.isnan(rs_slp)
    slp_diff = np.abs(py_slp - rs_slp)
    slp_bad = np.where((nan_py != nan_rs) | (~nan_py & ~nan_rs & (slp_diff > 1e-9)))[0]
    print(f'  [2/3] 动态止损价  不一致 bar = {len(slp_bad)}/{n}')
    if len(slp_bad):
        f = int(slp_bad[0])
        print(f'        首根不一致 #{f} ({py_idx[f]})  '
              f'Python={py_slp[f]:.8f}  Rust={rs_slp[f]:.8f}')
        pair = ~nan_py & ~nan_rs
        if pair.any():
            print(f'        两侧均有值处最大价差 = {slp_diff[pair].max():.6e}')

    # ---- 第 3 层: 权益曲线 ----
    diff = py_eq - rs_eq
    absdiff = np.abs(diff)
    bad = np.where(absdiff > tol)[0]
    print(f'  [3/3] 权益曲线    最大偏差 {absdiff.max():.3e}   '
          f'超容差({tol:g}) bar = {len(bad)}/{n}')

    if len(bad) == 0 and len(sig_bad) == 0 and len(slp_bad) == 0:
        print('\n  ✅ 三序列 (信号 / 止损价 / 权益曲线) 逐 bar 完全一致')
        return True

    if len(bad):
        first = int(bad[0])
        print(f'\n  ❗ 第一根权益对不齐的 bar: #{first}  ({py_idx[first]})')
        print(f'     Python eq = {py_eq[first]:.10f}')
        print(f'     Rust   eq = {rs_eq[first]:.10f}')
        print(f'     diff      = {diff[first]:+.3e}')
        lo = max(0, first - context)
        hi = min(n, first + context + 1)
        print(f'\n     上下文 (bar #{lo}~#{hi - 1}):')
        print(f'     {"bar":>6} {"时间":>21} {"信号P/R":>9} {"slP":>12} {"slR":>12} '
              f'{"eqP":>14} {"eqR":>14} {"diff":>10}')
        for i in range(lo, hi):
            mark = ' ←' if i == first else ''
            print(f'     {i:>6} {str(py_idx[i])[:19]:>21} '
                  f'{f"{py_sig[i]}/{rs_sig[i]}":>9} '
                  f'{py_slp[i]:>12.5f} {rs_slp[i]:>12.5f} '
                  f'{py_eq[i]:>14.8f} {rs_eq[i]:>14.8f} {diff[i]:>+10.2e}{mark}')
    return False


def main():
    ap = argparse.ArgumentParser(description='逐 bar 权益曲线对账 (T-65)')
    ap.add_argument('--symbol', default=None, help='单个标的')
    ap.add_argument('--symbols', default=None, help='逗号分隔的多个标的')
    ap.add_argument('--db', default=_DEFAULT_DB, help='K 线库 (默认 alpha_os.db)')
    ap.add_argument('--context', type=int, default=2, help='首根偏差的上下文行数')
    ap.add_argument('--tol', type=float, default=1e-9, help='权益偏差容差')
    args = ap.parse_args()

    if args.symbols:
        syms = [s.strip() for s in args.symbols.split(',') if s.strip()]
    elif args.symbol:
        syms = [args.symbol.strip()]
    else:
        syms = ['SAMSUNG', 'KORU', 'ORCL', 'LITE', 'DRAM']

    if not os.path.exists(_RUST_BIN):
        print(f'❌ Rust CLI 不存在: {_RUST_BIN} (先 cargo build --release)')
        sys.exit(1)

    print(f'K 线库: {args.db}')
    print(f'标的:   {", ".join(syms)}')
    if not os.path.exists(args.db):
        print(f'❌ K 线库不存在: {args.db} (拒绝静默建空库, 请显式传 --db)')
        sys.exit(1)
    print('正在导出 Rust 权益曲线 ...')
    rust_curves = run_rust_curves(syms, args.db)

    conn = sqlite3.connect(args.db)
    ok_all = True
    skipped = 0
    try:
        for sym in syms:
            r = compare_one(sym, conn, rust_curves, args.context, args.tol)
            if r is None:
                skipped += 1
            elif not r:
                ok_all = False
    finally:
        conn.close()

    print('\n' + '=' * 92)
    if not ok_all:
        print('  ❌ 存在逐 bar 偏差 (详见上方首根偏差定位)')
        sys.exit(1)
    if skipped == len(syms):
        print('  ⚠ 全部标的无可比对数据 (库/标的缺失或信号为空) — 未构成对账结论')
        sys.exit(2)
    print('  ✅ 全部标的逐 bar 权益曲线一致'
          + (f' ({skipped} 个标的因数据不足跳过)' if skipped else ''))
    print('=' * 92)
    sys.exit(0)


if __name__ == '__main__':
    main()
