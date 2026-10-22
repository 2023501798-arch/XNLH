# TLS依赖扩围实施与验收（codex，2026-10-22）

## 授权与范围

用户明确“允许扩大”，授权依赖声明与必要SDK/客户端兼容。前序精确三包不足的失败证据见 [前阶段报告](TLS_SECURITY_SCOPE_CODEX_20261022.md)。EF02继续暂停，未混入其未完成代码。原始基线 main c9b7c7f，记录时间 2026-10-22 06:50:42 UTC，不冒充用户授权消息时刻。

## 最小补丁及维护

- 使用 crates.io 已发布 hyperliquid_rust_sdk 0.6.0 的本地可追溯副本，位于 quant-rs/vendor/hyperliquid_rust_sdk；不是另换上游当前已迁移Alloy签名体系的master。保留MIT许可证，SOURCE.json列出原包SHA、上游VCS及逐文件前后SHA；[完整补丁](TLS_SDK_PATCH_CODEX_20261022.diff) 可直接复核。
- 去除 ethers 总包带入但本客户端未使用的 providers/middleware/etherscan 等网络组件，保留完全同版2.0.14的 ethers-core、ethers-signers、contract-derive，以SDK私有兼容导入保持原类型和算法。SDK原签名、订单序列化和动作哈希源文件逐字节未变；8项原黄金向量通过，包括主/测试网签名、订单/止损哈希。
- SDK及实际客户端统一 reqwest 0.12；WebSocket统一tokio-tungstenite0.28。仅必要Text的String→Utf8Bytes转换；超时值、请求/交易/持仓逻辑不变。所有这些HTTP/WS客户端显式禁用默认native-tls，采用rustls内置根；没有以系统CA替代补丁。
- SDK库源码完整保留，仅省略不被本项目调用的上游src/bin示例，autobins=false；没有复制SDK自己的锁文件或历史工程文件。新增28个库源码文件中仅lib.rs、proxy_digest.rs、ws_manager.rs有上述补丁，SOURCE.json与diff可核验；上游公开固定测试向量为测试材料。
- 锁定rustls0.23.46 / rustls-webpki0.103.16 / webpki-roots1.0.10。另有webpki-roots0.26.11兼容包装，仅重导出同一1.0.10内容；因此并非包版本号只有一个，但不含旧0.25.4根存储。官方0381明确其不受影响。未修改全量门禁或安全审计规则。
- 后续更新SDK必须保留来源、重放补丁，并重跑签名黄金向量、客户端离线回归及TLS树核查；本地副本现在由仓库负责维护，不能仅cargo update SDK就声称同步上游。

## 实测结果与边界

- Cargo依赖树只有rustls0.23.46、webpki0.103.16，reqwest0.11、rustls0.21、webpki0.101、roots0.25及native-tls/openssl均已移除。
- 官方RustSec固定数据库，cargo audit --no-fetch --no-yanked --json 未设置ignore：本工单六条目标公告0命中；完整审计仍退出1，剩余5条，不声称全仓安全清零。
- 剩余为PyO3 0.22.6（2025-0020、2026-0177），以及锁文件quinn-proto0.11.17（2026-0340、0338、0343）。默认workspace cargo tree -i quinn-proto无激活依赖；这不等于锁文件不存在或未来启用HTTP3无需修。PyO3为实际研究扩展路径，需后续独立兼容升级；本批不跳过、不隐藏。
- 禁网且启用本地loopback实际执行：SDK黄金向量8通过、客户端36通过、客户端强类型3通过、real引擎220通过。首次客户端27通过/9失败由继承宿主代理造成；删除隔离进程的代理变量后同一二进制36通过，不修改断言、不允许外网。
- cargo fmt --all -- --check、clippy -p hl-client -p xnlh-real -p xnlh-ops -- -D warnings与契约审计通过。第三方副本被既有契约脚本计入非live域，增加的INFO不能被解释为业务契约验收；SDK单独执行黄金向量和源码补丁审查。本轮codex自审，不声称独立审阅。
- real、ops、backtest-cli均已用新锁重新release编译成功。实际门禁后端将采用本批新产物，逐项SHA见JSON；尚未连接生产或Hyperliquid，TLS在线REST/WS与自然完整交易周期留给后续授权部署验收。
- 全量13项门禁：固定业务候选261ed07，13/13 PASS；138.422s，子进程直接退出0，468 passed/5 skipped。跳过项不计为完成；本批新release后端参与对账，源数据库主文件SHA前后一致。原始日志SHA为6c7d5c13cc472e4476e08b66dc25608c3190eca6638f2204ac19f890d4efa650。

## 发布与其他生态

未合入main、未部署/重启/回滚、未读生产库、未操作服务器或凭据。安全修复只有新二进制获得批准并上线后才作用于生产。Go工具链、Python certifi、系统ca-certificates与nginx是原工单独立附带项，本轮未修改；不把Rust候选当作它们已修复。下一步按本地门禁→用户确认核心客户端合入→部署前基线/产物报备→用户授权部署推进。

## 最终交付收据

业务来源 261ed07c73002b3630cbeff460abee8913509b73；全量运行前后工作树干净，后续仅追加文档证据。real/ops新二进制仅在本地留存，--help禁网冒烟退出0，不冒称REST/WS在线验证。完整audit仍退出1与13/13业务门禁并列记录；不能用门禁覆盖安全欠账。相同根内容兼容包装、SDK后续维护责任、线上验证和其他生态升级均保留边界。原始日志、JSON、源码清单及可复现门禁包装器归档于同名JSON。EF02两份未完成业务文件SHA复核未变。
