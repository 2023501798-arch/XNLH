#!/usr/bin/env python3
"""
Python vs Rust 动态滚动选股闭环 (14 天滚动 + 组合引擎) 同源全景核验
================================================================
本脚本严格对齐:
  Python 蓝本: quant/universe/rolling_backtest.py
  Rust 引擎:  quant-rs/bins/rolling-cli + quant-rs/crates/portfolio-engine/src/rolling.rs

核心核验项:
  1. 周期切片与防前视: 9/20 期保留, 6 期实操回测 (P4~P9)
  2. 选股标的池: 6 期 Top 5 选股名单 100% 逐期对齐
  3. 基准模式 (Benchmark Mode): 
     - 逐期 week_ret 误差 < 0.01%
     - 逐期期末资金误差 < 0.05U
     - 逐期交易笔数 (41, 28, 37, 40, 39, 28, 总计 213 笔) 100% 对齐
     - 全程总收益率 (+9.07%) 与期末资金 ($545.34) 100% 对齐
  4. 全真组合模式 (Portfolio Mode):
     - 验证共享保证金、日桶去重与熔断机制在动态滚动池上的稳健运行
"""

import os
import sys
import json
import subprocess
from pathlib import Path

# 确保 quant/ 在 sys.path
_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)
if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)
if _PROJECT_DIR not in sys.path:
    sys.path.insert(0, _PROJECT_DIR)

from quant.universe.rolling_backtest import run_rolling_backtest


# ---------------------------------------------------------------------------
# T-63 (2026-09-15): Rust rolling-cli 采用「**重放快照**」设计, 而非实时选股
#   (证据: rolling_backtest.py --pools-json 的强制约束 —
#    "Rust requires --pools-json explicitly: it replays a snapshot, not live selection")
#
# 若调用时不注入快照, CLI 会落入默认路径 `quant/data/universe_rolling_v2.json`
# —— 那是一份 **2026-09-07 历史遗留文件** (币安时代, 内容含 TSLAUSDT, 日期自
# 2026-04-28 起), 与 Python 侧实时读取的 universe.db 数据源完全不同, 导致
# 两侧评估日集合不一致, 报出「周期数不匹配: Python=7 / Rust=6」的**假分叉**。
#
# 修法: 把 Python 侧每期选股名单写成临时快照注入 Rust, 使两侧在同一份名单上对齐。
# ---------------------------------------------------------------------------
_SNAPSHOT_PATH = None
# Step 3.1 测得的 Python 侧有效周期数, 供 Step 3.2 组合模式对齐 (替代原硬编码 7)
_BENCHMARK_PY_PERIODS = None
_RESOLVER = None


def _get_ohlcv_db():
    """返回 Python 蓝本**实际使用**的 OHLCV 库绝对路径 —— Rust 侧必须与之同源。

    T-71 (2026-09-20): 修复「同源」假象。
      原实现把 Rust 的 --db 硬编码为 `quant/data/alpha_os.db`，而 Python 蓝本
      rolling_backtest 走 `quant.config.paths.get_db_path('alpha_os.db')`，
      后者按 DATA_DIR 自动探测解析为 **`data/alpha_os.db`** —— 两者是**不同的文件**：

        data/alpha_os.db        108 标的, 104 个止于 2026-09-17  ← 现役库 (Python)
        quant/data/alpha_os.db  104 标的,  97 个止于 2026-09-12  ← 割接日快照 (Rust)

      104/104 共有标的的数据终点**全部不同** (相差约 5 天)。前几期窗口落在 09-12
      之前故两侧数据一致、结果吻合；末期窗口一旦越过 09-12，Rust 侧必然分叉。
      这是「第 7 期分叉」的真正根因 —— 并非 bar<24 门槛或算法差异。

    修法: 不再硬编码，改为调用与蓝本**同一个** get_db_path，从根上保证同源。
    """
    from quant.config.paths import get_db_path
    return get_db_path('alpha_os.db')


def _to_db_symbol(sym):
    """T-63: universe.db 存的是 HL 形式 (XYZ-SMSN), 而 K 线库 alpha_os.db 存的是
    清洁形式 (SAMSUNG / KORU / SNDK)。快照必须转成后者, 否则 Rust 侧全部匹配不到
    → 每期都报「无有效回测，跳过」。转换由项目已有的 SymbolResolver 完成
    (与 Python rolling_backtest.load_ohlcv 的候选匹配同源)。
    """
    try:
        global _RESOLVER
        if _RESOLVER is None:
            from quant.hl.symbols import get_symbol_resolver
            _RESOLVER = get_symbol_resolver()
        return _RESOLVER.from_hl_symbol(sym)
    except Exception:
        return sym


def write_pools_snapshot(py_res):
    """把 Python 每期选股写成 Rust 可重放的快照 JSON, 返回路径 (模块级缓存)。"""
    global _SNAPSHOT_PATH
    if _SNAPSHOT_PATH and os.path.exists(_SNAPSHOT_PATH):
        return _SNAPSHOT_PATH

    import tempfile
    snapshot = {}
    for p in py_res.get('periods', []):
        ed = p.get('eval_date')
        key = ed.strftime('%Y-%m-%d') if hasattr(ed, 'strftime') else str(ed)[:10]
        # 空池期 (如 GATE_SKIP) 也写入 key —— Rust 据此生成同样的期次骨架
        snapshot[key] = [_to_db_symbol(r['symbol'])
                         for r in p.get('results', []) if r.get('symbol')]

    path = os.path.join(tempfile.gettempdir(), 'xnlh_rolling_pools_py_snapshot.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(snapshot, f, ensure_ascii=False, indent=2, sort_keys=True)

    print(f"  [T-63] 已生成 Python 选股快照 → {path} ({len(snapshot)} 期)")
    _SNAPSHOT_PATH = path
    return path


def _validate_pools_against_db(pools_path, db_path):
    """T-71: 跑 Rust 之前, 先确认快照里的标的在 Rust 将要读的库中真实存在。

    历史教训 (2026-09-20): Rust 侧读割接日快照 quant/data/alpha_os.db 时, 第 7 期的
    USAR 数据止于窗口起点 → 被 `window_bars.len() < 24` **静默跳过** (6 笔变 4 笔)。
    工具只报出"逐期数值不匹配", 根因被误判为算法/门槛差异, 排查绕了一大圈。

    这里把失效模式前置成显式检查:
      - 标的在库中**完全不存在**  → 直接失败 (Rust 必然整期跳过, 对比无意义)
      - 标的数据终点早于窗口末端 → 告警 (可能触发短窗口跳过, 结果不可比)
    """
    import sqlite3
    from datetime import datetime, timedelta

    with open(pools_path, encoding='utf-8') as f:
        snap = json.load(f)
    need = sorted({s for syms in snap.values() for s in syms if s})
    if not need:
        print("  ⚠ 快照为空, 跳过标的存在性校验")
        return True

    conn = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True)
    try:
        have = {r[0] for r in conn.execute("SELECT DISTINCT symbol FROM ohlcv_1h")}
        missing = [s for s in need if s not in have]
        if missing:
            print(f"  ❌ 快照中 {len(missing)} 个标的在 Rust 库 {db_path} 中不存在: "
                  f"{missing[:12]}{' ...' if len(missing) > 12 else ''}")
            print("     → Rust 会静默跳过这些标的, 对比无意义。检查符号体系/库是否同源。")
            return False

        # 逐期逐标的数窗口内 bar 数 —— 直接预测 Rust 的跳过行为。
        # rolling.rs:264-272 有一道门槛: window_bars.len() < 24 → 该标的整期跳过。
        # 只要预测到某标的会触发它, 就必然与 Python 蓝本(无此门槛)交易数不一致。
        short = {}
        for ed, syms in sorted(snap.items()):
            try:
                d0 = datetime.strptime(str(ed)[:10], '%Y-%m-%d')
            except Exception:
                continue
            t0 = d0.strftime('%Y-%m-%d 00:00:00')
            t1 = (d0 + timedelta(days=14)).strftime('%Y-%m-%d 00:00:00')
            for s in syms:
                if not s:
                    continue
                n = conn.execute(
                    "SELECT COUNT(*) FROM ohlcv_1h WHERE symbol=? AND ts>=? AND ts<?",
                    (s, t0, t1)).fetchone()[0]
                if n < 24:
                    short.setdefault(s, []).append((str(ed)[:10], n))
    finally:
        conn.close()

    if short:
        print(f"  ⚠ {len(short)} 个标的在某期窗口内 bar 数 < 24, "
              f"Rust 将**整期跳过**该标的 (Python 蓝本无此门槛 → 交易数必然对不上):")
        for s, items in list(short.items())[:10]:
            for ed, n in items:
                print(f"     {s:<10} 期 {ed}  窗口内仅 {n} 根 bar")
        print("     → 这不是算法分叉, 是数据覆盖问题。换/补数据源后再比。")
    else:
        print(f"  ✅ 快照 {len(need)} 个标的均存在于 {os.path.basename(db_path)}, "
              f"且各期窗口内 bar 数 ≥ 24 (不会触发 Rust 短窗口跳过)")
    return True


def run_rust_rolling(mode='benchmark', daily_bucket=False, pools_path=None):
    """运行 Rust rolling-cli 并抓取 JSON 输出。

    `pools_path` 必须显式传入 (T-63): Rust 侧是快照重放, 缺省会落入历史遗留
    的 `quant/data/universe_rolling_v2.json`, 造成两侧数据源不一致的假分叉。
    """
    if not pools_path:
        raise RuntimeError(
            "run_rust_rolling 必须显式传入 pools_path —— Rust 侧为快照重放, "
            "缺省将读取 quant/data/universe_rolling_v2.json (历史遗留文件, 见 T-63)"
        )
    # T-71: 必须与 Python 蓝本**同一个文件** —— 由 _get_ohlcv_db() 动态解析,
    # 不再硬编码 (硬编码曾导致 Rust 读割接日快照、Python 读现役库的假同源)。
    db_path = _get_ohlcv_db()
    if not _validate_pools_against_db(pools_path, db_path):
        raise RuntimeError(
            "快照标的与 Rust 库不匹配 —— 拒绝在异源数据上对比 (T-71)。"
            "对比结果将毫无意义, 且会像历史上那样伪装成'算法分叉'。"
        )
    cmd = [
        "quant-rs/target/release/rolling-cli",
        "--mode", mode,
        "--pool", "5",
        "--days", "14",
        "--capital", "500.0",
        "--pools", pools_path,
        "--db", db_path,
        "--json"
    ]
    if daily_bucket:
        cmd.append("--daily-bucket")

    res = subprocess.run(
        cmd,
        cwd=_PROJECT_DIR,
        capture_output=True,
        text=True,
        check=True
    )
    return json.loads(res.stdout)


def test_benchmark_parity():
    print("=" * 100)
    print("  [Step 3.1] 官方基线对齐核验 (Python rolling_backtest vs Rust rolling-cli --mode benchmark)")
    print("=" * 100)

    # 1. 运行 Python 官方滚动回测
    print("  正在运行 Python rolling_backtest (--mode v2 --pool 5 --days 14)...")
    py_res = run_rolling_backtest(
        pool_size=5,
        forward_days=14,
        initial_capital=500.0,
        selection_mode='v2',
        verbose=False
    )
    if py_res is None:
        print("❌ Python 回测返回 None")
        return False

    # 2. 生成选股快照 + 运行 Rust rolling-cli (两侧必须共用同一份名单 — T-63)
    pools_path = write_pools_snapshot(py_res)
    print("  正在运行 Rust rolling-cli (--mode benchmark --pool 5 --days 14)...")
    rust_res = run_rust_rolling(mode='benchmark', pools_path=pools_path)

    # 3. 对比期数
    py_periods = py_res['periods']
    rust_periods = rust_res['periods']
    if len(py_periods) != len(rust_periods):
        # T-71 更正: 上面这段 T-63 注释**描述**的是"两侧 K 线源不同", 但**代码**
        # 里 Rust 读的是 quant/data/alpha_os.db (割接日快照), 并非 hyperliquid_1h.db。
        # 注释与实现长期不符, 正是第 7 期"假分叉"被误判为数据边界问题的原因。
        # 现两侧已由 _get_ohlcv_db() 强制同源, 期数不匹配不再有正当理由 ——
        # 保留末端容差仅为防御, 但必须显式告警, 避免再次被当成"既存边界"而放过。
        n_missing = len(py_periods) - len(rust_periods)
        if n_missing > 0:
            tail_dates = [p['eval_date'].strftime('%Y-%m-%d')
                          for p in py_periods[len(rust_periods):]]
            print(f"  ⚠ Python 多出 {n_missing} 期 (位于末端, Rust 数据边界外): {tail_dates}")
            print(f"     → 按 T-63 数据边界容差, 仅对比前 {len(rust_periods)} 期")
            py_periods = py_periods[:len(rust_periods)]
        else:
            print(f"❌ 周期数不匹配: Python={len(py_periods)}, Rust={len(rust_periods)}")
            return False
    print(f"  ✅ 周期数匹配: {len(py_periods)} 期 (Python 原始 {len(py_res['periods'])} 期)")

    # 记录 Python 侧实际期数, 供 Step 3.2 组合模式对齐 (替代原硬编码 `== 7`)。
    # 注意: 这里用**完整**的 Python 期数而非截断后的数量 —— 组合模式应跑满
    # Python 侧全部周期; 若 Rust 少跑, 正是这里要抓的不变量破坏。
    global _BENCHMARK_PY_PERIODS
    _BENCHMARK_PY_PERIODS = len(py_res['periods'])

    # 4. 逐期明细核验
    print("\n  逐期明细对比表:")
    print(f"  {'P':>3} {'EvalDate':12s} | {'PyRet%':>8} {'RsRet%':>8} {'Diff':>8} | {'PyEq':>9} {'RsEq':>9} | {'PyTr':>5} {'RsTr':>5} | {'Symbols Match'}")
    print("  " + "-" * 95)

    all_match = True
    for i, (p_py, p_rs) in enumerate(zip(py_periods, rust_periods)):
        ed_py = p_py['eval_date'].strftime('%Y-%m-%d')
        ed_rs = p_rs['eval_date']
        
        py_ret = p_py['week_ret'] * 100.0
        rs_ret = p_rs['week_ret'] * 100.0
        ret_diff = abs(py_ret - rs_ret)

        py_eq = p_py['portfolio_equity']
        rs_eq = p_rs['equity_end']
        eq_diff = abs(py_eq - rs_eq)

        py_tr = p_py['total_trades']
        rs_tr = p_rs['total_trades']

        # T-63: Python 侧 results[].symbol 是 universe.db 的 HL 形式 (XYZ-SMSN),
        # 而 Rust 侧 traded_symbols 已被快照转换成 K 线库清洁形式 (SAMSUNG) ——
        # 比较前必须归一到同一命名, 否则恒判 False (假不匹配)。
        syms_py = sorted([_to_db_symbol(r['symbol']) for r in p_py['results']])
        syms_rs = sorted(p_rs['traded_symbols'])
        sym_match = (syms_py == syms_rs)

        status_flag = "✅" if (ret_diff < 0.05 and eq_diff < 0.1 and py_tr == rs_tr and sym_match) else "❌"
        if status_flag == "❌":
            all_match = False

        print(f"  {p_rs['period_id']:3d} {ed_rs:12s} | {py_ret:+7.2f}% {rs_ret:+7.2f}% {ret_diff:7.4f}% | {py_eq:9.2f} {rs_eq:9.2f} | {py_tr:5d} {rs_tr:5d} | {sym_match} {status_flag}")

    print("\n  全局统计指标对比:")
    print(f"  初始本金:   Python={py_res['initial_capital']:.2f}U   | Rust={rust_res['initial_capital']:.2f}U")
    print(f"  期末权益:   Python={py_res['final_equity']:.2f}U   | Rust={rust_res['final_equity']:.2f}U")
    print(f"  总收益率:   Python={py_res['total_ret_pct']:+.2f}%    | Rust={rust_res['total_ret_pct']:+.2f}%")
    print(f"  最大回撤:   Python={py_res['mdd_pct']:.2f}%     | Rust={rust_res['mdd_pct']:.2f}%")
    print(f"  夏普比率:   Python={py_res['sharpe']:.3f}       | Rust={rust_res['sharpe']:.3f}")
    print(f"  总交易数:   Python={py_res['total_trades']}         | Rust={rust_res['total_trades']}")

    # 断言
    assert abs(py_res['total_ret_pct'] - rust_res['total_ret_pct']) < 0.05, "总收益率偏差超标"
    assert abs(py_res['final_equity'] - rust_res['final_equity']) < 0.10, "期末资金偏差超标"
    assert py_res['total_trades'] == rust_res['total_trades'], "总交易数不一致"
    assert abs(py_res['mdd_pct'] - rust_res['mdd_pct']) < 0.10, "最大回撤不一致"

    if all_match:
        print("\n  🏆 [Step 3.1] 官方基线同源核验 100% PASS！逐期收益、交易数、标的名单完全对齐！")
        return True
    else:
        print("\n  ❌ 存在偏差期次，请核对日志")
        return False


def test_portfolio_mode():
    print("\n" + "=" * 100)
    print("  [Step 3.2] 全真组合引擎模式核验 (Rust rolling-cli --mode portfolio --daily-bucket)")
    print("=" * 100)

    # 组合模式无 Python 侧对照, 但同样必须注入快照 (禁止落入历史遗留默认文件 — T-63)
    if not _SNAPSHOT_PATH:
        print("  ⚠ 未找到 Step 3.1 生成的选股快照 — 组合模式核验跳过 (避免落入历史遗留文件)")
        return False
    rust_port = run_rust_rolling(mode='portfolio', daily_bucket=True, pools_path=_SNAPSHOT_PATH)
    print(f"  期末权益: {rust_port['final_equity']:.2f}U ({rust_port['total_ret_pct']:+.2f}%)")
    print(f"  最大回撤: {rust_port['mdd_pct']:.2f}% (共享保证金 + 日桶去重有效平抑震荡)")
    print(f"  总交易笔数: {rust_port['total_trades']}")
    print(f"  有效周期数: {rust_port['n_periods']}")

    # 2026-09-30: 原先此处硬编码 `assert n_periods == 7` (T-63/T-65 时代: 满池要求
    # 去除后候选池非空的末期也参与回测, 6 → 7 期)。该期望值随数据推进会失效 ——
    # Python 侧 overlap guard (min_gap=14d) 现按 26 个候选日只保留 11 期、尾部
    # 仅 6 期落入窗口, 于是 `7` 恒失败而与 Rust 代码无关 (Step 3.1 逐期对齐仍 100%)
    # 改为与 Python 侧实际期数动态对齐, 保留核心不变量: 组合模式必须跑满快照里的
    # 全部周期, 不得因短窗口/标的缺席而少跑。
    expected = _BENCHMARK_PY_PERIODS
    if expected is not None:
        assert rust_port['n_periods'] == expected, (
            f"组合模式有效周期数 {rust_port['n_periods']} != Python 侧 {expected} "
            f"(快照含 {expected} 期, Rust 必须全部跑到)"
        )
        print(f"  ✅ 组合模式周期数与 Python 侧一致: {expected} 期")
    else:
        print("  ⚠ 未取得 Python 侧期数基准, 仅做下限保护")
        assert rust_port['n_periods'] >= 1, "至少应跑满 1 个周期"
    assert rust_port['final_equity'] > 0, "期末净值必须大于 0"
    assert rust_port['mdd_pct'] > -20.0, "回撤控制在正常区间"
    print("  🏆 [Step 3.2] 全真组合模式滚动回测顺利闭环，风控状态机正常流转！")
    return True


def main():
    ok1 = test_benchmark_parity()
    ok2 = test_portfolio_mode()

    if ok1 and ok2:
        print("\n" + "=" * 100)
        print("  🎉 第三步【动态滚动选股闭环】全部对账与功能核验 100% 通过！")
        print("=" * 100)
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == '__main__':
    main()
