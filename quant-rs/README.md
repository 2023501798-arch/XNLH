# quant-rs — Rust：交易所客户端、共用核心、告警、运维工具

2026-11-08 整理后工作区只留四个包。实盘引擎 `xnlh-real` 和回测相关的包只为突破策略服务，已归档到标签 `pre-restructure-20261108`；预测市场的执行器以后另写，放在这里。

| 包 | 做什么 |
|:---|:---|
| `crates/hl-client` | Hyperliquid 签名、下单、撤单、WebSocket、资产编号（含 xyz 这类第三方交易所） |
| `crates/quant-core` | 共用类型、记账、市场日历（由 `contracts/market-calendar.*` 生成） |
| `crates/telegram` | Telegram 发送 |
| `bins/xnlh-ops` | 两条命令：`notify`（Python 告警都经它发 Telegram）、`cancel-all`（紧急撤单，加 `--execute` 才真撤） |
| `vendor/hyperliquid_rust_sdk` | 官方 SDK 的固定副本 |
| `fixtures/` | 测试用的真实成交样本 |

## 命令

```bash
cargo test --workspace --offline
cargo build --release --offline -p xnlh-ops
```

服务器上的二进制只走 `quant/scripts/release_files.sh --ops` 发布，先合入 main。
