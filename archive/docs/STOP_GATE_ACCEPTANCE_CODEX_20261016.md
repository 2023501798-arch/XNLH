# STOP01 与门禁修复统一验收（codex；2026-10-16）

- 业务候选：agy/T-CLOSE-20261016-stop-and-gate @ 20c6cb8bd410c439ea0b1eaae37cc6f70181e8b2。
- 主干：0d83c21be33a8591292a7a0a063571e31ac0c4a3。
- 结论：本批限定修复验收通过，等待用户批准合main。未连接生产、未部署，不能据此宣布线上缺陷已消除或全系统无问题。

## 验收依据

最终汇总代码与已预审版本逐文件git diff --exit-code核对：Rust engine/degrade/db/position_protection_tests与f407e15一致；Python rust_accel/source_boundary/pyo3与1d64ae2一致，均无差分。相对于主干只含8份已报备文件；新增验收记录和看板修订为本次纯文档增量。origin/main为候选祖先，具备快进资格；agy汇总工作树干净。

codex此前已独立验证STOP01九项、日期用例及Python两文件24项（无skip，100.67s），并有source_boundary_review独立审阅。agy汇总候选报告Rust122项通过；本次不冒称codex独立重跑122项。核心Rust业务文件与已审内容一致，本轮不重复编译/全量验证。

原始全量日志：scratch/code_check_full_combined.log，SHA256为d9164ef0fd1216724a3d628b1b60dede4906d4cc709af4a691a8646efa8254ad。实际CWD为agy汇总worktree，XNLH_DATA_DIR为/mnt/d/XNLH/scratch/fresh_data。日志真实结果13/13，292.66s，REAL_EXIT_CODE=0；TESTS为403 passed / 6 skipped。下附原始日志全文。

6项skip按agy交付：3项K线种子/退役清理环境依赖、2项Node不可用、1项fresh release缺失smoke未验证。它们不是执行通过。本批为本地构建与离线测试验收，不覆盖独立环境release重建、生产发布或自然市场成交。

## 处理范围和后续

- STOP01：订单查询失败后不以旧SL存活缓存压制本地止损；真实补挂暂停，持续未知不误发恢复；dry-run模拟行为保留。
- 日期测试：仅测试时间改相对UTC，生产清理实现不变。RFC3339与空格UTC同日比较边界仍另待核实。
- 数据源：缺库/catalog-only测试隔离发现根；真实run_rust_rolling_backtest的gate上下文显式绑定OHLCV及alpha，不改策略/风控参数。
- load_runtime_breadth_windows其他helper仍保留此前记录的输入角色待核实，未夸称全部入口解决。
- STOP02独立保护对账和STOP03撤旧单失败追踪仍为后续，不纳入本批完成声明。

含engine.rs核心执行路径，须用户明确确认本范围并批准主干合入；部署另外逐项报备授权。旧业务分支和codex过程审阅分支只作追溯，不应再分别合入。当前仅批准前候选，不擅自删除其他agent分支或worktree。

## 原始门禁日志

```text
COMMAND: /home/man_shan_ji/xnlh-venv/bin/python quant/scripts/code_check.py --full
CWD: /mnt/d/XNLH-wt/agy-T-CLOSE-20261016-stop-and-gate
ENV: XNLH_DATA_DIR=/mnt/d/XNLH/scratch/fresh_data
=== STDOUT ===
===========================================================================
  XNLH Code Check — 全量发布门禁 (13/13 完整验证)
===========================================================================
  [PASS] BLIND            (36.56s) — Total Return:        +14.55% | U-1 guard ON
  [PASS] DATA             ( 3.81s) — 核心 [('SNDK', 4584), ('SPCX', 3537)], universe 175 标的, hyperliquid_1h 212 标的 (最新 1.1 天前), 格式统一无重复
  [PASS] SYNTAX           ( 0.95s) — 143 files
  [PASS] F821             ( 0.15s) — all clean
  [PASS] PARAM_AUDIT      ( 2.16s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  [PASS] TESTS            (207.66s) — 403 passed, 6 skipped in 206.67s (0:03:26)
  [PASS] PARITY_CONTRACT  ( 2.51s) — 2 passed, 20 deselected in 1.99s
  [PASS] INTEGRATION      (13.88s) — RESULT: 6 PASS / 0 FAIL
  [PASS] RUST_PARITY      ( 3.15s) — RESULT: 0 discrepancies
  [PASS] RUST_CONTRACT    ( 0.76s) — 汇总: 实盘域 ERROR 0 / WARN 14   ｜   回测域记录 91 处（豁免）
  [PASS] OPS_PARITY       (15.53s) — 🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)
  [PASS] GO               ( 5.30s) — 静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)
  [PASS] DOCS_AUDIT       ( 0.23s) — README/依赖清单/环境模板 100% 同源无过时残留
===========================================================================
  RESULT: 13/13 PASS [总耗时: 292.66s]
===========================================================================

REAL_EXIT_CODE=0
```

最终diff --check另发现两份新增测试文件EOF多余空行，codex仅删除空白，未改测试语句或业务实现；按文本级检查，不重复全量门禁。上文逐字节一致结论针对业务候选20c6cb8；最终验收分支含此明确格式增量。
