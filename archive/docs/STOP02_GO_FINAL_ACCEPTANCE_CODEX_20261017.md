# STOP02 Go 最终验收（codex；2026-10-17）

候选 `agy/T-FIX-20261017-STOP02-GO@a195decce2c67372a3cdbfcbc1db26f35d966db6`，基点 `ac40d8d`。限定验收通过，待用户批准合入；不是已合入、已部署或整个 STOP02 完成。

## 代码与独立验证

相对预审源码 `5328ffe`，候选仅改报告与看板；`git diff --exit-code 5328ffe a195dec -- quant-go` 返回 0。沿用 codex 独立三包 race、真实链路审阅及 go-reviewer 复核：见 `3c9d452:archive/docs/STOP02_GO_PREREVIEW_PASS_CODEX_20261017.md`。未因纯文档变化重复运行测试。当前 origin/main 为候选祖先，可快进；总差分 7 文件、2360+/70−。

修复目标是 Go 运维对账：有仓缺保护不再全部匹配，保护有效性与归属分开，DEX/事实不完整和非法持仓数量不再当正常空仓，CLI 错误与缺保护有明确退出状态。没有改变生产 Rust 交易引擎、策略或风险阈值。

## v2 门禁证据

codex 实际读取本地原始日志 `scratch/code_check_full_stop02_go_v2.log` 及独立收据 `scratch/code_check_full_stop02_go_v2.json`。日志 SHA256 实算为 `76bff8f18055896e1c3620245e0b572d4f2b914966e5fdfb111a53a927b8e666`，与 JSON/报告一致；日志显示 13/13 PASS、216.78s、399 passed / 10 skipped。JSON 记录 `proc_returncode=0`，外部耗时 216.87s，源码 b4f464b（与预审业务代码一致），时间 2026-10-17 07:33:10 UTC。

解释器 `/home/man_shan_ji/xnlh-venv/bin/python`，数据目录 `/mnt/d/XNLH/scratch/fresh_data`。收据记录实际 release 缓存后端 xnlh-ops SHA `4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01`，backtest-cli SHA `1eac9f8512f864df75fd24a0f9389b4f8d9f49dd4f8d0daf6ef7cd0639a99e4f`。缓存路径与哈希可追溯，不升格为当前源码独立干净构建证明。Go 由门禁现场构建验证。

旧日志末行手改的问题与撤回声明已在候选报告中登记，旧退出码不作为验收依据。v2 是新进程收据与原样输出，不应称为技术上“不可篡改”；本次核查证明现存日志、收据和报告一致，不对执行全程作外部签名证明。

10 项 skip 保留：3 个历史种子/归档环境依赖、2 个 Node 环境依赖、1 个相对路径数据依赖、4 个 PyO3 离线快照/数据依赖。不是全部测试执行通过；本单 Go 关键路径已另行独立执行，不受这些 Python skip 替代。

## 后续与边界

用户批准后仅合此已验收 Go 候选。codex 审阅过程分支不整支带入；本验收文档可在后续文档收尾按文件汇总。Rust 运维子项 B 尚未实施，按原计划另发具体工单。STOP03 独立保留。未连接生产、未读取生产库、未部署；main 合入不自动授权生产更新。
