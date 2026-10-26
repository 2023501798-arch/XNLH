# 目录职责定点发布（codex；2026-10-26）

## 固定来源与授权

user明确“合入 部署”。c10077f08751ba5c4ea9d67eda10229064c9b591已快进远程主干；固定94ab8b0业务与测试全量13/13、578通过/5既有跳过及独立只读审阅通过，后续仅文档收据。
本批准备载荷时git diff c10077f为空；只发布quant/trading/__init__.py一件，停启xnlh-dashboard与xnlh-market-collector。两者均导入此公共包，新进程加载新初始化文件；Rust real/ops与其它源码/配置/服务均守卫不变，不连接生产数据库或读取凭据。

## 实际前基线与部署判断

09:46:53 UTC三服务active/NRestarts0：real2855416、dashboard2895539/worker2895541、collector1755712；real运行/磁盘ad5ec661。
09:46:33日志心跳785.76/0仓，仅为日志观察，不代表完整资金风控或交易所核查。
旧init SHA81b8b71de7eab498f25d04a322294cc219e9943117b0c07746989e34a17deaf8（446字节），新件SHA102dff08ba6bae16e3fbffcc4e510bbe4cdc772af960cecca70551aec82ad455（580字节）。

现场momentum_selector存在，SHA48610aa9…与仓内71c4c7c5…不同，实际仅CRLF/LF差异；归一化逐字节及AST一致已经独立审阅，不改选股算法，也不为统一换行重写现场文件。
registry.py逐字节同源。十六参考模块不上传，不搬迁/删除生产旧代码；默认生产清单已在主干排除这些模块。

## 包、备份与回退

gzip+scp，严格普通成员manifest+单件init；双层包摘要、旧源/服务、备份及同目录stage逐项验证。
备份/manifest/受守卫rollback.py：/opt/xnlh/backup/directory-c10077f-20261026。
回滚命令：sudo -n python3 -B /opt/xnlh/backup/directory-c10077f-20261026/rollback.py。
仅恢复旧init并停启这两个Python服务；实际回滚另获授权，失败保留现场，不自动回滚。
本地实际activation主体验证只停启两Python服务、real状态保持；真实restore函数验证新/旧都可恢复、第三种SHA停服前拒绝。一个已授权只读审阅者静态检查助手，无阻塞。
后检除active/PID外，另核collector持续运行、NRestarts及发布后日志，不以进程启动替代数据采集验收。

## 本地Go工具

c10077f候选已从quant-go模块目录构建，沿用本地既有Go1.22.2工具链，未升级依赖或工具链。
在禁外网/空HOME/屏蔽dotenv的独立发布目录执行真实deploy --dry-run，退出0，清单包含momentum_selector、排除reference和冻结engine，私有数据库目录未创建文件。
该命令仅预览；其打印的通用部署/重启描述没有执行，生产仍走本批一文件助手。
二进制留存在本地本批交付目录；主工作树当前为agy候选，不覆盖其bin，不上传云端Go/Rust二进制。

实际执行收据随后补记，当前记录为前检。

## 实际执行、异常与前向续行

- 09:59:56 UTC暂存完成，双层包/单件载荷/原件/备份/stage摘要均通过；发布物仅init，原momentum文件未改。
- 首次停服期间，collector在10:00:44记录SIGTERM和准备flush，但未在原unit的90秒TimeoutStopSec内退出；systemd结束它，Result=timeout/ExecMainStatus=9。dashboard已inactive/PID0，real持续active。
- 本地SSH等待也设为90秒，和服务停止上限相同，余量不足，抛TimeoutExpired；这是发布驱动设置不足。未取得远端数字退出码，不伪造成功收据。后续同类发布需给停止/启动及网络单独留余量，不能以加长等待掩盖collector退出缺陷。
- 10:03:10只读现场确认target仍旧81b8、stage新102d，双Python服务PID0，未发生源文件替换。不是回滚场景，也未自动回滚。
- 10:04:36前向续行再次核对双PID0、inactive/failed与空cgroup、real及配置、target/backup旧SHA、stage新SHA，随后仅原子替换init并start原两服务。
- 10:04:37 dashboard2900248/worker2900251、collector2900249均active/NRestarts0，面板401，命令签名和unit不变；real2855416保持。一个已授权只读审阅者事后核对前向续行守卫与收据，无范围扩大或回滚。

## 独立后验与清理

10:07:02独立核对新init精确同源；app/HTML/JS/CSS/Gunicorn、registry、旧momentum、real/ops均保持前值，两个Python服务新PID稳定；10:06:54 real心跳785.76/0仓。
10:04:37 collector日志显示重新订阅20个标的并执行既有TTL清理（各20个过期L2/逐笔文件）；本批没有人工删除旧代码。
10:07:09及10:09:53两次只stat采样文件，八个L2/逐笔文件的mtime与字节数持续增长，证明恢复落盘；不读样本内容或数据库，不冒称SIGKILL前缓冲已完整保存。
10:09:53三服务均active/Result=success/NRestarts0，real身份未变；中断快照中的临时Python PID2900134已不存在（其所属角色未单凭旧快照推定）。
10:09:47核对原件/回滚/manifest备份及当前init、无stage残留后，精确清理/tmp/xnlh-directory-c10077f；未执行回滚。

[载荷清单](deploy-directory-clarity-20261026/manifest.json) · [前基线](deploy-directory-clarity-20261026/baseline.json) · [停服中断事实](deploy-directory-clarity-20261026/interruption.json) · [前向续行](deploy-directory-clarity-20261026/resume.json) · [独立后检](deploy-directory-clarity-20261026/post.json) · [采集恢复日志](deploy-directory-clarity-20261026/collector-post.json) · [持续增长](deploy-directory-clarity-20261026/collector-growth.json) · [清理](deploy-directory-clarity-20261026/cleanup.json) · [Go候选构建](deploy-directory-clarity-20261026/go-build.json) · [只读审阅](deploy-directory-clarity-20261026/readonly-review.txt)。

状态：deployed_verified_pending_docs_merge。云端一件init与两Python服务发布完成；参考目录只在仓内，不上传/不删除远端旧模块。
本地Go候选已构建验证但未覆盖仍在agy工作分支的主仓bin，避免冲掉其构建；不是云端Go二进制发布。原Go1.22.2工具链在本批未升级，不把本次称为依赖安全升级。
确认的新运维缺陷T-OPS-20261026-COLLECTOR-SHUTDOWN另登记P2，尚未修复；原始证据不覆盖。

## 主仓回到main后的本地工具安装与记录集成

记录整理期间，agy将同步工具加固合入主干1c01695并将主仓切回main。确认工作树干净、quant-go源码与本批c10077f一致后，才将已验证候选原子安装至主仓quant-go/bin/xnlh-ctl，保留旧824eb127备份；新05d9d340与隔离dry-run受测产物逐字节一致。没有覆盖agy工作分支或修改Git受控源码，也没有向云端上传Go二进制。
[本地安装收据](deploy-directory-clarity-20261026/go-install.json)。前文“仅构建/保留agy现场”是安装前的阶段状态，此段为最新状态。

发布记录重新基于1c01695承接，仅文档与收据，不回退其code_check/sync_assets/tests改动。
最终记录分支为codex/T-DEP-20261026-directory-clarity-sync；原8757965记录分支由此替代，不重复合入。云端发布来源仍为c10077f。
