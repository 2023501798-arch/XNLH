# STOP01 最终候选门禁审阅（codex；2026-10-16）

- 候选：agy/T-FIX-20261016-SL-01 @ f407e15，基点main@0d83c21。
- 结论：STOP01业务预审及日期测试修复认可；整体候选最终验收暂不通过，尚缺全量13/13。未合main、未连接生产。
- 对5d6f9a6后的差分静态审阅：db.rs仅cfg(test)函数改相对UTC时间，仍清旧留新；保护测试仅改准确命名/注释。source_boundary_review亦独立确认，无新增业务路径变动。

## 日期测试

codex在独立worktree编译候选源码（复用agy target依赖缓存），取消TG/HL私钥环境变量，运行：

```bash
env -u TELEGRAM_BOT_TOKEN -u TELEGRAM_CHAT_ID -u TG_BOT_TOKEN -u TG_CHAT_ID -u HL_AGENT_PRIVATE_KEY CARGO_TARGET_DIR=/mnt/d/XNLH-wt/agy-T-FIX-20261016-SL-01/quant-rs/target cargo test --offline --package xnlh-real --bin xnlh-real db::tests::test_position_snapshots_and_archive
```

结果1 passed / 0 failed / 121 filtered，0.02s，退出0。全部122项通过为agy报告，本轮不冒称独立重跑；先前codex已验证STOP01九项及完整引擎121通过/固定日期一项失败。

## 门禁日志核对

读取/mnt/d/XNLH/scratch/code_check_full_stop01.log：12/13 PASS，215.78s；TESTS为4 failed / 398 passed / 6 skipped，其余12项PASS。末尾为`EXIT_CODE= `，没有有效数字，因此不能把日志称作已保存真实退出码。失败本身从结果明确，但后续运行应使用scratch内脚本或subprocess记录实际returncode，避免外层shell展开丢失。

日志只含TESTS摘要，无法据此确认具体失败原因。codex从pytest cache定位四项后，在main@0d83c21实际执行以下只读/私有测试（conftest隔离写库并禁网络）：

```bash
PYTHONDONTWRITEBYTECODE=1 /home/man_shan_ji/xnlh-venv/bin/python -m pytest -q -p no:cacheprovider quant/tests/test_backtest_source_boundary.py::test_r3_catalog_only_engine_run_completes_with_manifest quant/tests/test_backtest_source_boundary.py::test_r3_missing_required_inputs_raises_with_context quant/tests/test_pyo3_acceleration.py::test_rust_rolling_backtest_breadth_gate quant/tests/test_pyo3_acceleration.py::test_rust_rolling_backtest_hyperliquid_fee --tb=short
```

实际4 failed in 8.22s，退出1，证明是主干继承问题，并非本次Rust止损补丁引入。失败位置及输出：

```text
test_backtest_source_boundary.py:174:
assert ctx.db_path_ohlcv is None
AssertionError: assert '/mnt/d/XNLH/data/hyperliquid_1h.db' is None

test_backtest_source_boundary.py:205:
Failed: DID NOT RAISE <class 'FileNotFoundError'>

test_pyo3_acceleration.py:92 / :135
quant/core/rust_accel.py:146:
gate_context = BacktestContext(db_path_alpha=db_path)
quant/backtest/pipeline/base.py:117 -> resolve_valid_db_path
FileNotFoundError: 指定数据目录缺少所需数据库:
hyperliquid_1h.db=/tmp/xnlh-pytest-4pi8hpmo/hyperliquid_1h.db
```

## 两张后续小工单

### T-TEST-20261016-source-fixture-isolation（P2）

两项source_boundary用例删除XNLH_DATA_DIR后，实际会自动发现根目录已有行情库，却断言None/缺库。测试前提依赖操作者本地文件，不能靠移走真实库或新建软链追绿。

最小修改：仅测试fixture构造私有目录并控制所有发现根/显式目录，使catalog-only没有可发现SQLite、missing-input确实缺行情。保持真实engine.run和manifest链、缺源错误角色/路径断言；不改业务自动发现语义、不skip、不删断言。

### T-BT-20261016-rust-gate-context-source（P1）

真实调用缺陷：run_rust_rolling_backtest已获明确db_path，breadth_gate=True却只把它传为alpha角色；BacktestContext默认还必需ohlcv角色，故误查XNLH_DATA_DIR下另一库。正常CLI若环境目录恰有库会掩盖此缺陷。不能简单定性为两项Python测试缺文件。

最小范围：核对gate实际消费角色，让此gate上下文仅使用显式输入形成所需角色；可评估同时显式传db_path_ohlcv与db_path_alpha均为调用者db_path，确认不额外需要universe后实施。不要放宽BacktestContext全局缺库约束，不改真实Rust门禁算法/策略/参数。

验收：私有有效行情输入、独立空XNLH_DATA_DIR、环境内冲突行情三种情况；真实run_rust_rolling_backtest breadth_gate=True应使用指定输入，错误显式源必须报错、不能回退。增加追加未来数据不改变既定历史门禁或复用既有等价回归，保留Rust后端实际执行证据，不用mock替代所有正向验证。

先单独提交这两项（不要混入STOP02/03），跑四个原失败用例和相关source/accel回归，交codex预审。预审通过再最终完整门禁，记录输入、后端来源、skip原因与真实退出码。STOP01保持已审代码，不反复重改。各项最终合入仍须用户批准；生产部署另行报备。

6项skip仅见agy报告：3项种子/退役清理环境依赖、2项Node不可用、1项fresh release未编译；本轮未独立逐项复跑，不作为实际覆盖通过。
