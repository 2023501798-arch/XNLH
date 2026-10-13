# T-AUD-01 持仓保护修复记录

- 执行者：codex；本地分支 `codex/T-AUD-01-position-protection`。
- 分支基点：`0a292bae26dcf08235f8fe785426402eadb5fcfe`。
- 范围：审核发现 F07 / F08 / F11 / F12。其余 11 项不在本批实施范围。
- 当前生产版本证据：2026-10-13 11:41:05 UTC，运行及磁盘 SHA256 均为 `bfdbcd4839759edf95703d126f73ef819a0484fef71f84b9da8ad7c35767ae90`；本分支未合入或部署。

## 实现与回归

| 问题 | 修改 | 有效验证 |
|---|---|---|
| F07 止盈/外部触发单被视为本系统止损 | 核对标的、cloid、平仓方向、保护数量、触发方向及已有 0.1% 档位容差；不兼容时保留旧身份并补挂，补挂失败保留本地退出；换防只撤记录的旧 cloid | `test_taud01_take_profit_is_not_a_stop_loss`：外部 TP + 补 SL 失败后，价格越界必须请求 reduce-only 平仓；`test_taud01_owned_stop_matrix`：多空、保本、缺条件、错误归属/方向/数量等；原有有效 SL 正向测试继续通过 |
| F08 降级查询清空缓存 | 对账、小时入场尾刷新、拒单复查共用缓存更新规则：完整视图可替换，降级视图仅合并有效正持仓 | `test_taud01_degraded_entry_refresh_keeps_unknown_positions` 和 `test_taud01_partial_views_merge_and_complete_views_replace` |
| F11 同一循环超过五仓 | 账户持仓与未确认请求共计名额，每次已成交或不确定提交立即占用；明确拒绝/零成交释放；成交后刷新缓存并失效客户端旧缓存，加入新成交 DEX 查询范围 | `test_taud01_same_cycle_respects_max_positions_after_fills` 从已有四仓和两个真实突破信号验证只提交一个新入场；`test_taud01_unconfirmed_orders_reserve_slots_and_rejections_release_them` 覆盖等待、丢回执、无效数量、明确拒单及零成交，待确认请求下轮不重复提交 |
| F12 拒单后把降级空视图当已平 | reduce-only 拒单后检查持仓查询可信度；降级空视图不注销缓存、入场键或 SL 键 | `test_taud01_reduce_only_rejection_does_not_treat_degraded_empty_as_flat` |

四个原始回归在修复前为 0 passed / 4 failed。正式回归保存于 `quant-rs/bins/xnlh-real/src/position_protection_tests.rs`，仅由 `engine::tests` 的 cfg(test) 路径 include。测试用临时库文件名的 UUID 具有逐行 C-08 豁免说明，不参与真实订单幂等键。

## 验证记录

- 定向 Rust：`cargo test --manifest-path quant-rs/Cargo.toml -p xnlh-real -p hl-client --offline`，引擎 102、客户端单元 11、客户端接口 3 项通过。
- `cargo fmt --manifest-path quant-rs/Cargo.toml --all --check` 通过；include 文件另用 `rustfmt --edition 2021` 检查。
- `cargo clippy --manifest-path quant-rs/Cargo.toml -p xnlh-real -p hl-client --offline -- -D warnings` 通过。
- `python quant/scripts/rust_contract_audit.py`：实盘域 ERROR 0 / WARN 13；WARN 保留并人工查看，未改规则或新增生产代码豁免。
- 当前分支重新构建 `xnlh-ops` / `backtest-cli` release，用于全量门禁；不把共享缓存中既存旧二进制当成本分支证据。
- 全量门禁：11/13 PASS（554.23s）；`TESTS` 为 1 failed / 344 passed / 3 skipped，`GO` 失败。不具备合入条件。
- 两处失败已单独复现：`test_pipeline_baseline_parity` 第 43 行因 universe 指纹 `1144edec…` 不等于 `647a2185…` 失败（49.44s）；Go `TestRunReconcile_StructureValidation` 的真实 HL 请求超时（`context deadline exceeded`）。分别对应已登记 F06 / F05；本分支未改 Python / Go 测试或基准断言。
- 本分支新建 release 产物的信号对账 `RESULT: 0 discrepancies`；OPS 双端对账通过；集成检查 6 PASS / 0 FAIL。不能以这些定向证据替代全量门禁通过。

### 隔离输入

全量门禁读取独立物理复制库；复制前、复制后和源文件 SHA256 校验一致。原库不交给测试写入，不沿用 OMP 工作树的外部库链接。

| 输入 | SHA256 |
|---|---|
| alpha_os / 本地 hyperliquid_1h 物理源 | `439a49b6321c80db8941c794b66cba00e0146dc0c840fd797c511b056e3f37c5` |
| trading_log | `661fede5d8558b0c3d9e64471792e50d43e3fdd5b50a236ba951032273b2259b` |
| universe | `1144edec028341a0b01461b72fbadc699af5022f069c759133233482f612966d` |

已有快照回归要求 universe SHA `647a2185233dbd36694c80d2047e142ff4c6687764d3a00b2584f31f05d0a168`，与当前本地源不同。这是已登记 F06 的输入绑定问题；本批不会修改指纹或收益断言以制造通过。

## 人工复核与限制

- 保留原策略阈值、费用、reduce-only 下单和基于业务键的 cloid 派生。未修改 config / breaker / gate / 信号函数。
- 降级订单查询返回错误，不把部分 DEX 挂单列表升级为全账户确证；引擎查询错误时原有存活缓存策略保留。没有新增“每秒全 DEX 扫描”。
- 不确定入场名额只有正持仓观测可自动解除；没有新增订单状态轮询、超时自动释放或跨重启持久化。长期无确认可能阻止该标的再次入场，须单独核对，不能把它描述为成交终态已解决。
- 只按旧 cloid 清理意味着无本地身份的历史孤儿触发单不自动撤销；避免误撤人工 TP。未增加生产清场动作。
- 真正 HL 交易端未发单；客户端缓存失效与 DEX 加入逻辑经代码检查和构建验证，尚无真实交易验收。
- 核心 engine / hl-client diff 在合入前须单独批准；全量门禁失败时不请求合入。无生产二进制替换、重启、手动换池或门禁重置。

## 今日换池观察

T-OPS-46 既定前置取证优先，使用已批准的四逻辑源 online backup，源连接只读、业务查询仅在本地副本。11:41:05 UTC 的非数据库检查显示原 PID 2244459 / NRestarts 0，周二 12:15 UTC cron 在，门禁为 ON；这不等同于今日换池已经成功，也不构成恢复开仓的批准。

- 前置副本实际捕获于 11:46:54–11:47:00 UTC。首次压缩会话超时，保留已有快照后重新打包并续传；未重复取快照。压缩包 SHA256 为 `4959fe0a30c2ee75d18f82f5bc0bfb7586160a7eab52198b1134ac762a5273a5`，四库各自 SHA 与 manifest 全部吻合，账本 integrity_check 为 ok。
- 前置池 ARM / KIOXIA / NBIS / SKHYNIX / SNDK，各 20%；副本 last_rotation_date=2026-09-29。最新权益 11:46:24 UTC / 785.76031 / 0 持仓；峰值 805.651642，连亏 0、kill switch 0；Gate ON、needs_human=true。
- 前置账本检查窗口 10-12 11:46:54 至 10-13 11:46:24 UTC，2692 条权益记录，相邻最大间隔 35s，>90s 为 0；不推广至窗口外。
- 用户于本轮报告换股已完成。后续只读日志已见 SMSN / SOXL 晋级和 Done；12:45 UTC 体检出现 GME bar stale 405min，早于 13:00 UTC 整点加载。写池及整点加载后验收仍待副本与日志取证，不能仅凭 Done 盖章。
- 门禁继续单独验收，不主动恢复开仓；原四个本地数据源在修复验证前后 SHA 均未变化。
