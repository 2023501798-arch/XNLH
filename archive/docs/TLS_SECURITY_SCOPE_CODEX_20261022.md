# TLS安全补丁定向升级与旧依赖阻塞

- codex；记录：2026-10-22 06:31:10 UTC；基线：c9b7c7f5f7561696d60f25ac3d2a6b73cdfddb6e。
- 用户紧急工单：CVE-2026-111943，生产变更限定quant-rs/Cargo.lock。EF02实现按用户要求暂停，另一个工作树保留；源码SHA已确认未被本任务改动。
- 状态：**部分依赖升级已完成，安全审计未通过，不是可发布完成候选。** [完整原始审计及构建证据](TLS_SECURITY_SCOPE_CODEX_20261022.json)。

## 已执行的定向更新

| 包 | 原版本 | 新版本 |
|---|---|---|
| rustls | 0.23.43 | 0.23.46 |
| rustls-webpki | 0.103.15 | 0.103.16 |
| webpki-roots | 1.0.9 | 1.0.10 |

分别用cargo update的带原版本包选择器和--precise限定目标，未升级alpha。Cargo解析期间顺带重选了tempfile 3.27.0的getrandom依赖边（0.4.3→0.3.4），已恢复原tempfile依赖块；最终cargo check --locked --offline --workspace通过且没有改写lock。最终仅3包版本/校验和及引用这些版本的边变化，业务源码、Cargo.toml、策略参数零改动。

## 原清单遗漏的现役旧链

- rustls 0.21.12 → rustls-webpki 0.101.7。
- webpki-roots 0.25.4。
- cargo tree证实入边来自reqwest 0.11.27 / tokio-tungstenite 0.20.1，以及hyperliquid_rust_sdk 0.6.0、ethers 2.0.14相关组件；xnlh-real与xnlh-ops均在消费者树中。
- 原reqwest 0.12链与旧0.11链并存。只把新分支锁到修复版不可能让旧分支自动跳过不兼容semver边界。
- 官方索引未提供0.101或0.25分支对应补丁；0.26.11只重新导出1.x根，不能被0.25消费者直接替换。不能把不兼容版本强填进lock或忽略公告来制造清零。
- 上述证明的是依赖/启用特征与构建范围，不是当前服务器实时TLS后端选择或实际中间人攻击证据。旧SDK/native-tls/系统根链也要单独核实，不能由cargo audit代替运行后端取证。

## cargo audit直接结果

临时独立安装cargo-audit 0.22.2，以官方RustSec数据库固定提交4b587f00996ebe5c05a73eaef105ef241e876414进行前后审计。参数--no-fetch --no-yanked：固定本地公告快照，不另查yanked状态；没有--ignore，不过滤任何公告。JSON与数字退出码完整留存。

- 更新前：23个包/公告命中；本题六个公告ID共9个包/公告命中。
- 更新后：17个包/公告命中；目标仍4个命中，**退出码1**。其余命中原样保留，不把它们全部自动扩大为本批修复项。

| 尚未消除的目标公告 | 遗留包 |
|---|---|
| RUSTSEC-2026-0381 | webpki-roots 0.25.4 |
| RUSTSEC-2026-0382 | rustls-webpki 0.101.7 |
| RUSTSEC-2026-0346 | rustls 0.21.12 |
| RUSTSEC-2026-0349 | rustls 0.21.12 |

## 必要的事实修正

- [RUSTSEC-2026-0381](https://rustsec.org/advisories/RUSTSEC-2026-0381.html)说明1.0.10移除受影响根；0.26.11兼容层仍须实际解析到安全1.x根。
- [RUSTSEC-2026-0382](https://rustsec.org/advisories/RUSTSEC-2026-0382.html)修复稳定线为0.103.16，旧0.101.7不在修复范围。
- [RUSTSEC-2026-0347](https://rustsec.org/advisories/RUSTSEC-2026-0347.html)明确小于0.23.44不受该ECH缺陷影响，所以0.23.43并非命中全部四条rustls公告。
- 0.23.46还修复调试秘密输出、解压/KX与其他连接行为；不能将行为变化说成“仅证书校验收紧”。不改变本项目API不等于上游只有一种行为变化。
- [事件页](https://emudhra.we-have-a-problem.com/)及各上游公告用于交叉核对。没有仅凭帖子宣称当前生产已被攻击。

## 验证与尚未执行

- 精确版本/反向依赖树/官方公告/包索引/全工作区cargo check已实测。
- 尚未跑code_check.py --full、构建release或提出合入/PR：原安全验收“全树无旧版且六条清零”已被实际审计否定，先明确剩余依赖范围后再进行最终发布验证，不能用普通门禁绿色覆盖这个失败。
- 未连接生产、读生产库、部署、重启、改根存储或回滚。只改lock不会保护当前运行二进制；待完整候选通过后，仍须重新编译与独立批准发布。

## 下一步范围建议（未授权实施）

先核定并消除旧SDK/ethers/reqwest0.11/WebSocket链对旧Rustls/WebPKI根的需求，可能需要Cargo.toml及必要SDK/客户端适配，超出用户“仅Cargo.lock”限制。给出最小依赖方案与具体diff后实施，保留签名、订单/持仓语义、模型/阈值，禁止忽略告警、放宽证书校验或用兼容性不成立的强制版本替代。不能把一个顶层rustls依赖误当所有传递依赖的覆盖。

附带项分开记录：本地Go实测1.22.2、Python certifi 2026.7.22、WSL ca-certificates 20260601~24.04.1；这不是生产环境版本。Go工具链/重编、Python证书、生产系统CA及nginx适用性核查分别推进，未执行更新。生产系统包、重启、回滚仍须当次明确批准。

## 收尾

分支保存本次lock补丁、失败审计及后续边界；主干不变。EF02暂停实现不合入本分支。原始日志及收据留scratch/tls-security-20261022，独立临时构建工具与源码目录清理，审计器可复用的本地安装按JSON路径保留。
