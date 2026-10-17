# STOP02 Rust 返工复核及最终门禁衔接（codex；2026-10-17）

候选agy/T-FIX-20261017-STOP02-RS@fb17fc5，基点8c1aaca。限定业务代码预审通过：R1查询后读取降级且立即停止判断、R2缺/坏本地价格不再OwnedMatch、R3生产共用结果转换及缺trades表回归已落实。rust-reviewer独立静态复审同意，未见本轮新增业务阻塞。不是最终验收、合入或部署批准。

## 独立验证

codex独立detached worktree原样fb17fc5，使用现有cargo缓存、由候选源码编译，在quant-rs执行：

```bash
cargo test -p xnlh-ops --bin xnlh-ops
cargo clippy -p xnlh-ops --all-targets -- -D warnings
cargo fmt --check
```

顺序链退出0，81 passed / 0 failed / 0 ignored（2.10s），clippy无警告、fmt无差分。未重复workspace或项目全量门禁。原反例已由候选行为测试覆盖，正常价格97.0正对照保留。evaluate_reconcile_result由生产入口实际调用；此测试不升格为使用真实账户执行完整命令的证明。共享客户端源端szi吞错风险仍独立保留，未修复或实测生产。

## 材料校准，无需再次重做业务修复

报告声称“原始实测输出”的部分标题/[OK]仍不在实现中。最终门禁收尾改为实际捕获内容，或清楚改称示意并撤回原始实测声明。恢复测试在查询外手动清除标志，证明同broker手动复位后恢复，不能称查询内部清旧标志已测；按实际证据描述，不必为文案另改业务。

## 必要的旧门禁契约适配

codex检查quant/scripts/verify_ops_parity.py:171–183：check_reconcile_parity当前直接运行reconcile并要求exit0。这是旧版缺凭据也Ok的契约；新运维入口无账户地址即Err，继续沿用会迫使使用旧二进制或真实凭据。需要在本单内最小同步此测试消费者，不能把新失败语义回退为成功。

仅改该reconcile检查及必要定向回归。用实际候选二进制，无shell，子进程独立env清除HL_MASTER_ADDRESS/HL_ACCOUNT_ADDRESS/HL_WALLET_ADDRESS/WALLET_ADDRESS与私钥等交易凭据。heartbeat::load_dotenv检测TELEGRAM_BOT_TOKEN存在即不读文件：为该隔离子进程设无效本地占位值以阻止dotenv加载，并使用临时cwd；reconcile无账户应在构建客户端前退出，不请求外网或发送通知。断言非0、诊断明确缺账户、无正常对账PASS；exit0、错误原因不符、超时/启动失败都必须检查失败。不要将任意非0当通过，不改其他检查点。

此项验证名称和报告准确写“隔离CLI失败保护契约”，不称完整持仓保护运行时对账；正常/缺保护/未知的编排+finalizer行为由本轮81测试覆盖。不新增运行时mock开关、CLI选项或平台。不新增真实API调用，不复制交易查询器。

因本轮真正改了xnlh-ops源码，门禁前必须从本候选构建cargo build --release -p xnlh-ops --bin xnlh-ops，记录源码完整SHA与实际产物路径/SHA，并确认verify脚本选中该产物。不可继续借旧4b13d19b缓存二进制证明新命令。其余未改后端缓存沿用但明确边界。

## 交付停止条件

门禁适配完成先跑对应Python定向回归和真实本地二进制该项检查；通过后一次code_check.py --full。保持Rust业务代码fb17fc5不变，如新增业务改动须先回预审。使用scratch中Python subprocess.run包装器，原样新日志与独立returncode JSON、SHA、实际后端/数据来源、skip记录；不手改退出码。更正既有报告/看板、提交原分支推送交codex最终审阅。临时脚本随用随清；不开始源端修复、不合main、不连接生产、不部署。上述门禁脚本差分仍须codex最终审阅，不视为自审自合。
