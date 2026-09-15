"""权威回测业绩快照 —— 门禁关 / 门禁开 双版本对比（当前口径基线复核）

用途
----
用**当前生产口径**跑一次 14 天滚动换股回测的两个版本（`breadth_gate` 关 / 开），
输出收益 / 年化 / MDD / 夏普 / 卡玛 / 交易数 / 周期分布等完整指标。
是 `quant/docs/STATUS.md`「回测口径基线」一节的**复现入口** —— 每次改动退出预设、
选股逻辑或引擎口径后，用它快速核对"策略水平有没有漂移"。

为什么需要它
------------
双引擎同源（T-63 / T-65）只保证 Python 与 Rust 算出**同一个数**，不保证那个数
仍对应"我们以为的口径"。本脚本与 `compare_rolling_rust_py.py` 配合使用：

  · 本脚本                        → 数字是多少（业务口径）
  · `compare_rolling_rust_py.py`  → 数字可不可信（双引擎互证）

口径（与实盘一致）
------------------
v2 三层打分选股 · 14 天滚动换股 · Top5 等权 20% · **纯 Mode B**（插针已退役）
· **三段式保本**（be_threshold=0.015 / be_buffer=0.002）· HL 真实费率 · 全周期无前视。

用法
----
    python3 quant/scripts/backtest_perf_snapshot.py

注: 结果依赖 `alpha_os.db` 的 K 线新鲜度；末段数据缺失时最后一期收益会略偏低，
不影响版本间对比结论（两版本读同一份数据）。
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT = os.path.dirname(_HERE)
_ROOT = os.path.dirname(_QUANT)
for _p in (_QUANT, _ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from quant.universe.rolling_backtest import run_rolling_backtest  # noqa: E402

# 权威口径: pool_size=5 / forward_days=14 / initial_capital=500 / v2 三层打分
COMMON = dict(pool_size=5, forward_days=14, initial_capital=500.0,
              selection_mode='v2', verbose=False)

VERSIONS = (('未开门禁 breadth_gate=False', False),
            ('开启门禁 breadth_gate=True', True))


def scalar(res, *names):
    """按候选键名顺序取值（容忍上游键名演进）。"""
    for n in names:
        if n in res:
            return res[n]
    return None


def main():
    for label, gate in VERSIONS:
        print('=' * 84)
        print(f'  {label}')
        print('=' * 84)
        res = run_rolling_backtest(breadth_gate=gate, **COMMON)
        if res is None:
            print('  ❌ 回测返回 None（评估数据不足？）')
            continue

        print(f"  期末权益     : ${scalar(res, 'final_equity'):.2f}")
        print(f"  总收益率     : {scalar(res, 'total_ret_pct'):+.2f}%")
        print(f"  年化收益     : {scalar(res, 'ann_ret_pct'):+.2f}%")
        print(f"  最大回撤     : {scalar(res, 'mdd_pct'):.2f}%")
        print(f"  夏普比率     : {scalar(res, 'sharpe'):.3f}")
        print(f"  卡玛比率     : {scalar(res, 'calmar'):.2f}")
        print(f"  总交易数     : {scalar(res, 'total_trades')}")
        print(f"  有效周期数   : {scalar(res, 'n_periods')} "
              f"(正 {scalar(res, 'n_positive_periods')} / "
              f"负 {scalar(res, 'n_negative_periods')})")
        print(f"  周均收益     : {scalar(res, 'avg_week_ret_pct'):+.2f}%   "
              f"最佳 {scalar(res, 'best_week_pct'):+.2f}%   "
              f"最差 {scalar(res, 'worst_week_pct'):+.2f}%")
        print(f"  使用标的数   : {scalar(res, 'n_symbols_used')}")
        print()
    return 0


if __name__ == '__main__':
    sys.exit(main())
