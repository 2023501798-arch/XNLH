"""hold_sweep_study.py — 持仓时长双旋钮扫描 (引擎 max_hold / 信号 hold_hours)

背景 (2026-09-21 用户问"开出仓后到底能持多长")
------------------------------------------------
持仓时长由**两个旋钮**共同约束, 机制:
  · 信号侧 `hold_hours` (BREAKOUT_V20_SIGNAL): 建仓信号在 idx..idx+hold_hours-1 连续
    多根 bar 上逐 bar 写 sig≠0 (quant/trading/signal_builder.py:192-197), 且被
    `hour < EOD_HOUR` (韩<6 / 美<20) 与同日约束**截断** → 引擎在信号归零后出场 (signal_exit)。
  · 引擎侧 `max_hold` (BREAKOUT_V20): 超时强平保险丝 —— 仅当其它出场均未触发时,
    `bars_held >= max_hold` 才兜底 (backtest/engine.py:320)。
实测结论: max_hold ≥ 信号窗时它是**死旋钮** (timeout=0, 3/4/6/9 逐位同);
真实持仓 ≈ min(hold_hours, 到收盘剩余) bars。

用法
----
    python quant/research/lindongbao/hold_sweep_study.py                # 双扫描, 门禁开/关
    python quant/research/lindongbao/hold_sweep_study.py --mode signal
"""
import argparse
import os
import sqlite3
import sys
import time
from collections import Counter

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT = os.path.dirname(os.path.dirname(_HERE))
_ROOT = os.path.dirname(_QUANT)
for _p in (_QUANT, _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from quant.backtest import presets                                        # noqa: E402
from quant.universe.rolling_backtest import run_rolling_backtest          # noqa: E402
from quant.config.paths import get_db_path                                # noqa: E402
from quant.trading.signal_builder import classify_session                 # noqa: E402

COMMON = dict(pool_size=5, forward_days=14, initial_capital=500.0,
              selection_mode='v2', verbose=False)

REPORT_PATH = os.path.join(_HERE, 'HOLD_SWEEP_STUDY_20260921.md')

# 引擎保险丝在"信号扫描"模式下松开到 9 (对 hold_hours<=8 非约束)
ENGINE_CAP_FREE = 9


def collect(res):
    """逐笔汇总: 出场构成 / 持仓 bar 直方图 / 收盘越界统计"""
    mix = Counter()
    bars_hist = Counter()
    bars = []
    spill = 0
    spill_syms = Counter()
    samples = []
    for p in res.get('periods', []):
        for r in p.get('results', []):
            for t in (r.get('trades') or []):
                mix[str(t.get('exit_type'))] += 1
                bh = int(t.get('bars_held', 0) or 0)
                bars.append(bh)
                bars_hist[bh] += 1
                sym = r.get('symbol', '?')
                if len(samples) < 8:
                    samples.append((sym, str(t.get('entry_time', ''))[:16],
                                    str(t.get('exit_time', ''))[:16], bh,
                                    str(t.get('exit_type'))))
                # 收盘越界: 出场时刻严格越过本市场收盘 (韩 06:00 / 美 20:00) 或跨日
                try:
                    et = t.get('exit_time'); en = t.get('entry_time')
                    if et and en:
                        import pandas as pd
                        e = pd.Timestamp(et); s = pd.Timestamp(en)
                        end = 6 if classify_session(sym) == 'KR' else 20
                        if e.hour > end or e.date() != s.date():
                            spill += 1
                            spill_syms[sym] += 1
                except Exception:
                    pass
    return dict(mix=mix, bars_hist=bars_hist, bars=bars,
                avg_hold=(sum(bars) / len(bars)) if bars else 0.0,
                max_hold_bars=max(bars) if bars else 0,
                spill=spill, spill_syms=spill_syms, samples=samples)


def run_engine(hold, gate):
    """引擎 max_hold 扫描 (信号 hold_hours 保持 3)"""
    presets.BREAKOUT_V20['max_hold'] = hold
    presets.BREAKOUT_V20_SIGNAL['hold_hours'] = 3
    t0 = time.time()
    res = run_rolling_backtest(breadth_gate=gate, **COMMON)
    dt = time.time() - t0
    tag = f"engine max_hold={hold}"
    if res is None:
        print(f"[sweep] {tag} gate={'ON' if gate else 'OFF'} -> None ({dt:.0f}s)", flush=True)
        return None
    c = collect(res)
    row = dict(mode='engine', knob=hold, gate=gate, secs=dt,
               ret=res['total_ret_pct'], mdd=res['mdd_pct'], sharpe=res['sharpe'],
               calmar=res['calmar'], trades=res['total_trades'],
               npos=res['n_positive_periods'], nneg=res['n_negative_periods'],
               worstw=res['worst_week_pct'], equity=res['final_equity'], **c)
    hist = ', '.join(f"{k}bar:{v}" for k, v in sorted(c['bars_hist'].items()))
    print(f"[sweep] {tag} gate={'ON' if gate else 'OFF'} ({dt:.0f}s): "
          f"ret {row['ret']:+.2f}% | mdd {row['mdd']:.2f}% | trades {row['trades']} | "
          f"avgHold {c['avg_hold']:.2f} maxHold {c['max_hold_bars']} | hist [{hist}] | "
          f"越过收盘 {c['spill']}", flush=True)
    return row


def run_signal(hold_hours, gate):
    """信号 hold_hours 扫描 (引擎保险丝松开 = 非约束)"""
    presets.BREAKOUT_V20['max_hold'] = ENGINE_CAP_FREE
    presets.BREAKOUT_V20_SIGNAL['hold_hours'] = hold_hours
    t0 = time.time()
    res = run_rolling_backtest(breadth_gate=gate, **COMMON)
    dt = time.time() - t0
    tag = f"signal hold_hours={hold_hours}"
    if res is None:
        print(f"[sweep] {tag} gate={'ON' if gate else 'OFF'} -> None ({dt:.0f}s)", flush=True)
        return None
    c = collect(res)
    row = dict(mode='signal', knob=hold_hours, gate=gate, secs=dt,
               ret=res['total_ret_pct'], mdd=res['mdd_pct'], sharpe=res['sharpe'],
               calmar=res['calmar'], trades=res['total_trades'],
               npos=res['n_positive_periods'], nneg=res['n_negative_periods'],
               worstw=res['worst_week_pct'], equity=res['final_equity'], **c)
    hist = ', '.join(f"{k}bar:{v}" for k, v in sorted(c['bars_hist'].items()))
    print(f"[sweep] {tag} gate={'ON' if gate else 'OFF'} ({dt:.0f}s): "
          f"ret {row['ret']:+.2f}% | mdd {row['mdd']:.2f}% | trades {row['trades']} | "
          f"avgHold {c['avg_hold']:.2f} maxHold {c['max_hold_bars']} | hist [{hist}] | "
          f"越过收盘 {c['spill']} {dict(c['spill_syms'])}", flush=True)
    return row


def fmt_engine(rows, gate_on):
    sel = [r for r in rows if r['gate'] == gate_on]
    if not sel:
        return []
    out = ["| max_hold | 总收益 | MDD | 夏普 | 交易 | 平均持仓(bar) | 最大持仓(bar) | 出场构成 |",
           "|---|---:|---:|---:|---:|---:|---:|---|"]
    for r in sel:
        mix = ', '.join(f"{k} {v}" for k, v in r['mix'].most_common(4))
        out.append(f"| {r['knob']} | {r['ret']:+.2f}% | {r['mdd']:.2f}% | {r['sharpe']:.2f} | "
                   f"{r['trades']} | {r['avg_hold']:.2f} | {r['max_hold_bars']} | {mix} |")
    return out


def fmt_signal(rows, gate_on):
    sel = [r for r in rows if r['gate'] == gate_on]
    if not sel:
        return []
    out = ["| hold_hours | 总收益 | MDD | 夏普 | 交易 | 平均持仓(bar) | 最大持仓(bar) | 越过收盘笔数 | 出场构成 |",
           "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for r in sel:
        mix = ', '.join(f"{k} {v}" for k, v in r['mix'].most_common(4))
        out.append(f"| {r['knob']} | {r['ret']:+.2f}% | {r['mdd']:.2f}% | {r['sharpe']:.2f} | "
                   f"{r['trades']} | {r['avg_hold']:.2f} | {r['max_hold_bars']} | {r['spill']} | {mix} |")
    return out


def fmt_samples(rows, gate_on):
    sel = {r['knob']: r for r in rows if r['gate'] == gate_on and r['mode'] == 'signal'}
    if 3 not in sel or 6 not in sel:
        return []
    a, b = sel[3]['samples'], sel[6]['samples']
    out = ["| # | H=3 持仓(bar) | H=3 出场类型 | H=6 持仓(bar) | H=6 出场类型 | 标的/入场 |",
           "|---|---:|---|---:|---|---|"]
    for i in range(min(len(a), len(b), 8)):
        sa, sb = a[i], b[i]
        out.append(f"| {i+1} | {sa[3]} | {sa[4]} | {sb[3]} | {sb[4]} | {sa[0]} {sa[1]} |")
    return out


def data_asof():
    try:
        db = get_db_path('alpha_os.db')
        mx = sqlite3.connect(db).execute('SELECT MAX(ts) FROM ohlcv_1h').fetchone()[0]
        return f"{db} | 最新 bar ts={mx}"
    except Exception as e:  # noqa: BLE001 - 报告用
        return f"<读取失败: {e}>"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', default='both', choices=['engine', 'signal', 'both'])
    ap.add_argument('--engine-holds', default='2,3,4,6,9')
    ap.add_argument('--signal-holds', default='3,4,6,8')
    ap.add_argument('--gates', default='on,off')
    args = ap.parse_args()
    e_holds = [int(x) for x in args.engine_holds.split(',') if x.strip()]
    s_holds = [int(x) for x in args.signal_holds.split(',') if x.strip()]
    gates = [g.strip() == 'on' for g in args.gates.split(',') if g.strip()]

    asof = data_asof()
    print("=" * 100)
    print("  hold_sweep_study — 持仓时长双旋钮扫描 (生产口径滚动回测)")
    print(f"  口径: pool=5 / 14D / v2 三层 / 纯 Mode B / HL 费率 / 初始 $500")
    print(f"  数据: {asof}")
    print("=" * 100, flush=True)

    engine_rows, signal_rows = [], []
    if args.mode in ('engine', 'both'):
        for gate in gates:
            for h in e_holds:
                r = run_engine(h, gate)
                if r:
                    engine_rows.append(r)
    if args.mode in ('signal', 'both'):
        for gate in gates:
            for h in s_holds:
                r = run_signal(h, gate)
                if r:
                    signal_rows.append(r)

    md = ["# HOLD_SWEEP_STUDY — 持仓时长双旋钮扫描 (2026-09-21)", ""]
    md.append("- **脚本**: `quant/research/lindongbao/hold_sweep_study.py`")
    md.append("- **口径**: 生产同源滚动回测 (v2 三层 / 14D / Top5 / 纯 Mode B / HL 费率)")
    md.append(f"- **数据**: {asof}")
    md.append("")
    md.append("## 机制 (先读这个)")
    md.append("")
    md.append("持仓时长由两个旋钮共同约束:")
    md.append("1. **信号侧 `hold_hours`** —— `signal_builder.py:192-197` 在建仓 bar 起**连续 N 根 bar**")
    md.append("   上逐 bar 写 `sig≠0`, 且被 `hour < EOD_HOUR` (韩<6 / 美<20) 与同日约束**截断**;")
    md.append("   引擎在信号归零后出场 (signal_exit) → **这才是决定持仓时长的旋钮**。")
    md.append("2. **引擎侧 `max_hold`** —— 超时强平**保险丝** (`engine.py:320`, 仅当其它出场均未触发");
    md.append("   时兜底)。max_hold ≥ 信号窗时永不触发 → 死旋钮。")
    md.append("")
    if engine_rows:
        md.append("## 扫描一: 引擎 max_hold (信号 hold_hours 固定 = 3)")
        md.append("")
        md += fmt_engine(engine_rows, True)
        md.append("")
        md.append("> 门禁 OFF 对照: " + "; ".join(
            f"{r['knob']}→{r['ret']:+.2f}%" for r in engine_rows if not r['gate']))
        md.append("")
    if signal_rows:
        md.append("## 扫描二: 信号 hold_hours (引擎保险丝松开到 9 = 非约束)")
        md.append("")
        md += fmt_signal(signal_rows, True)
        md.append("")
        md.append("> 门禁 OFF 对照: " + "; ".join(
            f"{r['knob']}→{r['ret']:+.2f}%/-{abs(r['mdd']):.2f}%" for r in signal_rows if not r['gate']))
        md.append("")
        samples = fmt_samples(signal_rows, True)
        if samples:
            md.append("### 样例对照 (门禁 ON, 前 8 笔)")
            md.append("")
            md += samples
            md.append("")
    md.append("## 边界与注意")
    md.append("")
    md.append("- 回测引擎**无 EOD 强平逻辑**; 信号层的 EOD 截断 (`hour < EOD_HOUR`) 已内嵌在信号窗里。")
    md.append("  因此'越过收盘'的持仓在回测里允许存在 (薄盘段滑点假设偏乐观), 实盘会被 EOD 先平。")
    md.append("- 样本仅 7 个周期 (≈3.5 个月); 档间差异以方向性为度, 不构成统计显著结论。")
    md.append("- 本报告为研究证据, 不构成实盘参数修改建议; 变更 = 单独发布 + C-09 哈希同步 + 观察期冻结解除。")
    with open(REPORT_PATH, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(md) + '\n')

    print()
    print("=" * 100)
    print("  汇总 (门禁 ON)")
    print("=" * 100)
    for line in fmt_engine(engine_rows, True):
        print("  " + line)
    print()
    for line in fmt_signal(signal_rows, True):
        print("  " + line)
    print(f"\n  报告已写入: {REPORT_PATH}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
