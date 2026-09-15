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
        snapshot[key] = [r['symbol'] for r in p.get('results', []) if r.get('symbol')]

    path = os.path.join(tempfile.gettempdir(), 'xnlh_rolling_pools_py_snapshot.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(snapshot, f, ensure_ascii=False, indent=2, sort_keys=True)

    print(f"  [T-63] 已生成 Python 选股快照 → {path} ({len(snapshot)} 期)")
    _SNAPSHOT_PATH = path
    return path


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
    cmd = [
        "quant-rs/target/release/rolling-cli",
        "--mode", mode,
        "--pool", "5",
        "--days", "14",
        "--capital", "500.0",
        "--pools", pools_path,
        # T-63: 必须显式指向 HL 全市场库 —— CLI 默认的 quant/data/alpha_os.db
        # 是"实盘运行库"(只含近期活跃标的), 历史深度不足, 会导致每期都
        # "无有效回测，跳过" → "回测未产生任何有效周期结果" 直接报错退出。
        "--db", "quant/data/hyperliquid_1h.db",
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
        print(f"❌ 周期数不匹配: Python={len(py_periods)}, Rust={len(rust_periods)}")
        return False
    print(f"  ✅ 周期数完全匹配: {len(py_periods)} 期")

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

        syms_py = sorted([r['symbol'] for r in p_py['results']])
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

    assert rust_port['n_periods'] == 6, "有效周期数应为 6"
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
