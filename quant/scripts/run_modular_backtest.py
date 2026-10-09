"""
模块化流水线回测 CLI 运行工具
==============================
支持四阶段算子乐高式插拔运行，输出标准报告并落库至 experiments.db。

用法示例:
  python quant/scripts/run_modular_backtest.py                         # 跑标准 Plan C 基线
  python quant/scripts/run_modular_backtest.py --gate passthrough     # 消融实验: 无门禁
  python quant/scripts/run_modular_backtest.py --universe random      # 对照组: 随机选股
  python quant/scripts/run_modular_backtest.py --list                 # 列出历史实验
  python quant/scripts/run_modular_backtest.py --compare EXP-1 EXP-2  # 对比两个实验
"""
import sys
import os
import argparse

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE) if os.path.basename(_HERE) == 'scripts' else _HERE
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)

for p in [_PROJECT_DIR, _QUANT_DIR]:
    if p not in sys.path:
        sys.path.insert(0, p)

from quant.backtest.pipeline import (
    PipelineBacktestEngine,
    ExperimentStore,
    MomentumV2UniverseOperator,
    RandomUniverseOperator,
    StaticUniverseOperator,
    AtrUniverseOperator,
    BreadthGateOperator,
    PassThroughGateOperator,
    BreakoutSignalOperator,
    PlanCExitOperator,
)


def parse_args():
    parser = argparse.ArgumentParser(description="模块化回测管道执行器")
    parser.add_argument("--universe", choices=["momentum", "random", "atr", "static"], default="momentum",
                        help="选池算子 (默认: momentum)")
    parser.add_argument("--gate", choices=["breadth", "passthrough"], default="breadth",
                        help="门禁算子 (默认: breadth)")
    parser.add_argument("--signal", choices=["breakout"], default="breakout",
                        help="开仓信号算子 (默认: breakout)")
    parser.add_argument("--exit", choices=["planc"], default="planc",
                        help="出场状态机算子 (默认: planc)")
    parser.add_argument("--symbols", type=str, default="",
                        help="当 universe=static 时指定标的列表，逗号分隔")
    parser.add_argument("--seed", type=int, default=42,
                        help="随机选股种子 (默认: 42)")
    parser.add_argument("--pool", type=int, default=5,
                        help="资产池大小 (默认: 5)")
    parser.add_argument("--capital", type=float, default=500.0,
                        help="初始本金 (默认: 500.0)")
    parser.add_argument("--name", type=str, default="",
                        help="实验名称备注")
    parser.add_argument("--no-save", action="store_true",
                        help="不持久化到 experiments.db")
    parser.add_argument("--list", action="store_true",
                        help="列出历史回测实验")
    parser.add_argument("--compare", nargs=2, metavar=("EXP1", "EXP2"),
                        help="对比两组实验指标")
    return parser.parse_args()


def main():
    args = parse_args()
    store = ExperimentStore()

    # 1. 列表模式
    if args.list:
        experiments = store.list_experiments(limit=20)
        print("\n" + "=" * 88)
        print(f"  {'实验编号':<24} | {'总收益':<8} | {'MDD':<8} | {'交易数':<6} | {'胜率':<6} | {'PF':<5} | {'名称'}")
        print("-" * 88)
        if not experiments:
            print("  暂无历史实验记录")
        for e in experiments:
            print(f"  {e['id']:<24} | {e['total_ret_pct']:+6.2f}% | {e['mdd_pct']:5.2f}% | "
                  f"{e['total_trades']:4d}笔 | {e['win_rate_pct']:4.1f}% | {e['profit_factor']:4.2f} | {e['name']}")
        print("=" * 88 + "\n")
        return

    # 2. 对比模式
    if args.compare:
        exp1, exp2 = args.compare
        diff = store.compare(exp1, exp2)
        print("\n" + "=" * 70)
        print(f"  实验对比: {exp1} vs {exp2}")
        print("-" * 70)
        e1, e2, d = diff['experiment_1'], diff['experiment_2'], diff['diff']
        print(f"  指标              {e1['name'][:18]:<20} {e2['name'][:18]:<20} {'差值 (E2 - E1)'}")
        print(f"  总收益率:         {e1['ret']:+7.2f}%             {e2['ret']:+7.2f}%             {d['ret_diff']:+7.2f}%")
        print(f"  最大回撤:         {e1['mdd']:7.2f}%              {e2['mdd']:7.2f}%              {d['mdd_diff']:+7.2f}%")
        print(f"  总交易笔数:       {e1['trades']:4d} 笔              {e2['trades']:4d} 笔              {d['trades_diff']:+4d} 笔")
        print(f"  胜率:             {e1['win_rate']:5.1f}%              {e2['win_rate']:5.1f}%              {d['win_rate_diff']:+5.1f}%")
        print(f"  获利因子 (PF):    {e1['pf']:5.2f}               {e2['pf']:5.2f}               {d['pf_diff']:+5.2f}")
        print("=" * 70 + "\n")
        return

    # 3. 运行回测
    # 算子组装
    if args.universe == "random":
        universe_op = RandomUniverseOperator(seed=args.seed)
    elif args.universe == "atr":
        universe_op = AtrUniverseOperator()
    elif args.universe == "static":
        syms = [s.strip() for s in args.symbols.split(",") if s.strip()]
        universe_op = StaticUniverseOperator(symbols=syms)
    else:
        universe_op = MomentumV2UniverseOperator(min_evals=2)

    gate_op = PassThroughGateOperator() if args.gate == "passthrough" else BreadthGateOperator()
    signal_op = BreakoutSignalOperator()
    exit_op = PlanCExitOperator()

    engine = PipelineBacktestEngine(
        universe=universe_op,
        gate=gate_op,
        signal=signal_op,
        exit=exit_op,
        initial_capital=args.capital,
        pool_size=args.pool,
    )

    print("\n[Pipeline] 启动回测...")
    res = engine.run()
    print(res.summary())

    if not args.no_save:
        exp_name = args.name or f"{universe_op.name} + {gate_op.name} + {exit_op.name}"
        exp_id = store.save(res, name=exp_name)
        print(f"\n[Storage] 实验已保存至 experiments.db | 实验编号: {exp_id}\n")


if __name__ == '__main__':
    main()
