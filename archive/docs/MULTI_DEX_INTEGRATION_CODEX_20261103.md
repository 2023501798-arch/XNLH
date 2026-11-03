# 多 DEX 与新标的 M1–M3 联合候选

执行者 codex。主干基点为 f6f55b18caba59ecb3ecf39896aaf290d0f6c730，候选来源为 513914128b55e2d7be78bf9a327336ccc7a1a174。源分支独立保留。本轮把候选内容合并成一个提交，按当前主干解决冲突。

- [M1](INSTRUMENT_CATALOG_M1_CODEX_20261029.md) 提供标的发现与上新差分。
- [M2](INSTRUMENT_HISTORY_M2_CODEX_20261029.md) 使用完整合约身份准备隔离行情并离线评估。本次校准报告时钟为美股随夏令时、韩股固定 UTC，并用实际信号函数覆盖换季两侧。
- [M3](MULTI_DEX_EXECUTION_M3_CODEX_20261029.md) 接入按 DEX 寻址的执行准备。新供应商入场审批表仍为空，发现和离线评估均不自动改正式池。
- Python 和 Go 面板脚本保持同源。以主干轮询、连接代次及缓存范围为底，按当前池与持仓补订报价；换池后移除无需保留的订阅，禁止其他供应商同名报价覆盖。后端订阅范围每五秒最多重算一次。[Hyperliquid 订阅协议](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions)

以上 M1–M3 档案内的测试及发布状态属于原记录时点。下方记录本分支的联合门禁。正式开仓范围或生产发布另行办理。

## 本轮验证

- 受测提交 aecc762eed7c3157ba570f348d3e30c0f759491b。全量 13/13，直接退出 0，门禁 183.52 秒；Python 907 通过、6 跳过、4 条 NumPy 警告。原始 [收据](multi-dex-integration-20261103/receipt.json)、[输出](multi-dex-integration-20261103/output.log)与[事件](multi-dex-integration-20261103/events.jsonl)按原样保留。
- Rust 本地构建 real、ops、backtest-cli。后续受测提交仅修正 Rust 测试样例时点，release 业务源与构建时一致。hl-client、xnlh-real、xnlh-ops 合计 543 项通过；覆盖真实引擎接本地 HTTP 的四家路由、部分成交、止损、重启和同底层去重。全仓 rustfmt 检查仍报告主干未改动的 signal-builder 格式差异，本批两个 Rust 包的格式检查通过。
- 首轮 DATA 因独立工作树缺少旧检查器所需的固定路径选股库而异常退出。第二轮使用已留存的本地副本，未改门禁。首轮 Rust 的两组 M3 样例被新闭合 K 线保护拦截，更新样例后保留原断言并通过；账户采集器用例首次失败，单项和全量复跑均通过，未改该用例。
- 未连接生产或验证真实供应商成交。当前检查只覆盖本地数据、模拟响应和发布门禁。
