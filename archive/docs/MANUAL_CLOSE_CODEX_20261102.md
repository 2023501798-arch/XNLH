# 手动平仓恢复入账 — codex / 2026-11-02

## 问题和修复范围

用户要求“手动平仓 这个 也算进去吧”。KORU 已人工平仓，但保存的止损单状态为 reduceOnlyCanceled；旧解析器返回 Unknown，阻断后续真实成交生命周期核验，生产 trades 仍为28笔。

仅修改 hl-client 的订单状态解析生产代码；engine.rs、breaker.rs、模型公式、风险阈值及资金写入政策均不变。显式识别交易所公布的10个撤销终态，不根据任意 Canceled 后缀猜测状态。ReduceOnly 撤销只证明订单终止，保留响应数量和已核验成交各自事实；不再把撤销订单 origSz-sz 当作已成交数量。Entry 撤销的数量一致性校验、Filled 完整成交要求及身份/方向/数值检查保留；reduceOnlyCanceled 不得描述 Entry。

官方状态定义：https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint#query-order-status-by-oid-or-cloid

解析 Cancelled 后，既有引擎继续核验真实开平仓流水、数量平衡、开仓均价、时序、重复成交与归属，完成后复用原有 SQLite 事务入账。撤单本身不产生交易。

## 真实 KORU 输入与口径

- 本轮仅从已有授权的本地副本读取 pending 与公开账户地址；公开免签 info 请求保存原始状态和成交响应，时间/请求/HTTP状态/摘要在相邻 receipt 文件。未连接生产服务器或改原库。
- 实际开仓25.5，均价11.918；人工平仓13.2+12.3，均价11.944；原止损未成交。真实退出时间2026-11-02 05:51:54 UTC。
- 按既有固定费率入 trades：fee_total=0.052329366，net=0.610670634；保留现行即时连亏口径。
- 交易所真实开平手续费0.174399，gross=0.663，真实费用后为0.488601；网页手动单实际费用高于API固定估值。本修复不把固定费率净额冒称实际净额，不切换迟到费用的风险政策，不再扣账户余额。
- 资金费不在本修复归属范围。无直接生产补账，无手工 SQL 插入。

## 验证

1. 原实现反向失败：3项客户端与2项引擎回归失败；含真实原始HTTP响应重放，原因见 parser-before.log.txt / engine-before.log.txt。
2. 客户端定向：10撤销状态×多空×两类剩余数量；部分真实成交只保留实量；未知状态、错误用途、不完整 Filled 不放行；本地HTTP mock真实 get_my_trades 和 query_order_by_cloid解析实际wire，输出与归档标准化成交一致。
3. 引擎定向：多空×盈亏×两种撤单数量；配置费率、真实退出时间、连续亏损、重启幂等、无下单、无二次扣余额。补充撤销但无成交、仅部分成交及查询报错时保留pending/风险、不造账。
4. 既有授权 after.db 的隔离复制重放：28→29笔，exit11.944、net0.610670634、fee0.052329366；重启仍29笔。原始下载副本摘要与前次发布收据一致：de2ff44f898e647ccdf75ea0439b77f1398c411e591424176964793c1c5f4ba7。真实源副本未改；测试只写独立临时数据库并清理。
5. 受影响包 cargo test --locked -p hl-client -p xnlh-real：63+3+341通过；Clippy两包 -D warnings通过；契约审计实盘 ERROR0/WARN35。未扩大修改历史格式或测试风格。
6. 新候选 d1cca80b4992947e39168c2b1797ed085048bc8a 重建 real/ops/backtest release 后，完整门禁13/13 PASS；子进程数字退出码0，内部103.45s，捕获总耗时108.18s；Python798通过/5跳过。开始/结束同一干净commit。日志及收据在 manual-close-20261102/full-gate-*，构建产物和私有输入摘要在 build-manifest.json。未复用旧门禁。
7. 代码自审确认 ReduceOnly 查询在生产仅由外部平仓核验消费；识别撤销只打开真实流水核查路径，不绕过入账证明。格式比较：client.rs无格式差异，既有测试include文件21项差异与旧版本相同；未顺手修旧格式。详见 bounded-review.json / format-comparison.json。

## 分支与边界

codex/T-FIX-20261102-manual-close 基于 origin/main@24dcfbc，继承同作者尚未合入的两份发布记录 cec848b/964496e（纯文档），随后追加本修复。没有 agy 业务代码。

本轮未合主干、未发布、未停启生产、未撤单/下单、未读凭据、未启用子代理。生产KORU仍未决；上线后才由真实引擎自动重试入账。面板时窗文件仍是先前已合未发布项，不能称本次已上线。
