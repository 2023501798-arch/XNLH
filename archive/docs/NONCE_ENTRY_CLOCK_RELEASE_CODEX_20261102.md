# nonce、触发身份与时窗联合发布（codex，2026-11-02）

状态：用户已明确授权“合入 部署 跟着上一项修复一起”。两项联合验证通过，已快进合入主干ef9080e；尚未写入生产。数据库副本须本批单独批准，实际替换仍须报备完整财务前基线后确认执行。

## 来源与授权

- 联合分支：`codex/T-REL-20261102-nonce-entry-clock`。
- 本轮最新远程基点：`1b78581ceff64bf6533327ca3c39befaec5b9373`。
- 原 nonce 候选 `a81e6a0`、时窗/入场候选 `482aef8`，已归集到业务源码 `8b434e9a9e5cae9684a0c061b26e6ae6530fce61`。只解决TASK_BOARD冲突并保留两项；纠正nonce旧板中对已上线前端仍写待合的状态，没有新增业务修复。
- 授权人：user；授权依据为本轮原聊天指令。报告和机器收据时间使用UTC；不虚构用户消息的精确UTC时刻。
- 新nonce当次即返回已保留的当前序号，不加自动重试；新开仓仅消费原始突破且刚闭合的小时。原信号构建公式、持仓退出、未决单消歧与保护规则保留。

## 联合验证

- 同一联合源码运行 SDK 15、hl-client 60+3、信号构建14、引擎338，共430项Rust测试，全部通过。
- 重新编译 release：`xnlh-real`、`xnlh-ops`、`backtest-cli`，后两件只作为本次真实门禁后端，不发布到生产。
- 本地已有行情截止10-25，超过原数据门禁7天要求。通过现有 `refresh_stock_perp(db_path=私有副本, listed=副本全量标的)` 从HL公开candleSnapshot更新212标的，返回失败列表为空；没有连接生产库或改原库/基准/日期。私有alpha/hyper沿用原本同一物理库的别名关系，封存基准另复制并设只读。
- 完整命令 `python quant/scripts/code_check.py --full`：**13/13 PASS，直接子进程退出0，总耗时115.07s**。TESTS 798 passed / 5 skipped；RUST_PARITY 0 discrepancies；OPS_PARITY 100% Match；BLIND +14.55%、U-1 guard ON。收益只属于该既有门禁输入与范围，不代表生产收益预测。
- 收据的受测前后源码均为8b434e9、工作树干净；本报告只补档，不改受测业务源码。
- 原单项候选报告中的全目标clippy/历史fmt边界仍按原记录保留；本轮没有放宽断言、修改门禁或用旧结果替代本次联合结果。内部5项pytest跳过不升格为全部能力验证。

[原始收据](nonce-entry-clock-release-20261102/receipt.json) · [构建/包摘要](nonce-entry-clock-release-20261102/release-manifest.json) · [输入指纹](nonce-entry-clock-release-20261102/input-manifest.json)。日志与运行入口一并保留。

## 三件定点发布计划

| 目标 | 新SHA256 | 原件SHA256（07:25:16 UTC只读取证） |
|---|---|---|
| `/opt/xnlh/bin/xnlh-real` | `6cfdbae3cae1289506c6574a1d23ad4773abf935e9a00ab8dd5a1e65d553e189` | `f288a940c2136f6b49a4da1a72ecf992911d0e93264bfe57401c8e2a0d403b56` |
| `/opt/xnlh/quant/dashboard/static/js/panel.js` | `60bc1d5aca5133c1a024f27399698e210121cd3c36e0928615875204f6e6f888` | `9fbae3aa1fefb859fc8dd98e3eefd977d193cd542c0238241835c9306c5697fc` |
| `/opt/xnlh/quant/dashboard/templates/terminal_v6.html` | `6bda85ff87798da3ef49ef3e3090daeab5d5628f301a4aa7f01a8f954489f755` | `8d06b5a5349f69158d5127e24eaf839e0c853fb3899f6eb2afa3107208cdaba2` |

发布包：`release.tar.gz`（SHA256 `7fb0ec4c78a6d5035c0406729abd35e1f239cb78a9f14f73e3a39797999b6fd4`），内层tar SHA256 `dfd564ca2341410a04353e71ebfac957f0d3e04640cba392305bd6e53e529d85`；严格三普通文件，无软硬链接。

1. 获本批单独读库同意后，仅以只读源连接取trading_log.db的.backup；gzip/scp两层摘要复核，本地只读核对峰值、熔断、连亏、权益/本金、完整持仓批次、Gate与在途/外部平仓/费用侧账状态。记录07:25服务检查只是旧件锚点，不能冒充财务前基线。
2. 完整报备来源、干净源码、发布物摘要、财务基线与具体回退命令，用户确认执行后上传本包、两层摘要和成员复核、备份旧三件，同目录stage。
3. 仅停启 `xnlh-real` 与 `xnlh-dashboard`；停止前再次硬断言运行/磁盘与面板旧SHA。确认real inactive、MainPID=0和无残留后，同目录原子替换三件；不动采集器、cron、配置、数据库内容、Go运维二进制或Gate。
4. 启动后核运行/proc与磁盘新SHA、服务节拍、REST/WS/行情与TLS错误、面板401与新静态件；前后副本对照，不把自然采集时间和新心跳误认资金漂移。精确清理本批远端临时目录，保留旧件回退。失败保留现场，不自动撤单/回滚。
5. 拟用回退目录 `/opt/xnlh/backup/deploy-nonce-entry-clock-8b434e9/`，分别保留三件旧文件和SHA清单。若后续获单独回滚同意，停对应服务，把核对旧SHA的备份复制到目标同目录stage，再原子rename并启动验证。实际完整命令在财务基线齐备时一起报备；本目录尚未在生产创建。

## 已知未决事实

07:25只读核查：real PID2994416、dashboard PID3059329、collector PID2976573，均active/running、NRestarts0；real运行/磁盘旧SHA一致。最近心跳0仓、权益约762.74，但不是数据库财务验收。

KORU手动平仓后日志仍反复提示 `reduceOnlyCanceled` 状态未识别且没有更新trade/streak。该问题未包含在用户此次明确要求合并的nonce与入场/面板时窗两项中；本批不清除其记录、不伪造已平账。部署前后须保留同一未决身份，不声称“所有交易问题已修好”。

本轮不启用子代理、不读取凭据、不手动补单，不把用户批准合入/部署扩大成未明示的生产读库或自动回滚权。
