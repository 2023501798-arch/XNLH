# T-FIX-20261019-GO-HEARTBEAT 修复与集中返工验证报告

## 一、工单背景与集中返工定位

针对 Go 语言运维巡检（`quant-go/pkg/ops/check.go`）心跳状态误报缺陷，首轮预审提出了集中返工项 R1–R3（codex commit `6758d03`，[GO_HEARTBEAT_PREREVIEW_CODEX_20261019.md](GO_HEARTBEAT_PREREVIEW_CODEX_20261019.md)），次轮复核指出了 B1/B2 生产接线与管道错误缺口（codex commit `6d3c46e`，[GO_HEARTBEAT_RECHECK_CODEX_20261019.md](GO_HEARTBEAT_RECHECK_CODEX_20261019.md)）。本轮在独立分支 `agy/T-FIX-20261019-GO-HEARTBEAT` 一次性完成集中修复与边界固化：

1. **R1 / P1：成功终态严格匹配与分块状态感知**
   - **旧问题**：原逻辑只要行内包含 `[OK]` 且下一行没有失败词就标正常，导致：1) 新一轮开始但未完成（`[OK]` 后接 `[heartbeat] ...`）误报 OK；2) `[OK]` 后接未识别错误误报 OK；3) 失败行内嵌入 `[OK]` 子串（`[FAIL 1] ... [OK] ...`）被误当成功。
   - **本次修复**：抽象 `parseOkLine`，强制全行以 `[OK] ` 开头且严格为 24 字符；定位最后合法的 `[OK]`，若其后有错误立即报 `CRIT`，若其后为未完成新轮或未知文本判定为 `WARN`（系统总体降级为 `DEGRADED`，绝不报告 `HEALTHY`）；同时支持从前轮失败自然恢复为新成功。

2. **R2 / P1：新协议解码与采集状态严格防回退**
   - **旧问题**：新协议 Base64 解码错误或空载荷时，错误折叠为空字符串并无条件回退到旧 `HEARTBEAT` 单行，导致坏数据被旧成功洗白；远端采集未捕获管道错误。
   - **本次修复**：
     * 远端脚本引入 `HB_STATUS`（`NOT_FOUND`/`EMPTY`/`OK`/`TAIL_FAILED`/`PERMISSION_DENIED`/`ENCODE_FAILED`）与 `HB_READ_ERR` 采集状态捕获；
     * 明确区分新协议与真正旧协议：一旦检测到新协议字段，Base64 解码失败或载荷为空直接转化为 `ReadErr` 并判定为 `CRIT`，**严禁回退至旧 HEARTBEAT**；
     * 仅当远端完全缺席新协议字段时才激活真正旧协议回退，分别覆盖旧成功与旧失败；
     * 增加本地私有 Fixture 执行实际 bash 采集片段的回归测试。

3. **R3 / P2：零未来容差与严格时间戳格式校验**
   - **旧问题**：截断 19 字符放行非法后缀，且擅自引入 60 秒未来容差。
   - **本次修复**：
     * 移除截断，时间戳后接非法后缀（如 `MALFORMED`）直接判定为格式非法损坏 `CRIT`；
     * 移除 60 秒容差，时间戳严格不能领先判定时钟（`tParsed.After(now)` 即为 `CRIT`，`tParsed.Equal(now)` 或之前正常）；
     * 表述校准：明确 15m/60m 是本批 Go 巡检根据 5m 调度与 Go 权益契约制定的保守显示策略，不冒称为既有外部 SLA 契约。

4. **B1 / P2：生产入口响应后时钟采样接线**
   - **旧问题**：`runRemoteCheck` 原传 `time.Now().UTC()` 导致 `clockNow.IsZero()` 分支失效，生产执行未启用响应后时钟，SSH 期间服务端生成的新心跳会被误报为来自未来。
   - **本次修复**：生产入口改传零值时钟 `time.Time{}`，在 SSH 返回后即时采样当前 UTC 时钟；测试入口显式注入固定时钟以保证可复现断言。增加生产包装器回归用例。

5. **B2 / P1：键存在性分型、枚举状态一致性与脚本同源错误捕获**
   - **B2a 键存在性与状态一致性**：`isNewProtocol` 依据 map 键存在性判断（`hasHbExists || hasHbStatus || hasHbTailB64 || hasHbMTime || hasHbReadErr`），杜绝全空键伪装成旧协议；通过 `switch status` 严格校验状态一致性，未知状态（`UNKNOWN_STATUS`）、矛盾状态（`EMPTY` 但含载荷、`NOT_FOUND` 但 `HB_EXISTS=1`、`OK` 但带错误信息）及全空键新协议统一拦截为 `CRIT`，严禁借旧单行洗白。
   - **B2b 管道错误传播与同源测试**：抽取 `HeartbeatRemoteScriptSnippet(logPath)` 公共函数，生产探针与本地测试同源共用；bash 采集片段通过临时文件捕获 `base64` stderr 与退出码，失败置 `HB_STATUS="ENCODE_FAILED"`、记录错误并清空 `HB_TAIL_B64`；测试增加受控 base64 模拟部分合法输出后退出 13 的回归断言。

---

## 二、架构与逻辑实现细节

改动严格限定于 `quant-go/pkg/ops/check.go` 与 `quant-go/pkg/ops/check_test.go`：

### 1. 远端采集脚本增强与管道错误检测（同源共用函数）
```go
// HeartbeatRemoteScriptSnippet 生成远端心跳采集核心 bash 片段 (生产与离线测试同源共用)
func HeartbeatRemoteScriptSnippet(logPath string) string {
	return fmt.Sprintf(`HB_PATH="%s"
HB_EXISTS="0"
HB_MTIME="0"
HB_STATUS="NOT_FOUND"
HB_READ_ERR=""
HB_TAIL_B64=""
if [ ! -e "$HB_PATH" ]; then
    HB_EXISTS="0"
    HB_STATUS="NOT_FOUND"
elif [ ! -r "$HB_PATH" ]; then
    HB_EXISTS="1"
    HB_STATUS="PERMISSION_DENIED"
    HB_READ_ERR="permission denied (file not readable)"
else
    HB_EXISTS="1"
    HB_MTIME=$(stat -c %%Y "$HB_PATH" 2>/dev/null || stat -f %%m "$HB_PATH" 2>/dev/null || echo 0)
    TAIL_OUT=$(tail -n 30 "$HB_PATH" 2>&1)
    TAIL_RC=$?
    if [ $TAIL_RC -ne 0 ]; then
        HB_STATUS="TAIL_FAILED"
        HB_READ_ERR=$(printf "%%s" "$TAIL_OUT" | tr '\n' ' ' | tr -d '\r')
    elif [ -z "$TAIL_OUT" ]; then
        HB_STATUS="EMPTY"
    else
        B64_ERR=$(mktemp 2>/dev/null || echo "/tmp/hb_b64_$$.err")
        B64_OUT=$(printf "%%s" "$TAIL_OUT" | base64 2>"$B64_ERR")
        B64_RC=$?
        if [ $B64_RC -ne 0 ]; then
            HB_STATUS="ENCODE_FAILED"
            HB_READ_ERR="base64 failed ($B64_RC): $(cat "$B64_ERR" 2>/dev/null | tr '\n' ' ' | tr -d '\r')"
            HB_TAIL_B64=""
        else
            HB_STATUS="OK"
            HB_TAIL_B64=$(printf "%%s" "$B64_OUT" | tr -d '\r\n')
        fi
        rm -f "$B64_ERR" 2>/dev/null || true
    fi
fi
HEARTBEAT=$(tail -n 1 "$HB_PATH" 2>/dev/null || echo "")
`, logPath)
}
```

### 2. Go 端新旧协议路由、状态一致性与 ReadErr 透传
```go
_, hasHbExists := res["HB_EXISTS"]
_, hasHbStatus := res["HB_STATUS"]
_, hasHbTailB64 := res["HB_TAIL_B64"]
_, hasHbMTime := res["HB_MTIME"]
_, hasHbReadErr := res["HB_READ_ERR"]
isNewProtocol := hasHbExists || hasHbStatus || hasHbTailB64 || hasHbMTime || hasHbReadErr

if isNewProtocol {
    hbExists = res["HB_EXISTS"] == "1"
    if mtStr := res["HB_MTIME"]; mtStr != "" {
        hbMTime, _ = strconv.ParseInt(mtStr, 10, 64)
    }

    status := strings.TrimSpace(res["HB_STATUS"])
    readErrMsg := strings.TrimSpace(res["HB_READ_ERR"])
    b64 := strings.TrimSpace(res["HB_TAIL_B64"])

    switch status {
    case "OK":
        if readErrMsg != "" {
            hbReadErr = fmt.Errorf("远端心跳状态冲突 (状态为 OK 但携带错误信息: %s)", readErrMsg)
        } else if b64 == "" {
            hbReadErr = fmt.Errorf("新协议心跳数据损坏 (状态为 OK 但载荷为空)")
        } else {
            dec, err := base64.StdEncoding.DecodeString(b64)
            if err != nil {
                hbReadErr = fmt.Errorf("心跳日志 Base64 解码失败: %w", err)
            } else {
                hbLogTail = string(dec)
            }
        }
    case "EMPTY":
        if b64 != "" {
            hbReadErr = fmt.Errorf("新协议心跳状态矛盾 (状态为 EMPTY 但存在载荷)")
        } else {
            hbLogTail = ""
        }
    case "NOT_FOUND":
        if hbExists {
            hbReadErr = fmt.Errorf("新协议心跳状态矛盾 (状态为 NOT_FOUND 但 HB_EXISTS=1)")
        }
        hbExists = false
    case "PERMISSION_DENIED":
        hbReadErr = fmt.Errorf("远端读取心跳日志失败 (PERMISSION_DENIED): %s", readErrMsg)
    case "TAIL_FAILED":
        hbReadErr = fmt.Errorf("远端读取心跳日志失败 (TAIL_FAILED): %s", readErrMsg)
    case "ENCODE_FAILED":
        hbReadErr = fmt.Errorf("远端心跳日志编码管道失败 (ENCODE_FAILED): %s", readErrMsg)
    default:
        hbReadErr = fmt.Errorf("新协议心跳状态未知或残缺 (HB_STATUS=%q, HB_EXISTS=%q)", status, res["HB_EXISTS"])
    }
} else {
    // 仅在确认连接至未提供新协议字段的旧远端时，兼容回退读取旧 HEARTBEAT 单行
    if hb := res["HEARTBEAT"]; hb != "" {
        hbExists = true
        hbLogTail = hb
    }
}
```

### 3. 生产入口时钟采样接线
```go
func runRemoteCheck(cfg *config.Config, opts CheckOptions) (int, error) {
    runner := NewSSHRunner()
    if !runner.PickProxy() {
        return 2, fmt.Errorf("SSH 代理探测失败")
    }
    // 生产入口传零值时钟，使 runRemoteCheckWithRunner 在 SSH 响应返回后即时采样当前 UTC 时钟
    return runRemoteCheckWithRunner(cfg, opts, runner, time.Time{})
}
```

---

## 三、测试覆盖与反例固化

在 `quant-go/pkg/ops/check_test.go` 中固化五大测试套件：

### 1. 旧实现缺陷真实可执行对照 (`TestCheckHeartbeat_LegacyBugReproduction`)
通过实际执行的 `legacyEvaluateHeartbeat` 函数复刻旧逻辑，证明其在以下 4 个场景均产生严重误报，而新逻辑全部确凿拦截：
- 场景 1（失败输出包含末行）：旧逻辑误判为 OK；新逻辑拦截为 `CRIT`。
- 场景 2（旧成功后接新失败）：旧逻辑误判为 OK；新逻辑拦截为 `CRIT` 并明确指出覆盖旧成功。
- 场景 3（未来时间戳）：旧逻辑误判为 OK；新逻辑拦截为 `CRIT` 并明确指出来自未来。
- 场景 4（日志缺失/空白）：旧逻辑漏项（返回 nil，导致总体虚假 HEALTHY）；新逻辑强制生成 `CRIT` 检查项。

### 2. Codex 集中预审 R1–R3 边界与 B1/B2 反例固化 (`TestCodexHeartbeatReviewEdges`)
完整固化 codex 集中预审与复核提出的各项边界反例：
- `unfinished_new_run`: `[OK]` 后新一轮进行中未完成 -> 判定 `WARN`，总体为 `DEGRADED`。
- `unknown_after_ok`: `[OK]` 后接未知失败词 -> 判定 `CRIT`。
- `unknown_nonfail_after_ok`: `[OK]` 后接未知后续文本 -> 判定 `WARN`。
- `inline_ok_in_failure`: `[FAIL 1] ... [OK] ...` 失败行内含 OK 子串 -> 判定 `CRIT`。
- `future_30s`: 领先时钟 30 秒 -> 判定 `CRIT`。
- `future_1s`: 领先时钟 1 秒 -> 判定 `CRIT`。
- `now_exact`: 恰等于当前时钟 -> 判定 `OK`。
- `invalid_timestamp_suffix`: `[OK] ...MALFORMED` -> 判定 `CRIT`。
- `recovery_new_success_covers_old_failure`: 前轮失败后新轮成功 -> 判定 `OK`（正常恢复）。
- `invalid_new_base64`: 新协议 Base64 损坏 -> `--strict` 退出码 1，总体 `CRITICAL`（不回退至旧 HEARTBEAT）。
- `empty_new_base64`: 状态 OK 但 Base64 为空 -> `--strict` 退出码 1，总体 `CRITICAL`。
- `remote_read_err_propagation`: 远端返回 `TAIL_FAILED` -> `--strict` 退出码 1，透传读取失败原因。
- `genuine_legacy_protocol_ok`: 真正旧协议新鲜成功 -> `--strict` 退出码 0，总体 `HEALTHY`。
- `genuine_legacy_protocol_fail`: 真正旧协议失败 -> `--strict` 退出码 1，总体 `CRITICAL`。
- `unknown_status_with_payload`: `HB_STATUS="UNKNOWN_STATUS"` 但带合法载荷 -> `--strict` 退出码 1，提示状态未知或残缺。
- `empty_status_with_payload`: `HB_STATUS="EMPTY"` 但带合法载荷 -> `--strict` 退出码 1，提示状态矛盾。
- `empty_new_keys_legacy_ok`: 所有新键存在但为空，旧 HEARTBEAT 为 OK -> `--strict` 退出码 1，绝不回退洗白。
- `clock_wiring_comparison`: 模拟远端在 SSH 期间产出心跳，提前 5 秒时钟判定为来自未来（CRIT，退出码 1），响应后采样时钟正常放行（HEALTHY，退出码 0）。

### 3. 本地受控 Fixture 实际 Bash 片段测试 (`TestRemoteHeartbeatBashSnippet_LocalFixture`)
在私有隔离临时目录下使用 `os/exec` 直接运行生产同源函数 `HeartbeatRemoteScriptSnippet`：
- 文件不存在：返回 `HB_EXISTS:0`、`HB_STATUS:NOT_FOUND`。
- 空文件 (0 字节)：返回 `HB_EXISTS:1`、`HB_STATUS:EMPTY`。
- 正常多行文件：返回 `HB_EXISTS:1`、`HB_STATUS:OK`，Base64 解码与原内容一致。
- 无读权限文件 (000 权限)：非 root 环境下返回 `HB_EXISTS:1`、`HB_STATUS:PERMISSION_DENIED` 与明确错误。
- 编码器异常且输出部分合法 Base64：注入伪造 base64 输出合法内容后退出 13，返回 `HB_STATUS:ENCODE_FAILED`、`HB_TAIL_B64` 严格清空、`HB_READ_ERR` 携带退出码。

### 4. 生产包装入口接线回归 (`TestRunRemoteCheck_ProductionWrapperWiring`)
验证生产真实入口传零值时钟时，在 SSH 成功返回后即时采样当前时钟，健康心跳正常报告 `HEALTHY` 且数字退出码为 0，无任何“来自未来”错误。

### 5. 真实入口端到端 13 项场景覆盖 (`TestRunRemoteCheck_EndToEndScenarios`)
覆盖健康、最新失败、旧成新败、15m~60m 停更、>60m 严重停更、缺失、空白、未来时间、格式非法、未知格式、Panic 崩溃、SSH 失败及 `--json` 格式契约。
- **退出码契约说明**：报告中的返回码 1 严格限定于 `--strict` 模式且存在 CRIT 致命项时生效；普通模式下依然返回 0，符合 Go CLI 原有契约。

---

## 四、离线验证执行记录

在 WSL (`Ubuntu-24.04`) 下全部执行通过：

```bash
# 1. 业务、反向复现、预审边界、Bash fixture 与生产接线定向单测
go test -count=1 -run 'TestCheckHeartbeat|TestRunRemoteCheck|TestCodexHeartbeat|TestRemoteHeartbeatBash' -v ./pkg/ops
# PASS: TestCheckHeartbeat_LegacyBugReproduction (0.00s)
# PASS: TestRunRemoteCheck_EndToEndScenarios (13/13 子场景全通, 0.00s)
# PASS: TestCodexHeartbeatReviewEdges (R1/R2/R3/B1/B2 全部子场景全通, 0.00s)
# PASS: TestRemoteHeartbeatBashSnippet_LocalFixture (5/5 本地 fixture 全通, 0.05s)
# PASS: TestRunRemoteCheck_ProductionWrapperWiring (0.00s)
# ok   xnlh/ops/pkg/ops   0.064s

# 2. 全 ops 包单测
go test -count=1 ./pkg/ops
# ok   xnlh/ops/pkg/ops   17.798s

# 3. 并发竞争检测 (Race Detector)
go test -race ./pkg/ops
# ok   xnlh/ops/pkg/ops   18.627s (0 data race)

# 4. 全包回归测试
go test ./...
# 7 个子包全部通过

# 5. 静态检查
go vet ./...
# 退出码 0，无任何告警

# 6. 代码与文档格式检查
git diff --check origin/main
# 退出码 0，全仓零空白违规
```

---

## 五、变更范围与未执行边界声明

1. **修改文件范围**：
   - `quant-go/pkg/ops/check.go`（同源脚本片段、生产入口响应后时钟接线、协议键存在性与状态一致性校验）
   - `quant-go/pkg/ops/check_test.go`（反向复现、B1/B2 预审反例、同源脚本本地受控 fixture 与生产包装器用例）
   - `quant/docs/TASK_BOARD.md`（状态校准与任务登记）
   - `archive/docs/T_FIX_20261019_GO_HEARTBEAT_REPORT.md`（本报告）
2. **零副作用**：未改动 Rust 代码，未改动交易引擎、风控规则与策略代码；未改动 crontab。
3. **安全护栏**：未操作生产服务器，未连接生产 SSH，未读取或写入生产数据库与私钥凭据。
4. **提交与推送**：提交于独立分支 `agy/T-FIX-20261019-GO-HEARTBEAT`，推送后交付 codex 复核；未跑耗时的全量门禁，不合入 `main`，不进行生产部署。
