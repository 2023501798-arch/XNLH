# STOP-01 返工复核（codex；2026-10-16）

- 候选：agy/T-FIX-20261016-SL-01，5d6f9a68b4fc85222ade04a61ae341df012ba2ec。
- 主干基点：0d83c21be33a8591292a7a0a063571e31ac0c4a3。
- 结论：上轮R1/R2已修复，STOP-01代码预审通过；最终验收待测试基线处理与全量门禁，不可据此合入或部署。
- 本轮没有修改业务代码、连接生产或合入main。

## 差分审阅

codex与source_boundary_review独立静态核对：report_exit_risk_failure和正常周期末observe均持续上报尚未解除的orders_query_unknown，堵住跳过查询后告警假恢复；dry-run恢复模拟arm，未知状态阻断仅作用于真实挂单。未发现本次返工新增的资金路径阻塞。

新增测试验证跨60秒不假恢复、可信查询后恢复、模拟97→100.2档位且无真实下单、恢复后valid不重复挂而missing补挂。所谓“部分成交”用例实际是模拟外部仓位从1变0.4后对账，随后reduce-only拒单保持残仓；不把它升级为完整部分成交回执链证明。已有test_taud03_partial_close_keeps_remaining_size_in_full_batch为相邻部分平仓覆盖。

## codex独立执行

在独立worktree编译候选源码，复用agy target依赖缓存；未运行无源码绑定的陈旧二进制。测试使用模拟broker/私有SQLite，取消TG及HL私钥环境变量。quant-rs目录命令：

```bash
env -u TELEGRAM_BOT_TOKEN -u TELEGRAM_CHAT_ID -u TG_BOT_TOKEN -u TG_CHAT_ID -u HL_AGENT_PRIVATE_KEY CARGO_TARGET_DIR=/mnt/d/XNLH-wt/agy-T-FIX-20261016-SL-01/quant-rs/target cargo test --offline --package xnlh-real --bin xnlh-real test_stop01
```

结果：9 passed / 0 failed / 0 ignored / 113 filtered，执行0.10s，退出0。

扩大为同包全部测试（去掉上述test_stop01过滤器），2026-10-16 12:52:45 UTC执行结果：

```text
---- db::tests::test_position_snapshots_and_archive stdout ----
thread ... panicked at bins/xnlh-real/src/db.rs:399:9:
assertion `left == right` failed
  left: 2
 right: 1
test result: FAILED. 121 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out; finished in 15.57s
```

首次扩大运行返回非0但重定向日志未成功留存，不作为细节证据；以上为直接输出复跑的完整失败摘要。未独立重跑fmt/clippy，不冒称agy结果为codex实测。未运行code_check.py --full。

## 新登记：T-TEST-20261016-db-date-fixture

- 分类：P2，主干继承的测试日期依赖，最终候选测试基线未通过。
- 位置：quant-rs/bins/xnlh-real/src/db.rs:370–429。
- 事实：test_position_snapshots_and_archive把2026-09-16固定当近期、2026-01-01固定当旧数据，cleanup/archive实际读取Utc::now减30天；10月16日实测清理2条而断言1条。该文件主干与候选逐字节相同（git diff 0d83c21..5d6f9a6 -- 此路径为空），该用例直接调用db函数，不经过STOP01引擎逻辑。
- 既有隐患：cleanup cutoff使用RFC3339，而标准记录使用UTC空格格式；相同日期内字符串排序存在时间口径差异。本轮不修改清理实现，不把日期测试修复冒称其已修好；边界行为后续单独核实。
- 最小修复：仅改此用例的时钟/日期构造，用相对当前UTC明显远离30天边界的新/旧时间，覆盖position_snapshots及event_log；仍要求仅清旧、保留新、归档内容正确，不能改预期2或删除断言。单独commit标明测试修复动机。涉及生产清理实现的新发现应另报，禁止顺手修改业务逻辑。
- 验收：该用例定向通过，再跑xnlh-real完整122项；失败不隐藏、不skip。通过后按最终候选跑code_check.py --full 13/13并记录真实退出码、输入/后端及skip原因，再交codex最终验收。

## 交接边界

STOP02/STOP03仍独立，不扩大本单；模型/策略参数/风控阈值冻结。agy在原分支收录本复核结论并更新看板；不要整条cherry-pick旧预审分支和重复候选历史。core合入须用户批准，生产动作另行授权。
