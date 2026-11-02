# SDK nonce 拒单修复 · codex · 2026-11-02

状态：本地修复候选，未合入/部署；发布验收尚未完成。分支 `codex/T-FIX-20261102-sdk-nonce`，基于当时最新origin/main `1b78581`。用户要求不补单，仅修复问题；本轮没有重放信号、手工下单、撤单、平仓、重启或读取生产库/凭据。

## 事故与原因

2026-11-02 04:00:02 UTC，KORU做多25.8请求被明确拒绝：`Invalid nonce: nonce too low 1793388506457 < 1793419322415`。
发送值对应10-30 19:28:26.457 UTC。服务器UTC/NTP同步，运行/磁盘real摘要均为 `f288a940c2136f6b49a4da1a72ecf992911d0e93264bfe57401c8e2a0d403b56`。

vendored SDK的helpers.rs先fetch_add取得旧值，检测落后五分钟后fetch_max追当前时间，最后仍返回旧值。ExchangeClient.order/bulk_order用该返回值哈希、签名和发送，因此追时只对后续调用起作用。

05:00:03 UTC，引擎新一轮评估成交KORU 25.5 @ 11.9180；05:00:04记录交易所止损trigger11.5605、qty25.5。这是日志中的新周期自动订单，不是本轮人工补单。整个过程中生产引擎保持原进程，未被本轮停止。

[选择性原始日志与版本/时钟证据](sdk-nonce-20261102/incident.json)。日志中的仓位/金额不当作独立数据库或交易所实时对账。

## 最小修复

- helpers.rs：公共nonce入口调用CAS原子分配，实际返回并保留 `max(当前UTC毫秒, 上次分配值+1)`，不再返回追时前的旧值。同毫秒/并发唯一，时钟回拨不倒退；原子仅负责分配，不为订单负载做跨线程发布，故使用Relaxed。
- counter从0初始化，首次由实际调用时钟决定；不在加载SDK时冻结签名时间。
- errors.rs：增加NonceExhausted，计数器溢出不绕回、不重复、不panic发单。
- exchange_client.rs：15处内部nonce调用统一传播错误，在哈希/签名/HTTP之前返回失败。公开下单方法签名保持，不增加自动重试，不重发已有cloid。
- SOURCE.json：保留上游版本与原始摘要，仅更新三个被改源码的补丁摘要并登记本地补丁。

没有改业务engine/client/config/gate/breaker、订单方向/数量/价格/cloid、止损状态机、信号与时窗，也没有新增依赖或修改Cargo.lock。

## 验证与失败边界

1. 将原fetch_add后追时算法抽出为可注入计数器夹具，六条测试失败；CAS修复后六条通过。真实SDK新增七条测试：两天闲置首个调用、短间隔、同毫秒、时钟回拨、8线程1024次唯一、溢出拒绝及真实next_nonce入口。不是用模拟HTTP代替原子算法。
2. `cargo test --offline -p hyperliquid_rust_sdk --lib`：15项通过，含原签名/订单hash测试及七条新增nonce测试。
3. 扩大到SDK+hl-client+xnlh-real：SDK15、hl-client60+3通过；real为334通过/1失败。失败为既有 `collector_real_worker_busy_db_retains_batch_and_stops_network_until_release`，在account_collector.rs:816预期HTTP计数2，实测1。
4. 同一独立工作树临时恢复HEAD的三个原SDK文件，运行该单项；原版和修复版均失败在同一断言。随后finally恢复候选文件，未改测试断言、采集器或其配置。该证据说明失败原版已可复现，不证明生产采集器故障原因或环境抖动原因已查清。
5. `cargo check --offline --workspace`、`cargo clippy --offline --workspace -- -D warnings`通过；修改的SDK源码rustfmt检查通过。
6. `cargo fmt --all --check`未通过：三个差分位置均在未改动的signal-builder/src/lib.rs（351、864、955）；这些源码与HEAD逐字节相同，没有为求绿格式化模型。
7. 独立构建缓存 `/home/man_shan_ji/.cargo_target_cache/xnlh-sdk-nonce-20261102`；未覆盖既有采用二进制/构建缓存，未构建发布或上传产物。完整13道发布门禁尚未运行，不能把局部修复写成可直接合入/部署。

[原子测试旧/新](sdk-nonce-20261102/allocator-before.json) / [修复后](sdk-nonce-20261102/allocator-after.json) · [调用方回归收据](sdk-nonce-20261102/rust-checks.json) · [原版/修复版对照](sdk-nonce-20261102/collector-diag.json) · [工作区静态检查](sdk-nonce-20261102/rust-static-checks.json)。原始输出压缩件和采集脚本随同目录保留，失败未被覆盖。

## 自查与交付条件

代码未增加订单重试，不自动取消已有保护；分配失败在签名前传播，现有未知订单保守处理不变。新增错误不改变Rust风控参数或持久化键。本轮未启用子代理，只有实现者自查，不冒称独立审阅。

nonce本地修复完成；关联采集测试与工作区格式失败按原版事实登记，不扩改无关代码、不放宽断言。合入前仍需完成规定的发布验收并取得核心路径确认；本轮无合入/部署批准。后续若获准发布，当前有仓事实必须重新核对，不能沿用早前零仓基线。
