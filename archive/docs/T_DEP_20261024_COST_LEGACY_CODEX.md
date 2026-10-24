# 旧归档兼容补发布准备（codex）

2026-10-24 UTC；用户明确“合入，并且发布”。main与origin/main已快进4cfc2babd09cd31ce71e0717b8902cb6bf181463。复核受测业务06c8080与候选quant-rs零差异、全量13/13直捕0及日志SHA、产物SHA，未重复全量。

## 发布物与隔离验证

仅发布real；SHA256 `8e07f7e930d2402642ed456d98f828f67d4966cfdbd9fcfc8251c71173db0601`，7429624字节；gzip SHA256 `317c74b1b6af08dc31a2113f7565eb6302be3592db3810383c4cc360d0956eab`，3500993字节。干净固定源码worktree核对git diff为空后移除；禁网、屏蔽.env、私有数据目录--once --dry-run退出0，预期取数未知触发fail-closed，不冒称真实账户验证。

## 当前现场（只读服务与日志）

06:33:52 UTC real active/PID2815171/NRestarts0，运行磁盘同a172ce8f；ops d8df08e5，dashboard/collector原PID与启动时间不变。最新日志06:33:49资金785.76/0仓，06:30巡检OK；费用SQL缺timestamp错误仍持续。此处来自日志，不是新数据库财务基线。

## 待批边界与后续

新一轮生产数据库.backup/下载/核查/清理单独授权尚未收到，未读新生产数据库，未上传、stage、备份远端程序、停启或替换。授权后核查完整基线并报备固定清单，再按AGENTS §3 Ask First 3取得执行确认。计划仅real，回滚锚点为当前a172ce8f；新备份目录拟/opt/xnlh/backup/cost-legacy-20261024-4cfc2ba，rollback.sh尚未安装或执行。

发布验收必须看到后台真实周期成功落费用head且不再报旧SQL错误，原资金/风控/池/成交与legacy schema无漂移。空仓未分配通过不等于非空真实成交费用验收。主仓用户原有两项删除保留。
