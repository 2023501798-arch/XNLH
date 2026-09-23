"""ema9_exit_study.py — "跌破 EMA9 出场 + 无 EOD 截断" 变体实验 (2026-09-21)

用户命题
--------
"没有 EOD 截断, 能不能用跌破 MA9 (EMA9) 判断 [出场]?"

设计 (同入场, 只换持有/出场规则)
--------------------------------
入场检测与生产**逐位相同** (同一 breakout 判定/入场窗/日桶去重), 仅替换信号持有窗:
  · A 基线   : 生产原样 (持有 hold_hours=3 根 bar, EOD (韩<6/美<20) 截断内嵌)
  · C ema9+EOD: 持有至 close 跌破 EMA9 (多头; 空头镜像), **保留** EOD/同日截断 → "持到收盘"
  · D ema9 无EOD: 持有至 close 跌破 EMA9, **无任何截断** → 可跨夜/周末 (用户要的世界)
出场执行: 引擎在信号归零后 signal_exit; 结构性止损/保本/移动止损照常工作。
C/D 的引擎保险丝 max_hold=0 (不限), A 保持生产 3。

注入方式: 换装 factors/breakout.py 里对 build_breakout_opening_signal 的模块级引用,
其余(选股/门禁/费率/引擎)与生产滚动回测完全一致; 带 **补丁生效自检** (_PATCH_CALLS)。

注意: 回测数据源为 HL 逐时 bar (含非交易时段薄盘); D 的跨夜读数把薄盘滑点按正常费率近似,
实盘若采用需另行设计跨夜/滑点政策 —— 本报告只回答"方向"。
"""
import argparse
import importlib
import os
import sqlite3
import sys
import time
from collections import Counter

import numpy as np
import pandas as pd

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT = os.path.dirname(os.path.dirname(_HERE))
_ROOT = os.path.dirname(_QUANT)
for _p in (_QUANT, _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from quant.backtest import presets                                        # noqa: E402
from quant.config.paths import get_db_path                                # noqa: E402

REPORT_PATH = os.path.join(_HERE, 'EMA9_EXIT_STUDY_20260921.md')

COMMON = dict(pool_size=5, forward_days=14, initial_capital=500.0,
              selection_mode='v2', verbose=False)

_PATCH_CALLS = [0]
VARIANT_CFG = {'exit_rule': 'window', 'use_eod_clamp': True}


def _classify(sym):
    try:
        from quant.trading.signal_builder import classify_session
        return classify_session(sym)
    except Exception:
        return 'US'


def build_variant_signal(sym, ohlcv_raw, hold_hours=3, wick_threshold=0.38,
                         body_threshold=0.55, enable_sweep=False):
    """入场与生产逐位同源 (复制 signal_builder 逻辑); 持有窗按 VARIANT_CFG 替换。"""
    _PATCH_CALLS[0] += 1
    exit_rule = VARIANT_CFG['exit_rule']
    use_clamp = VARIANT_CFG['use_eod_clamp']

    is_kr = _classify(sym) == 'KR'
    if is_kr:
        SESSION_HOURS = set(range(0, 7)); ENTRY_HOURS = [1, 2, 3]; EOD_HOUR = 6
    else:
        SESSION_HOURS = set(range(13, 21)); ENTRY_HOURS = [14, 15, 16]; EOD_HOUR = 20

    df = ohlcv_raw[ohlcv_raw['symbol'] == sym].copy()
    if df.empty:
        return None
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    df = df.sort_values('ts').reset_index(drop=True)
    if df['ts'].duplicated().any():
        df = df[~df['ts'].duplicated(keep='last')].reset_index(drop=True)

    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date
    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    df['range_len'] = df['high'] - df['low'] + 1e-6
    df['body_len'] = abs(df['close'] - df['open'])
    df['body_ratio'] = df['body_len'] / df['range_len']

    sig = pd.Series(0, index=df.index)
    sl_prices = pd.Series(np.nan, index=df.index)

    unique_dates = sorted(df['date_utc'].unique())
    flat_from = 0  # ema9 模式: 持仓期间禁止新开 (防重写 sl_val)

    for cur_date in unique_dates:
        if cur_date.weekday() >= 5:
            continue
        day_indices = df[df['date_utc'] == cur_date].index
        session_indices = [i for i in day_indices if df.loc[i, 'hour_utc'] in SESSION_HOURS]
        if len(session_indices) < 2:
            continue

        open_idx = session_indices[0]
        range_high = df.loc[open_idx, 'high']
        range_low = df.loc[open_idx, 'low']
        has_entered_today = False

        for idx in session_indices[1:]:
            hr = df.loc[idx, 'hour_utc']
            if hr >= EOD_HOUR:
                continue
            if has_entered_today or idx < flat_from:
                continue
            if hr not in ENTRY_HOURS:
                continue

            cur_bar = df.loc[idx]
            is_bull_break = ((cur_bar['close'] > range_high) and (cur_bar['body_ratio'] > body_threshold)
                             and (cur_bar['close'] > cur_bar['ema_9']) and (cur_bar['close'] > cur_bar['open']))
            is_bear_break = ((cur_bar['close'] < range_low) and (cur_bar['body_ratio'] > body_threshold)
                             and (cur_bar['close'] < cur_bar['ema_9']) and (cur_bar['close'] < cur_bar['open']))
            if is_bull_break:
                dir_val = 1; sl_val = cur_bar['open'] * 0.997
            elif is_bear_break:
                dir_val = -1; sl_val = cur_bar['open'] * 1.003
            else:
                continue
            has_entered_today = True

            if exit_rule == 'window':
                # 生产行为 (hold_hours 根) — 用于对照, use_clamp=False 时松开 EOD/同日截断
                for h in range(hold_hours):
                    t = idx + h
                    if t >= len(df):
                        break
                    if use_clamp and (df.loc[t, 'date_utc'] != cur_date or df.loc[t, 'hour_utc'] >= EOD_HOUR):
                        break
                    sig.loc[t] = dir_val
                    sl_prices.loc[t] = sl_val
            else:  # ema9: 持有至 close 穿越 EMA9
                t = idx
                while t < len(df):
                    if use_clamp and (df.loc[t, 'date_utc'] != cur_date or df.loc[t, 'hour_utc'] >= EOD_HOUR):
                        break
                    if t > idx:
                        c = df.loc[t, 'close']; e9 = df.loc[t, 'ema_9']
                        if (dir_val == 1 and c < e9) or (dir_val == -1 and c > e9):
                            break
                    sig.loc[t] = dir_val
                    sl_prices.loc[t] = sl_val
                    t += 1
                flat_from = t

    df['signal'] = sig
    df['sl_price'] = sl_prices
    return df


def patch_builder():
    """把生产模块级引用换成变体实现 (运行时验证 _PATCH_CALLS)。"""
    patched = []
    for modname in ('quant.trading.signal_builder', 'trading.signal_builder'):
        try:
            m = importlib.import_module(modname)
            m.build_breakout_opening_signal = build_variant_signal
            patched.append(modname)
        except Exception:
            pass
    for modname in ('quant.trading.factors.breakout', 'trading.factors.breakout'):
        try:
            m = importlib.import_module(modname)
            m.build_breakout_opening_signal = build_variant_signal
            patched.append(modname)
        except Exception:
            pass
    import quant.universe.rolling_backtest as rb
    if hasattr(rb, 'build_breakout_opening_signal'):
        rb.build_breakout_opening_signal = build_variant_signal
        patched.append('quant.universe.rolling_backtest')
    return patched


def collect(res):
    mix = Counter(); bars_hist = Counter(); bars = []
    spill = 0; spill_syms = Counter(); samples = []
    for p in res.get('periods', []):
        for r in p.get('results', []):
            for t in (r.get('trades') or []):
                mix[str(t.get('exit_type'))] += 1
                bh = int(t.get('bars_held', 0) or 0)
                bars.append(bh); bars_hist[bh] += 1
                sym = r.get('symbol', '?')
                if len(samples) < 8:
                    samples.append((sym, str(t.get('entry_time', ''))[:16],
                                    str(t.get('exit_time', ''))[:16], bh, str(t.get('exit_type'))))
                try:
                    et = t.get('exit_time'); en = t.get('entry_time')
                    if et and en:
                        e = pd.Timestamp(et); s = pd.Timestamp(en)
                        end = 6 if _classify(sym) == 'KR' else 20
                        if e.hour > end or e.date() != s.date():
                            spill += 1; spill_syms[sym] += 1
                except Exception:
                    pass
    return dict(mix=mix, bars_hist=bars_hist,
                avg_hold=(sum(bars) / len(bars)) if bars else 0.0,
                max_hold_bars=max(bars) if bars else 0,
                spill=spill, spill_syms=spill_syms, samples=samples)


def run_arm(name, exit_rule, use_clamp, engine_max_hold, gate):
    VARIANT_CFG['exit_rule'] = exit_rule
    VARIANT_CFG['use_eod_clamp'] = use_clamp
    presets.BREAKOUT_V20['max_hold'] = engine_max_hold
    presets.BREAKOUT_V20_SIGNAL['hold_hours'] = 3
    from quant.universe.rolling_backtest import run_rolling_backtest
    t0 = time.time()
    res = run_rolling_backtest(breadth_gate=gate, **COMMON)
    dt = time.time() - t0
    if res is None:
        print(f"[ema9] {name} gate={'ON' if gate else 'OFF'} -> None ({dt:.0f}s)", flush=True)
        return None
    c = collect(res)
    hist = ', '.join(f"{k}bar:{v}" for k, v in sorted(c['bars_hist'].items()))
    row = dict(arm=name, exit_rule=exit_rule, clamp=use_clamp, cap=engine_max_hold,
               gate=gate, secs=dt, ret=res['total_ret_pct'], mdd=res['mdd_pct'],
               sharpe=res['sharpe'], calmar=res['calmar'], trades=res['total_trades'],
               npos=res['n_positive_periods'], nneg=res['n_negative_periods'],
               worstw=res['worst_week_pct'], **c)
    print(f"[ema9] {name} gate={'ON' if gate else 'OFF'} ({dt:.0f}s): "
          f"ret {row['ret']:+.2f}% | mdd {row['mdd']:.2f}% | sharpe {row['sharpe']:.2f} | "
          f"trades {row['trades']} | avgHold {c['avg_hold']:.2f} maxHold {c['max_hold_bars']} | "
          f"越过收盘 {c['spill']} {dict(c['spill_syms'])} | hist [{hist}]", flush=True)
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--gates', default='on,off')
    args = ap.parse_args()
    gates = [g.strip() == 'on' for g in args.gates.split(',') if g.strip()]

    asof = ''
    try:
        db = get_db_path('alpha_os.db')
        mx = sqlite3.connect(db).execute('SELECT MAX(ts) FROM ohlcv_1h').fetchone()[0]
        asof = f"{db} | 最新 bar ts={mx}"
    except Exception as e:  # noqa: BLE001
        asof = f"<读取失败: {e}>"

    patched = patch_builder()
    print("=" * 100)
    print("  ema9_exit_study — 跌破 EMA9 出场 + 无 EOD 截断 变体实验")
    print(f"  注入: {patched}")
    print(f"  数据: {asof}")
    print("=" * 100, flush=True)

    # 臂定义: A 基线 / C ema9+EOD / D ema9 无EOD
    ARMS = [
        ('A 基线(窗口3+EOD)', 'window', True, 3),
        ('C ema9+EOD截断', 'ema9', True, 0),
        ('D ema9 无EOD', 'ema9', False, 0),
    ]
    rows = []
    for gate in gates:
        for name, rule, clamp, cap in ARMS:
            r = run_arm(name, rule, clamp, cap, gate)
            if r:
                rows.append(r)

    print(f"\n[patch] 变体 builder 实际被调用 {_PATCH_CALLS[0]} 次 "
          f"({'✅ 生效' if _PATCH_CALLS[0] > 0 else '❌ 未生效!'})", flush=True)

    md = ["# EMA9_EXIT_STUDY — '跌破 EMA9 出场 + 无 EOD 截断' 变体实验 (2026-09-21)", ""]
    md.append("- **脚本**: `quant/research/lindongbao/ema9_exit_study.py`")
    md.append("- **命题**: 没有 EOD 截断, 用 close 跌破 EMA9 作为出场判定 (多头; 空头镜像)")
    md.append("- **设计**: 入场检测与生产逐位同源; 仅替换持有/出场规则。C/D 引擎保险丝 max_hold=0。")
    md.append(f"- **数据**: {asof}")
    md.append(f"- **补丁自检**: 变体 builder 调用 {_PATCH_CALLS[0]} 次")
    md.append("")
    md.append("| 臂 | 总收益 | MDD | 夏普 | 卡玛 | 交易 | 平均持仓(bar) | 最大持仓(bar) | 越过收盘笔数 | 出场构成 |")
    md.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    for r in rows:
        if not r['gate']:
            continue
        mix = ', '.join(f"{k} {v}" for k, v in r['mix'].most_common(4))
        md.append(f"| {r['arm']} | {r['ret']:+.2f}% | {r['mdd']:.2f}% | {r['sharpe']:.2f} | "
                  f"{r['calmar']:.2f} | {r['trades']} | {r['avg_hold']:.2f} | {r['max_hold_bars']} | "
                  f"{r['spill']} | {mix} |")
    md.append("")
    offs = [r for r in rows if not r['gate']]
    if offs:
        md.append("> 门禁 OFF 对照: " + "; ".join(
            f"{r['arm']} → {r['ret']:+.2f}% / MDD {r['mdd']:.2f}% / 持仓 {r['avg_hold']:.2f}–{r['max_hold_bars']} bar"
            for r in offs))
    md.append("")
    md.append("### 样例对照 (门禁 ON)")
    md.append("")
    by_arm = {r['arm']: r for r in rows if r['gate']}
    for nm, r in by_arm.items():
        md.append(f"**{nm}** 前 8 笔:")
        md.append("")
        for s in r['samples']:
            md.append(f"- {s[0]} 进 {s[1]} → 出 {s[2]} · {s[3]}bar · {s[4]}")
        md.append("")
    md.append("## 边界与注意")
    md.append("")
    md.append("- 入场完全同源; 差异只在持有/出场。C/D 的'跌破 EMA9'在**bar 收盘**判定 (无前视)。")
    md.append("- D 无任何截断 → 持仓可跨夜/周末; 回测对非交易时段(薄盘)按常规费率滑点近似, 实盘实价会差。")
    md.append("- 样本 7 周期 (≈3.5 个月); 方向性证据, 非统计显著。变更实盘 = 单独发布 + C-09 哈希同步。")
    with open(REPORT_PATH, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(md) + '\n')

    print()
    print("=" * 100)
    for r in rows:
        if r['gate']:
            print(f"  {r['arm']:22s} ret {r['ret']:+.2f}% | mdd {r['mdd']:.2f}% | "
                  f"hold {r['avg_hold']:.2f}–{r['max_hold_bars']} bar | 越收盘 {r['spill']}")
    print(f"\n  报告已写入: {REPORT_PATH}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
