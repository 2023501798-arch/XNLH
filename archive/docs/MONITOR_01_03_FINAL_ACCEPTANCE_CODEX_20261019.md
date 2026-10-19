# MON01–03 最终限定验收（codex，2026-10-19）

## 结论与候选

验收通过，具备申请合入条件；未合主干，未部署。候选 `agy/T-FIX-20261019-MONITOR-01-03@83a74d6675e3511a37d8cbf30be0bce506eaa57f`；受测业务提交 `ec90225801e72fa8be75f5d6867e9d3a001e99b8`。两者之间只改报告及看板，业务源码/测试相同。相对 origin/main@bca404a 差分 3 文件、1339 新增 / 26 删除，其中 heartbeat.rs 新增1063/删除20，多数为正式测试。五条独有提交均为 agy 本单提交，未夹带 codex 审阅分支。

本轮审阅 8d68077 后完整 Rust 差分：仅把坏状态备份 copy 的错误打印并附加上下文，以及增加只读目录备份失败反例；未改变状态异常即失败、不走健康通知、不覆盖坏原件的行为。原子保存与合法链接支持沿用前轮已验实现；不改陈旧/冷却/连续失败阈值，不改交易引擎、风控或策略。

## 独立复核与原始收据

1. 候选源码定向执行：`TELEGRAM_BOT_TOKEN='' TELEGRAM_CHAT_ID='' XNLH_OPS_BIN=<候选release绝对路径> cargo test --manifest-path quant-rs/Cargo.toml -p xnlh-ops --bin xnlh-ops heartbeat::tests`，独立结果 9 passed / 77 filtered out、1.01s，退出0。备份失败诊断正式断言包含在其中。没有独立重跑86项全套Rust测试、完整pytest或全量门禁。
2. 实际读取 `scratch/code_check_receipt_monitor_01_03_final.json` 与原始完整日志：业务 SHA ec90225，13/13 PASS，直接捕获数字 proc_returncode=0，门禁耗时207.32s/外部单调207.44s；TESTS 419 passed / 11 skipped；PARITY_CONTRACT 2 passed / 20 deselected。
3. 本轮重新计算日志 SHA256，等于收据完整值 `2ff6b360cd05dea97ffc1bf3876d41b010ab0fac9fc8320ff39962a8e0339c3b`；旧失败日志重新计算为 `73c8fdc6dcda3b048906a7d62b91ecb849588072dfd7dfc4be3fe9626c4fc46c`，与保留的旧退出1收据相符。旧收据 log_path 为重命名前名字，不据此认为旧日志被覆盖。
4. 实际产物摘要与收据一致：xnlh-ops `d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062`；backtest-cli `9e8bc87ea21fc440332c4318fa9d1d7a1e63b781c4b06c8a128149dba9abe778`。产物位于 agy worktree 的 quant-rs/target/release。没有独立重建 release，不升级为L3环境复现证明。
5. `git diff --check origin/main..HEAD` 通过，两工作树未提交状态为空。全量数据来自 `/mnt/d/XNLH/scratch/fresh_data`；worktree另有本地宇宙库链接，不能称所有输入均为独立复制的私有数据。未以此证明原库不变性，未连接生产。

## 证据表述校准（不要求重复全套测试）

- 交付消息把带 `heartbeat::tests` 过滤的结果写作“86/86”不准确：本轮真实过滤结果为9通过、77排除。先前执行方报告86项全套通过与本轮独立9项要分开。
- 原始全量日志仅保存pytest汇总，未列出11项skip的逐项原因。报告“需外部生产凭据或既有skip”缺少足够依据，不作为已验证结论；这些11项保持未执行，不能称覆盖通过。本轮静态确认仓内存在缺Node、缺fresh release、缺行情/池快照及历史显式skip分支，但没有把它们推断成原运行的逐项清单。20项deselected亦未执行。不为补收据再跑完整pytest。
- 正式CLI测试仍可自动发现现存二进制，不能仅凭cargo test推断产物绑定；本轮指定带完整SHA的候选release进行验证。长期集成测试绑定方案保留为工程局限，不扩大本批。
- 前轮循环/悬空/合法链接、缺库/陈旧/未来、坏JSON/零字节九场景真实CLI各连续两次的证据位于 codex@1c9727c 的 `archive/docs/MONITOR_01_03_RECHECK_CODEX_20261019.md`；该轮产物16dc92b6，不冒称已在最终d614产物独立重跑全部场景。最终源码只补错误诊断，原链路保持，当前定向测试已覆盖合法/异常链接与新诊断。

## 合入及后续边界

可向用户一次报备上述 agy 分支、3文件1339+/26−与全量13/13/退出0；得到用户明确“合”后才允许主干快进。此验收文档不等于合入授权；不要求先合入codex审阅分支。

合入后更新任务状态并清理本单worktree。生产部署需另行准备清单和前基线、单独报备授权；本单仅xnlh-ops心跳实现变动，不由此要求重启交易引擎。Go消费者非空日志误标OK、恢复通知/独立看门狗、Q1/L3和自然事件观察等仍按原范围登记，不宣称监控所有失效模式已解决。
