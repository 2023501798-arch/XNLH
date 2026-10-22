# HL-client 离线HTTP回归初始化修复

- 代号：codex；记录：2026-10-22 05:07:46 UTC。
- 任务：T-VERIFY-20261021-HL-CLIENT-OFFLINE。用户明确“开始吧”，仅本地测试初始化修复；与已验SD-01、前次EF-01部署收据汇入统一后继候选，旧分支不重复合。
- 固定受测提交：22309791209b4bf10595498de4e744417865c3d8。全部新Rust差分位于client.rs的cfg(test)模块，生产前缀逐字节一致，Cargo.lock无改动。详尽原始输出、操作脚本及哈希见[同名JSON收据](HL_CLIENT_OFFLINE_FIX_CODEX_20261022.json)。

## 原因与最小修复

hyperliquid_rust_sdk 0.6.0的ExchangeClient::new即使获得Some(Meta)仍执行info.spot_meta()；现有fixture把业务HTTP指向本地，但在SDK初始化阶段访问testnet，导致禁网下8项既有用例在被测请求前失败。

仅测试helper直接构造SDK公开ExchangeClient字段，填空元数据/资产表；借InfoClient的公开HTTP传输对象完成构造，不引入SDK私有类型、依赖或生产注入接口。info与exchange的base_url均指向同一个临时回环端口。既有自定义info端点与解析/分页逻辑保持原样。

新增正式测试确认初始化零请求、两个SDK端点均为本地、初始元数据为空；随后通过真实SDK all_mids查询本地HTTP服务器，验证实际路由与结果。该helper不用于需要真实资产映射的发单测试，不把生产SDK元数据初始化宣布为已覆盖。

## 实证与审阅

- 旧源码：相同禁网执行器27 passed / 8 failed，真实退出101；失败日志保留，不改写。
- 修复后：禁网但开启loopback，36 passed / 0 failed / 0 ignored，退出0；包含原有8项HTTP分页/429/坏条目/有符号值用例及新增初始化回归。
- cargo fmt --check、cargo clippy --offline --locked -p hl-client -- -D warnings通过。clippy为包生产目标，不冒称全workspace/all-targets检查。
- codex自审：C01-C10涉及的生产失败传播、方向、cloid、参数、资金、告警路径没有改动。没有子Agent，不冒称独立审阅。
- 全量固定候选：proc_returncode=0，单调耗时161.088秒，日志SHA256 6fee84e9c89d45e4fb8264edc9c4af4d8b24c2ce5a9e24ca2471e1376630e543。输入主文件SHA前后未变；完整分项见下方与JSON。全量门禁不替代上述Rust测试二进制的独立禁网执行。
- 缓存后端及环境跳过边界沿原记录保留；Q1/L3、真实成交/通知观察不升级。

## 全量分项原始摘要

  [PASS] BLIND            ( 4.30s) — Total Return:        +14.55% | U-1 guard ON
  [PASS] DATA             ( 0.13s) — 核心 [('SNDK', 4584), ('SPCX', 3537)], universe 175 标的, hyperliquid_1h 212 标的 (最新 6.7 天前), 格式统一无重复
  [PASS] SYNTAX           ( 0.20s) — 146 files
  [PASS] F821             ( 0.09s) — all clean
  [PASS] PARAM_AUDIT      ( 0.92s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  [PASS] TESTS            (131.33s) — 467 passed, 6 skipped in 130.59s (0:02:10)
  [PASS] PARITY_CONTRACT  ( 1.11s) — 2 passed, 20 deselected in 0.81s
  [PASS] INTEGRATION      ( 1.83s) — RESULT: 6 PASS / 0 FAIL
  [PASS] RUST_PARITY      ( 1.96s) — RESULT: 0 discrepancies
  [PASS] RUST_CONTRACT    ( 0.41s) — 汇总: 实盘域 ERROR 0 / WARN 16   ｜   回测域记录 101 处（豁免）
  [PASS] OPS_PARITY       ( 1.51s) — 🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)
  [PASS] GO               (17.01s) — 静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)
  [PASS] DOCS_AUDIT       ( 0.00s) — README/依赖清单/环境模板 100% 同源无过时残留

## 交付边界

未合main，未连接生产/读生产库，未部署或重启。生产客户端行为本轮不变，无须因测试修复重发交易二进制。SD-01是否发布另按其实际Python消费者闭包报备；EF-02外部部分减仓、EF-03资金流口径、EF-04实际成本归集不在本批。

临时脚本全文已入JSON，收工删除一次性脚本并移除本轮worktree；原始失败/成功日志和直接收据保留在scratch/client-offline-20261022。
