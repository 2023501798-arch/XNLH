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
    BacktestReporter,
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
    parser.add_argument("--backend", choices=["python", "rust"], default="python",
                        help="出场撮合后端引擎 (默认: python, 可选: rust)")
    parser.add_argument("--symbols", type=str, default="",
                        help="当 universe=static 时指定标的列表，逗号分隔")
    parser.add_argument("--seed", type=int, default=42,
                        help="随机选股种子 (默认: 42)")
    parser.add_argument("--pool", type=int, default=5,
                        help="资产池大小 (默认: 5)")
    parser.add_argument("--capital", type=float, default=500.0,
                        help="初始本金 (默认: 500.0)")
    parser.add_argument('--start', help='首个评估日下限（UTC，包含）')
    parser.add_argument('--end', help='末个评估日上限（UTC，包含）')
    parser.add_argument('--forward-days', type=int, default=14)
    parser.add_argument('--rotation-days', type=int, default=14)
    parser.add_argument('--warmup-bars', type=int, default=200)
    parser.add_argument('--gate-refresh-hours', type=int, help='期内门禁刷新间隔；默认仅轮换日起点判定')
    parser.add_argument('--gate-refresh-offset-hours', type=float, default=0.0, help='相对 UTC 零点的刷新偏移，例如 7.25 为 07:15')
    parser.add_argument('--data-dir', help='显式数据根目录（包含行情库、alpha库或列存目录）')
    parser.add_argument('--db-ohlcv', help='显式离线行情 SQLite 路径')
    parser.add_argument('--db-alpha', help='显式门禁/选股行情 SQLite 路径')
    parser.add_argument('--db-universe', help='显式评估记录 SQLite 路径')
    parser.add_argument('--experiment-db', help='实验台账 SQLite 路径')
    parser.add_argument("--name", type=str, default="",
                        help="实验名称备注")
    parser.add_argument("--tags", type=str, default="",
                        help="实验分类标签，多个逗号分隔 (例如: baseline,rust)")
    parser.add_argument("--export-md", type=str, default="",
                        help="导出 Markdown 格式回测报告至指定文件路径")
    parser.add_argument("--no-save", action="store_true",
                        help="不持久化到 experiments.db")
    parser.add_argument("--list", action="store_true",
                        help="列出历史回测实验")
    parser.add_argument("--tag-filter", type=str, default="",
                        help="配合 --list 使用，按标签过滤实验")
    parser.add_argument("--compare", nargs=2, metavar=("EXP1", "EXP2"),
                        help="对比两组实验指标")
    parser.add_argument("--compare-baseline", type=str, metavar="EXP_ID",
                        help="将指定历史实验直接与官方 Plan C 基线对比")
    return parser.parse_args()


def _query_store(experiment_db):
    """查询模式专用: 只读实验台账。

    列举/比较/基线对比都是纯查询, 不得触发建表或迁移; 库不存在时明确告知,
    不静默新建空库 (否则一次 --list 就会凭空造出 experiments.db)。
    """
    store = ExperimentStore(experiment_db, read_only=True)
    if not store.available:
        print(f"\n[错误] 实验台账不存在: {store.db_path}")
        print("       尚未生成过实验, 或 --experiment-db 指向了错误路径。")
        print("       先跑一次回测生成实验 (不加 --no-save), 或用 --db-universe 等参数确认数据路径。")
        raise SystemExit(2)
    return store


def main():
    args = parse_args()
    store = _query_store(args.experiment_db) if (
        args.list or args.compare or args.compare_baseline) else None

    # 1. 列表模式
    if args.list:
        tag_f = args.tag_filter.strip() if args.tag_filter else None
        experiments = store.list_experiments(tag=tag_f, limit=20)
        filter_hint = f" (过滤标签: {tag_f})" if tag_f else ""
        print("\n" + "=" * 98)
        print(f"  【历史回测实验台账】{filter_hint}")
        print(f"  {'实验编号':<24} | {'总收益':<8} | {'MDD':<8} | {'交易数':<6} | {'胜率':<6} | {'PF':<5} | {'标签':<12} | {'名称'}")
        print("-" * 98)
        if not experiments:
            print("  暂无匹配的历史实验记录")
        for e in experiments:
            tags_disp = (e.get('tags') or '')[:12]
            print(f"  {e['id']:<24} | {e['total_ret_pct']:+6.2f}% | {e['mdd_pct']:5.2f}% | "
                  f"{e['total_trades']:4d}笔 | {e['win_rate_pct']:4.1f}% | {e['profit_factor']:4.2f} | {tags_disp:<12} | {e['name']}")
        print("=" * 98 + "\n")
        return

    # 2. 对比模式
    if args.compare:
        exp1, exp2 = args.compare
        diff = store.compare(exp1, exp2)
        print(f"  比较口径: {diff['comparison_note']}")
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

    # 3. 与官方基准对比模式
    if args.compare_baseline:
        exp_id = args.compare_baseline.strip()
        comp = store.compare_to_baseline(exp_id)
        print(f"  比较口径: {comp['comparison_note']}")
        b, e, d = comp['baseline'], comp['experiment'], comp['diff']
        print("\n" + "=" * 72)
        print(f"  【官方 Plan C 基线穿透对比】 实验编号: {exp_id}")
        print("-" * 72)
        print(f"  指标              {'官方基线 (Plan C)':<20} {'当前实验':<20} {'相对差异 (Δ)'}")
        print(f"  总收益率:         {b['ret']:+7.2f}%             {e['ret']:+7.2f}%             {d['ret_diff']:+7.2f}%")
        print(f"  最大回撤:         {b['mdd']:7.2f}%              {e['mdd']:7.2f}%              {d['mdd_diff']:+7.2f}%")
        print(f"  总交易笔数:       {b['trades']:4d} 笔              {e['trades']:4d} 笔              {d['trades_diff']:+4d} 笔")
        print(f"  胜率:             {b['win_rate']:5.1f}%              {e['win_rate']:5.1f}%              {d['win_rate_diff']:+5.1f}%")
        print(f"  获利因子 (PF):    {b['pf']:5.2f}               {e['pf']:5.2f}               {d['pf_diff']:+5.2f}")
        print("=" * 72 + "\n")
        return

    # 4. 运行回测
    # 算子组装
    if args.universe == "random":
        universe_op = RandomUniverseOperator(seed=args.seed)
    elif args.universe == "atr":
        universe_op = AtrUniverseOperator()
    elif args.universe == "static":
        syms = [s.strip() for s in args.symbols.split(",") if s.strip()]
        if len(set(syms)) != len(syms) or len(syms) != args.pool:
            raise ValueError('--symbols 必须提供与 --pool 数量相同的不同标的')
        universe_op = StaticUniverseOperator(symbols=syms)
    else:
        universe_op = MomentumV2UniverseOperator(min_evals=2)

    gate_op = PassThroughGateOperator() if args.gate == "passthrough" else BreadthGateOperator()
    signal_op = BreakoutSignalOperator()
    exit_op = PlanCExitOperator(backend=args.backend)

    engine = PipelineBacktestEngine(
        universe=universe_op,
        gate=gate_op,
        signal=signal_op,
        exit=exit_op,
        initial_capital=args.capital,
        pool_size=args.pool,
        backend=args.backend,
        forward_days=args.forward_days,
        rotation_days=args.rotation_days,
        warmup_bars=args.warmup_bars,
        start_date=args.start,
        end_date=args.end,
        gate_refresh_hours=args.gate_refresh_hours,
        gate_refresh_offset_hours=args.gate_refresh_offset_hours,
        db_path_ohlcv=args.db_ohlcv,
        db_path_alpha=args.db_alpha,
        db_path_universe=args.db_universe,
        data_dir=args.data_dir,
    )

    print("\n[Pipeline] 启动回测...")
    res = engine.run()

    exp_name = args.name or f"{universe_op.name} + {gate_op.name} + {exit_op.name}"
    exp_id = None

    # 持久化实验记录 (先入库获取全局唯一流水号)
    if not args.no_save:
        store = ExperimentStore(args.experiment_db)
        tag_list = [t.strip() for t in args.tags.split(",") if t.strip()]
        if args.backend != "python":
            tag_list.append(args.backend)
        exp_id = store.save(res, name=exp_name, tags=tag_list)

    # 综合富看板报告输出 (首屏印刻实验流水号与拓扑名称)
    reporter = BacktestReporter(res, experiment_id=exp_id, name=exp_name)
    print(reporter.generate_console_report())

    # 可选导出 Markdown 报告
    if args.export_md:
        md_path = reporter.export_markdown_report(args.export_md, title=f"XNLH 回测实验报告 - {exp_name}")
        print(f"[Report] Markdown 报告已导出至: {md_path}")

    if exp_id:
        print(f"[Storage] 实验已保存至 experiments.db | 实验编号: {exp_id}\n")


if __name__ == '__main__':
    main()
