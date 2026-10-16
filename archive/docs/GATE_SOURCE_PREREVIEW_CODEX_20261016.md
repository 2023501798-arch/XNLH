# 数据源与gate上下文修复预审（codex；2026-10-16）

- 候选：agy/T-GATE-20261016-source-and-gate @ 1d64ae212ddb8e1bddd2b1a8f73fd17cd9c75dc8。
- 基点：origin/main @ 0d83c21be33a8591292a7a0a063571e31ac0c4a3。
- 结论：两项限定修复预审通过；可与STOP01汇总后进入最终门禁，尚未获main合入或生产操作授权。

## 核对差分

codex与source_boundary_review独立审阅：fixture控制base发现根和路径函数，保留catalog-only的真实engine.run/manifest及缺库异常断言；未修改全局自动发现契约。rust_accel的run_rust_rolling_backtest在breadth_gate=True时同时传入显式db_path_ohlcv与db_path_alpha，避免要求环境目录额外存在行情库；未改Rust门禁算法、策略参数、风控阈值。

新增回归实际执行已安装quant_rs，未mock真实Rust入口；显式缺源仍报错，空环境与损坏冲突库下结果一致。测试仍依赖真实历史库及池文件，不声称纯合成、自包含或覆盖所有其他helper。fixture中的宽泛except可后续简化，本次有效断言与独立实际执行不受影响，不另设阻塞。

## codex独立验证

独立worktree基于候选，data/alpha_os.db仅临时软链接本地既有/mnt/d/XNLH/data/alpha_os.db供只读历史回放；pytest写入由conftest隔离、禁网络，不连接生产。命令：

```bash
PYTHONDONTWRITEBYTECODE=1 /home/man_shan_ji/xnlh-venv/bin/python -m pytest -q -p no:cacheprovider quant/tests/test_backtest_source_boundary.py quant/tests/test_pyo3_acceleration.py -rs --tb=short
```

实际输出：24 passed in 100.67s，退出0，无skip。包含4个原失败用例、新隔离用例和两文件全部相邻验证。另核对agy原始scratch/verify_gate_fixes.log：5 passed in 98.10s及REAL_EXIT_CODE=0，与其报告一致。

未重复全量门禁；STOP01源码没有在本候选改动，也不据本次Python测试更新Rust/生产运行结论。

## 汇总与最终门禁交接

agy基于最新远程main创建独立汇总分支，按序仅选入：

1. STOP01分支五提交：b063372、5d6f9a6、5db9d35、4177ec8、f407e15。
2. 本分支三提交：779bccc、5f517f9、1d64ae2。

不cherry-pick codex审阅分支（它们含候选历史），不改两项已预审业务实现。TASK_BOARD若冲突，按实测状态保留STOP01、日期修复与两项gate修复全部记录，旧12/13保留为历史，不冒称最终通过。归档本次及前轮关键审阅结论即可，不把过时状态覆盖回来。若main已前进，先核对差分与冲突，不能强推。

最终在汇总候选执行code_check.py --full一次，完整输出与真实subprocess.returncode落日志；补齐已需的独立路径/私有库/新鲜构建环境后再开始，禁止门禁过程中反复乱补软链、删除真实库、隐藏失败或制造fresh时间戳。记录实际输入来源、二进制/扩展绑定与skip明细；后端不可用明确未验证。提交/push汇总候选，交codex最终核对后由用户批准合入。不要先分别合两个业务分支。

## 保留的既有范围边界

load_runtime_breadth_windows(eval_dates=...)仍只传alpha，同类额外OHLCV依赖未在本次修复。静态调用搜索显示当前仓内消费者仅测试，真实滚动入口不调用该helper。本轮未独立复现其隔离环境失败，登记为后续核实，不把本次限定修复夸称rust_accel所有入口已收敛，也不强塞最终候选。STOP02/03继续独立；生产部署必须另行报备与授权。
