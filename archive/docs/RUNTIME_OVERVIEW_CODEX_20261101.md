# Go 简明运行总览（codex，2026-11-01）

第二项维护改进，基于 origin/main@9b38e65 的独立分支 codex/T-OPS-20261101-runtime-overview。第一项 workspace check 与文档整理仍在各自候选，本批不带入。

## 用法与显示

在 WSL 的 quant-go 目录运行：

~~~bash
# 明确发起只读远程检查；服务、日志、文件元数据，不读数据库
go run ./cmd/xnlh-ctl overview --remote
# 本地离线示例：不会加载账户配置或连接服务器
go run ./cmd/xnlh-ctl overview --input ../archive/docs/runtime-overview-20261101/normal-input.json --at '2026-11-01 12:00:00'
~~~

--json 输出结构化结果；--verbose 展开来源与记录时间；--quiet 只显示异常/未核项。--at 仅允许离线回放，远程使用响应后本地 UTC 时钟。报告明确标记 remote_probe/offline_input，避免离线记录冒充实时状态。

总览分列三个服务、定时巡检、巡检引用的行情检查、盘口与逐笔样本文件、最近选股运行、巡检与选股任务登记。正常显示简洁状态；异常给出具体类别，比如行情陈旧、样本停更、服务没有主进程、运行缺少完成终态、任务未登记或调度时区未核为 UTC。

## 实际依据与边界

- 服务依据 systemctl show 的 LoadState/ActiveState/SubState/MainPID；只有 loaded/active/running 且 PID 正数才显示 OK。
- 心跳沿用既有 EvaluateHeartbeatStatus 的严格终态、旧成新败、15/60 分钟与未来时间判定。行情只引用同一完成块的非空、无重复监控池与成功记录，不将服务活性代替行情正常，也不重新读取行情库。
- 采样仅查目录内 *.jsonl.gz 元数据，3 分钟显示窗口与既有后端一致；文件内容、逐标的覆盖不由 mtime 证明。逐笔安静单列 IDLE，不直接判定采集器已死。
- 选股按最近 Universe Engine 运行块判断失败/警告/Done!；记录完成不等于核实 pool_symbols 提交。没有按日龄强行给双周轮换判过期。
- cron 登记与运行结果分开；只提取相关表达式，不输出完整命令。调度时区未核为 UTC 时不冒称 UTC 登记。
- financial_checked 固定 false；不核对资金、仓位或门禁数据库状态。新增采集器不读取 .env、私钥或 SQLite；远端模式仍复用现有本地配置解析（可能读取本地 .env）及 SSH 认证，并尊重 RemoteRoot。离线模式不加载该配置。
- 嵌入的标准库 Python 探针只读服务、两份日志、采样元数据与用户 crontab，不上传脚本或增加服务；每个外部命令最多 1 秒/64KiB，两份日志各最多32KiB，采样目录256、分片20000、单目录扫描0.5秒。软链日志/采样不读取；失败、截断、未知状态不按正常显示。
- JSON 输入限制256KiB与嵌套深度，拒绝重复键、额外内容、错误类型/版本/来源与未来时点。总览返回0表示所采范围未发现异常；关注项、缺证据或故障返回1；用法错误返回2。不是自动修复或停机指令。

## 验证与交付

正式测试先于实现编写，覆盖旧成功被新失败覆盖、缺监控池/重复池、过期/未来/空采样、逐笔安静、选股跨轮恢复、时区/登记分离、JSON重复键/超限、真实 Python 探针读取私有 fixture、真实子命令超时/输出上限、SSH runner错误与配置分流。Go全八包-race与vet通过；最终变更再定向-race/vet与候选构建复核。

[四种实际命令输出](runtime-overview-20261101/demo.txt)与[退出码核对](runtime-overview-20261101/verification.json)来自已编译二进制，输入明确为合成离线样本：normal退出0、failure/stale/incomplete退出1。不是云端实况或交易数据。

本批未连接生产，未核实真实云端 Python/SSH 运行结果，未修改原 check/doctor 判定、面板、Rust/风控、cron/unit或依赖锁。完整发布门禁尚未运行；未提PR、未合main、未替换现用CLI或部署。需要合入时按原要求补齐完整门禁；第三项门禁结果自动保存尚未实施。

## 后续归集（2026-11-01）

上述独立验证保留原时点；现已归集到 `codex/T-CLOSE-20261101-maintenance`。联合验证与最终交付边界见[收尾记录](MAINTENANCE_CLOSEOUT_CODEX_20261101.md)，不据旧“未带入/未跑”文字推断新候选状态。
