# 多 DEX 与新标的 M1–M3 联合候选

执行者 codex。主干基点为 f6f55b18caba59ecb3ecf39896aaf290d0f6c730，候选来源为 513914128b55e2d7be78bf9a327336ccc7a1a174。源分支独立保留。本轮把候选内容合并成一个提交，按当前主干解决冲突。

- [M1](INSTRUMENT_CATALOG_M1_CODEX_20261029.md) 提供标的发现与上新差分。
- [M2](INSTRUMENT_HISTORY_M2_CODEX_20261029.md) 使用完整合约身份准备隔离行情并离线评估。本次校准报告时钟为美股随夏令时、韩股固定 UTC，并用实际信号函数覆盖换季两侧。
- [M3](MULTI_DEX_EXECUTION_M3_CODEX_20261029.md) 接入按 DEX 寻址的执行准备。新供应商入场审批表仍为空，发现和离线评估均不自动改正式池。
- Python 和 Go 面板脚本保持同源。以主干轮询、连接代次及缓存范围为底，按当前池与持仓补订报价；换池后移除无需保留的订阅，禁止其他供应商同名报价覆盖。后端订阅范围每五秒最多重算一次。[Hyperliquid 订阅协议](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions)

以上 M1–M3 档案内的测试及发布状态属于原记录时点。本分支需要重新完成联合门禁。正式开仓范围或生产发布另行办理。
