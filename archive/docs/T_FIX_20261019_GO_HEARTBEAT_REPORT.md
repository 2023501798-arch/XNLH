# T-FIX-20261019-GO-HEARTBEAT 修复与定向验证报告

## 一、工单背景与缺陷定位

在本次运维监控审计中，发现 Go 语言运维巡检入口（`quant-go/pkg/ops/check.go`）对 Rust 巡检心跳日志（`heartbeat.log`）的采集与健康判定存在严重脆弱性：

1. **粗暴末行判定**：原实现仅使用 `tail -n 1 /opt/xnlh/data/logs/heartbeat.log` 取末行，且只要 `HEARTBEAT` 变量非空，就直接赋予 `Level: "OK"`。
2. **失败输出误报**：Rust 心跳巡检失败时（如输出 `[FAIL 1] SNDK: bar stale`、`Error: heartbeat check failed` 或 panic 堆栈），末行非空，被 Go 巡检直接标记为 `Level: "OK"`。
3. **旧成功覆盖新失败**：若最新一次巡检失败后在末尾输出了空白行或异常诊断，而倒数某行存在旧的 `[OK]`，容易被错误逻辑误判；反之，若在旧的成功之后发生失败，旧逻辑只要抓到成功片段即忽视失败。
4. **日志缺失漏项误报 HEALTHY**：当 `heartbeat.log` 不存在或为空时，旧代码 `if hb := res["HEARTBEAT"]; hb != ""` 分支不成立，完全不将心跳项加入体检报告列表，导致在监控完全失效（巡检进程根本未启动）时，总体状态误报为 `HEALTHY`。
5. **缺乏时效与未来时间校验**：不对 `[OK]` 后的时间戳做时效评估（即使是数天前的陈旧成功记录也被当作新鲜 OK），且对来自未来的非法时间戳（如时钟倒流或异常写入）不加校验。

---

## 二、架构设计与最小修复方案

为彻底卡死上述边界，严格遵守“判跑分离”与“错误必须有用”原则，改动完全限定在 `quant-go/pkg/ops/check.go` 与正式测试套件中，不改动 Rust、不改动交易引擎与风控逻辑：

### 1. 架构解耦与纯评估函数
- 抽出 `sshCommandRunner` 接口与 `runRemoteCheckWithRunner`，将 SSH 远程命令执行与业务判定彻底解耦，支持离线纯内存注入测试，消除测试时的网络与全局环境副作用。
- 建立纯函数 `EvaluateHeartbeatStatus(in HeartbeatEvaluationInput) CheckItem`，严格输入、确定输出。

### 2. 远端探针安全增强
- 在远端脚本中提取 `HB_EXISTS`、`HB_MTIME`，并通过 `tail -n 30 "$HB_PATH" | base64 | tr -d '\r\n'` 将日志末尾 30 行进行 Base64 编码传输。
- 解决多行日志在冒号分隔的探针协议中被破坏的问题，单行安全传输且完整保留多行结构。
- 保留 `HEARTBEAT` 字段作为单行兼容回退。

### 3. 倒序块解析与最新失败传播
- 解析日志所有非空行，定位最后一个 `[OK]` 出现的行索引。
- 检查在 `[OK]` 之后是否存在任意失败标识（`[FAIL`、`Error:`、`panic:`、`Caused by:` 等）。
- 一旦在 `[OK]` 之后存在失败，或整段日志中根本没有 `[OK]`，立即判定最新巡检失败 -> `Level: "CRIT"`；
- 若存在日志 `HB_MTIME`，在详情中携带失败距今时长（如 `巡检失败 (5.0 分钟前): [FAIL 1] ...`），杜绝被旧的成功记录掩盖。

### 4. 时间戳校验与未来时间防御
- 针对 `[OK]` 记录，严格按照 `2006-01-02 15:04:05` 解析前 19 位时间戳；若格式非法直接标 `CRIT`。
- 未来时间校验：若时间戳领先当前判定时间超过 60 秒（容忍微小时钟漂移），立即标 `CRIT`（`心跳时间来自未来 (领先 %.1f 分钟)`）。

### 5. 时效性判定契约
- 依据仓内真实调度契约 `CronHeartbeat */5 * * * *`（5 分钟周期）及既有 `Equity` 停更判定（15 分钟）：
  * 更新时间距今 `<= 15.0 分钟`：判定为正常 `OK`；
  * 更新时间距今 `15.0 ~ 60.0 分钟`：判定为停更 `WARN`（系统总体状态降级为 `DEGRADED`）；
  * 更新时间距今 `> 60.0 分钟`：判定为严重停更 `CRIT`（系统总体状态升至 `CRITICAL`，CLI 退出码非 0）。

### 6. 防漏项兜底
- 无论心跳日志是否存在、是否读取成功，心跳项必须无条件加入体检报告列表：
  * 文件缺失 -> `CRIT`（`心跳日志缺失 (/opt/xnlh/data/logs/heartbeat.log 不存在)`）；
  * 文件为空 (0 字节) -> `CRIT`（`心跳日志为空 (0 字节, 无巡检记录)`）；
  * 读取错误 -> `CRIT`（`读取心跳日志失败: ...`）；
  * 格式未知 -> `WARN`（`心跳日志格式未知或不完整: ...`）。
- 彻底杜绝日志缺失时因漏项导致总体误标为 `HEALTHY`。

---

## 三、旧实现缺陷反向复现对比

在 `quant-go/pkg/ops/check_test.go` 中，编写专门的反向攻击用例 `TestCheckHeartbeat_LegacyBugReproduction`，验证旧逻辑的 4 类误报已被新逻辑 100% 拦截：

| 场景编号 | 输入现场 | 旧逻辑判定 | 新逻辑判定 (`EvaluateHeartbeatStatus`) | 拦截效果 |
|---|---|---|---|---|
| 场景 1 | 失败输出 `[FAIL 1] SNDK: bar stale 240min` | `Level: "OK"` (误报) | `Level: "CRIT"` (携带失败行) | 成功拦截 |
| 场景 2 | 旧 `[OK]` 后追加 `[FAIL 1] Gate stale` | `Level: "OK"` (被旧成功掩盖) | `Level: "CRIT"` (最新失败传播) | 成功拦截 |
| 场景 3 | 领先当前时间 100 分钟的未来时间戳 | `Level: "OK"` (误报) | `Level: "CRIT"` (拦截未来时间) | 成功拦截 |
| 场景 4 | 心跳文件不存在 / 为空 | 漏项，总体 `HEALTHY` (严重漏判) | 强制追加项，`Level: "CRIT"`，总体 `CRITICAL` | 成功拦截 |

---

## 四、真实入口 13 项端到端场景覆盖

在 `TestRunRemoteCheck_EndToEndScenarios` 中，通过 mock SSH 远程探针输出，端到端驱动真实 `runRemoteCheckWithRunner` 入口，完整校验检查项生成、总体状态聚合（`HEALTHY` / `DEGRADED` / `CRITICAL`）、退出码（0 / 1）以及 JSON 格式契约：

1. `1_CaseHealthy_FreshOk`: 新鲜成功的 `[OK]` 记录（1 分钟前更新），判定 `Level: "OK"`，总体 `HEALTHY`，退出码 0。
2. `2_CaseLatestRunFail_PropagatesCriticalAndExitCode`: 最新巡检包含 `[FAIL 1]`，判定 `Level: "CRIT"`，总体 `CRITICAL`，退出码 1。
3. `3_CaseOldOkFollowedByNewFail_NeverMaskedByOldOk`: 先有 15 分钟前的 `[OK]`，随后发生 `[FAIL 1]`，判定 `Level: "CRIT"`，绝不被旧 `[OK]` 覆盖，总体 `CRITICAL`，退出码 1。
4. `4_CaseStaleWarning_15mTo60m`: 成功记录停更 25 分钟（>15m 且 <=60m），判定 `Level: "WARN"`，总体 `DEGRADED`，退出码 0。
5. `5_CaseSevereStaleCritical_Over60m`: 成功记录停更 120 分钟（>60m），判定 `Level: "CRIT"`，总体 `CRITICAL`，退出码 1。
6. `6_CaseMissingLog_MustNotBeSkipped`: 日志文件不存在（`HB_EXISTS: 0`），强制产生 `Level: "CRIT"`，总体 `CRITICAL`，退出码 1，绝不漏项。
7. `7_CaseEmptyLog_TreatedAsCritical`: 日志文件存在但 0 字节，判定 `Level: "CRIT"`，总体 `CRITICAL`，退出码 1。
8. `8_CaseFutureTimestamp_Rejected`: 时间戳领先当前时间 30 分钟，判定 `Level: "CRIT"`，总体 `CRITICAL`，退出码 1。
9. `9_CaseInvalidTimestampFormat`: 时间戳乱码非法，判定 `Level: "CRIT"`，总体 `CRITICAL`，退出码 1。
10. `10_CaseUnknownLogFormat`: 包含未识别文本（无 `[OK]` 且无显式 `FAIL/Error`），判定 `Level: "WARN"`，总体 `DEGRADED`，退出码 0。
11. `11_CaseCorruptStateFilePanic`: 模拟状态损坏导致 panic 输出，判定 `Level: "CRIT"`，总体 `CRITICAL`，退出码 1。
12. `12_CaseSSHRunError`: SSH 命令执行返回错误，返回非空 error，退出码 1。
13. `13_CaseJSONOutputContract`: 验证 `--json` 模式下输出合法的 JSON 报告，包含 `overall_status` 与 `最近心跳巡检` 字段。

---

## 五、离线验证执行记录

在 WSL (Ubuntu-24.04) 环境下执行定向单测、并发竞争检测与静态分析：

```bash
# 1. 业务与反向用例定向执行 (13/13 PASS + 4/4 PASS)
cd quant-go && go test -v -run 'TestCheckHeartbeat|TestRunRemoteCheck' ./pkg/ops
# PASS: TestCheckHeartbeat_LegacyBugReproduction (0.00s)
# PASS: TestRunRemoteCheck_EndToEndScenarios (0.00s)
#   13 个子场景全部 PASS，耗时 0.008s

# 2. 并发竞争检测 (Race Detector)
go test -race ./pkg/ops
# ok  	xnlh/ops/pkg/ops	18.368s (0 data race)

# 3. 全包回归
go test ./...
# ok  	xnlh/ops/cmd/xnlh-ctl	0.386s
# ok  	xnlh/ops/pkg/config	0.012s
# ok  	xnlh/ops/pkg/db	0.489s
# ok  	xnlh/ops/pkg/hyperliquid	0.054s
# ok  	xnlh/ops/pkg/ops	17.790s
# ok  	xnlh/ops/pkg/output	0.004s
# ok  	xnlh/ops/pkg/serve	2.703s

# 4. 静态检查
go vet ./...
# 退出码 0，无任何告警

# 5. 代码与文档行尾空白检查
git diff --check origin/main
# 退出码 0，无任何行尾空白或格式违规
```

---

## 六、变更范围与未执行边界声明

1. **修改范围**：严格限定于 `quant-go/pkg/ops/check.go`（纯评估函数与安全探针接线）、`quant-go/pkg/ops/check_test.go`（反向复现与端到端回归套件）、`quant/docs/TASK_BOARD.md`（状态校准与任务登记）以及本报告。
2. **零副作用**：未改动 Rust 代码，未改动交易引擎、风控规则与策略代码；未改动调度系统 crontab。
3. **安全护栏**：未操作生产服务器，未连接生产 SSH，未读取或写入生产数据库与私钥凭据。
4. **提交与推送**：在独立分支 `agy/T-FIX-20261019-GO-HEARTBEAT` 完成提交与推送，交付 codex 集中预审；按纪律要求，未跑耗时的全量门禁，不合入 `main`，不进行生产部署。
