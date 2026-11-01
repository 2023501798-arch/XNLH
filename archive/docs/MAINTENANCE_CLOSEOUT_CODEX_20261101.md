# 维护成果归集与收尾（codex；2026-11-01）

基点 origin/main@9b38e65a71c02bdc97a9b7d7fe68dd64f9122cf3；统一候选 `codex/T-CLOSE-20261101-maintenance`。本轮只归集已有成果、解决重叠入口并联合验证，不合主干、不部署、不启用子代理。

## 纳入的四份候选

| 成果 | 原分支尖端 | 交付 |
|---|---|---|
| 文档整理 | c114c416aa954bd30ae7efcc35a0a37cda91d828 | 首页/任务/版本入口、决定原文索引、归档导航与机器目录 |
| 本地环境检查 | 9838f6298a7f589df19918cebde8167147e737d2 | `xnlh-ctl workspace check`，检查路径/依赖/产物准备，不读取库内容 |
| 独立运行概览 | 9947ee416e7994690cb7639664f56a1a3958efc5 | `xnlh-ctl overview`，远程只读探针或离线捕获；不加回面板 |
| 门禁自动收据 | 58ad5fb59a3c5f310ced2f429d81d1bc9ad79d4d | 原始输出、逐项结果与直接退出码；保留受控失败轮 |

三个工具说明保留各自原始验证记录；本页说明联合候选，合入不等于本地CLI采用或云端发布。agy 多DEX候选5139141保持独立，不纳入本批。

## 归集处理

- 两个Go命令均在账户配置加载前分派；离线使用不要求生产账户配置。
- 任务板保留文档整理后的分层，补入工具记录；原决定正文、旧索引全文和失败记录保留。
- 根/归档README仅导航整理，具体差分见[审阅文件](ENTRY_README_REVIEW_20261101.diff)；未弱化权限或验证规则。
- 归档目录纳入三份工具说明与本页，重新统计并核对文档摘要。

## 联合验证

受测固定候选 `c0c441d`，开始与结束工作树均无源码修改。

- Python收据/镜像/等价/旧研究收据44项定向回归通过；Go全包race与vet通过。
- 完整门禁13/13 PASS，子进程直接退出0，`full_gate_passed=true`；门禁内112.88秒，记录器总耗时以最终JSON为准。TESTS 787 passed / 7 skipped，跳过部分不冒充已验证。
- 第一轮因命令经过Windows外层时错误展开路径，DATA找不到输入，真实退出1并阻断后续阶段；改为明确WSL绝对路径后第二轮通过。两轮未覆盖，均保留原始输出与收据。
- 门禁原20个检查/帮助定义的AST与基点保持；486条新增导航逐项核对，README约束行、118条决定原正文与旧INDEX全文保留；目录摘要逐件核对。

输入只取本地离线库的私有副本：行情最新2026-10-25 17:00:00 UTC，本次DATA检查时为6.8天前；这是该次验证输入，不承诺以后的新鲜度。未请求新生产数据库。Rust两件对账工具从本候选源码用锁文件离线重建，独立target不覆盖agy产物；不是独立干净宿主环境的可复现构建认证。

[输入摘要](maintenance-closeout-20261101/inputs.json) · [构建来源](maintenance-closeout-20261101/build.json) · [第一轮失败收据](maintenance-closeout-20261101/attempt-1/receipt.json) · [通过轮收据](maintenance-closeout-20261101/attempt-2/receipt.json) · [通过轮原始输出](maintenance-closeout-20261101/attempt-2/output.log) · [归集核对](maintenance-closeout-20261101/verification.json)。收据原字段中的临时绝对路径保留原时点，归档文件为逐字节副本，不要求原路径永久存在。

## 交付边界

最终候选等待用户主干合入批准；本轮不连接生产，不读取生产数据库/凭据，不替换本地现用CLI，不修改交易、风控或策略参数。旧分支历史保留；联合验证与证据留存完成后注销重复工作树，保留一个交付工作树。

## 获批合入与本地采用（2026-11-01）

user明确“合入 部署”后，已将3a52faf快进合入origin/main；主仓切回main并仅执行ff-only同步。agy多DEX候选5139141仍保留在原本地/远程分支，未并入本批。

本批改动仅用于本机维护：Go CLI在本地重新构建，与原门禁二进制逐字节相同，新摘要`577c80950d185a400c584573c5468054f70c24675cae2b3d72557e2dd4956687`；旧`3350da151148…`原件保存在`quant-go/bin/xnlh-ctl.bak-3350da151148`。同目录stage校验后原子替换现用CLI；version/help、本地workspace检查及离线overview均退出0。新门禁帮助与收据接线已随main源码生效，未重复运行全量门禁。

云端没有本批需要替换的业务文件，因此不上传、不停启、不读数据库。用新CLI真实调用`overview --remote --json --timeout=25s`：2026-11-01 12:07:46 UTC三服务active/running，巡检完成于12:05:01，盘口/逐笔样本12:07:36更新，UTC巡检和选股登记存在。整体ATTENTION/退出1仅因当前`universe.log`为空，补充stat确认0字节、mtime为2026-10-31 00:00:01 UTC；它不能证明最近选股成功或失败，未扩大读取轮转档案或数据库。

[本批采用收据](maintenance-closeout-20261101/activation/receipt.json) · [原件/新件与本地验收](maintenance-closeout-20261101/activation/local.json) · [云端只读总览](maintenance-closeout-20261101/activation/remote-overview.json) · [空日志核对](maintenance-closeout-20261101/activation/remote-log-check.json)。本节和状态校准在独立记录分支，尚未合main；主干功能已经合入、现用工具已经替换。
