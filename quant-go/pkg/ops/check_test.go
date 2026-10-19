package ops

import (
	"bytes"
	"encoding/base64"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xnlh/ops/pkg/config"
)

type fakeSSHCommandRunner struct {
	output string
	err    error
}

func (f *fakeSSHCommandRunner) RunSSH(cmd string) (string, error) {
	if f.err != nil {
		return "", f.err
	}
	return f.output, nil
}

func buildMockRemoteProbeOutput(hbExists bool, hbMTime int64, hbLogContent string, now time.Time) string {
	hbStatus := "NOT_FOUND"
	if hbExists {
		if hbLogContent == "" {
			hbStatus = "EMPTY"
		} else {
			hbStatus = "OK"
		}
	}
	return buildMockRemoteProbeOutputFull(hbExists, hbStatus, hbMTime, "", hbLogContent, now)
}

func buildMockRemoteProbeOutputFull(hbExists bool, hbStatus string, hbMTime int64, hbReadErr string, hbLogContent string, now time.Time) string {
	b64 := ""
	if hbLogContent != "" {
		b64 = base64.StdEncoding.EncodeToString([]byte(hbLogContent))
	}
	existsStr := "0"
	if hbExists {
		existsStr = "1"
	}
	lastLine := ""
	if hbLogContent != "" {
		lines := strings.Split(strings.TrimSpace(hbLogContent), "\n")
		if len(lines) > 0 {
			lastLine = lines[len(lines)-1]
		}
	}
	eqTimeStr := now.Add(-1 * time.Minute).Format("2006-01-02 15:04:05")

	return fmt.Sprintf(`SVC_REAL:active
SVC_DASH:active
SVC_MKT:active
TBL_TRADES:20
TBL_EQUITY:100
TBL_SNAPS:5
TBL_SIGNALS:10
BREAKER:0
REASON:
EQ_ROW:%s|785.76|0
BREADTH_STATE:{"state":"OFF","b_now":0.15,"b_ref_7d":0.20}
ACTIVE_POOL:CRWV,GME,HIMS,SAMSUNG,SOXL
SYS_DISK:45%%%%
SYS_MEM:1200MB/3900MB (30.8%%%%)
SYS_UPTIME:up 3 days, 4 hours
LATEST_TRADE:2026-09-28 14:00:00
HB_EXISTS:%s
HB_STATUS:%s
HB_MTIME:%d
HB_READ_ERR:%s
HB_TAIL_B64:%s
HEARTBEAT:%s
`, eqTimeStr, existsStr, hbStatus, hbMTime, hbReadErr, b64, lastLine)
}

func captureStdout(fn func()) string {
	old := os.Stdout
	r, w, _ := os.Pipe()
	os.Stdout = w

	outC := make(chan string)
	go func() {
		var buf bytes.Buffer
		_, _ = io.Copy(&buf, r)
		outC <- buf.String()
	}()

	fn()
	_ = w.Close()
	os.Stdout = old
	return <-outC
}

// legacyEvaluateHeartbeat 真实执行旧实现 (commit 83a74d6 前) 的粗暴末行判定逻辑
func legacyEvaluateHeartbeat(logContent string) *CheckItem {
	trimmed := strings.TrimSpace(logContent)
	if trimmed == "" {
		return nil // 旧实现：若为空完全不加入 items 列表 (导致漏项误报 HEALTHY)
	}
	lines := strings.Split(trimmed, "\n")
	lastLine := strings.TrimSpace(lines[len(lines)-1])
	if lastLine != "" {
		// 旧实现：只要末行非空，无条件赋值 Level: "OK"
		return &CheckItem{
			Level:    "OK",
			Category: "OPS",
			Name:     "最近心跳巡检",
			Detail:   lastLine,
		}
	}
	return nil
}

// ----------------------------------------------------------------------------
// 一、旧实现缺陷反向复现测试
// ----------------------------------------------------------------------------

func TestCheckHeartbeat_LegacyBugReproduction(t *testing.T) {
	now := time.Now().UTC()

	// 场景 1: 失败输出 [FAIL 1] bar stale
	failLog := "[heartbeat] 监控池 (code-default): [\"SNDK\", \"SPCX\"]\n[FAIL 1] SNDK: bar stale 240min\nError: heartbeat check failed (1 problems): SNDK: bar stale 240min"
	// 旧逻辑真实执行: 只要末行非空，误判为 OK
	oldItemFail := legacyEvaluateHeartbeat(failLog)
	if oldItemFail == nil || oldItemFail.Level != "OK" {
		t.Fatal("旧逻辑预期将失败末行误判为 OK")
	}
	// 新实现评估: 必须判定为 CRIT
	newItemFail := EvaluateHeartbeatStatus(HeartbeatEvaluationInput{
		FileExists: true,
		MTime:      now.Unix(),
		LogTail:    failLog,
		Now:        now,
	})
	if newItemFail.Level != "CRIT" {
		t.Fatalf("新逻辑必须拦截失败记录为 CRIT，实际得到: %s", newItemFail.Level)
	}

	// 场景 2: 旧成功后紧跟新失败 [FAIL 1] Gate stale
	oldOkNewFailLog := "[OK] 2026-10-19 12:00:00\n[FAIL 1] Gate stale"
	oldItemOkFail := legacyEvaluateHeartbeat(oldOkNewFailLog)
	if oldItemOkFail == nil || oldItemOkFail.Level != "OK" {
		t.Fatal("旧逻辑预期将包含失败行的末行误判为 OK")
	}
	newItemOkFail := EvaluateHeartbeatStatus(HeartbeatEvaluationInput{
		FileExists: true,
		MTime:      now.Unix(),
		LogTail:    oldOkNewFailLog,
		Now:        now,
	})
	if newItemOkFail.Level != "CRIT" || !strings.Contains(newItemOkFail.Detail, "覆盖旧成功") {
		t.Fatalf("新逻辑必须判定为 CRIT 且指出覆盖旧成功，实际: %s, %s", newItemOkFail.Level, newItemOkFail.Detail)
	}

	// 场景 3: 时间戳来自未来
	futureLog := fmt.Sprintf("[OK] %s", now.Add(2*time.Hour).Format("2006-01-02 15:04:05"))
	oldItemFuture := legacyEvaluateHeartbeat(futureLog)
	if oldItemFuture == nil || oldItemFuture.Level != "OK" {
		t.Fatal("旧逻辑预期将未来时间戳误判为 OK")
	}
	newItemFuture := EvaluateHeartbeatStatus(HeartbeatEvaluationInput{
		FileExists: true,
		MTime:      now.Unix(),
		LogTail:    futureLog,
		Now:        now,
	})
	if newItemFuture.Level != "CRIT" || !strings.Contains(newItemFuture.Detail, "来自未来") {
		t.Fatalf("新逻辑必须拦截未来时间为 CRIT，实际: Level=%s, Detail=%s", newItemFuture.Level, newItemFuture.Detail)
	}

	// 场景 4: 日志文件缺失 / 空白
	oldItemMissing := legacyEvaluateHeartbeat("")
	if oldItemMissing != nil {
		t.Fatal("旧逻辑在日志缺失时直接跳过 item 生成，导致漏项误报 HEALTHY")
	}
	newItemMissing := EvaluateHeartbeatStatus(HeartbeatEvaluationInput{
		FileExists: false,
		Now:        now,
	})
	if newItemMissing.Level != "CRIT" || !strings.Contains(newItemMissing.Detail, "缺失") {
		t.Fatalf("新逻辑必须在日志缺失时强制生成 CRIT，实际: Level=%s, Detail=%s", newItemMissing.Level, newItemMissing.Detail)
	}
}

// ----------------------------------------------------------------------------
// 二、真实入口端到端多场景验证
// ----------------------------------------------------------------------------

func TestRunRemoteCheck_EndToEndScenarios(t *testing.T) {
	cfg := &config.Config{}
	now := time.Now().UTC()

	t.Run("1_CaseHealthy_FreshOk", func(t *testing.T) {
		tsStr := now.Add(-1 * time.Minute).Format("2006-01-02 15:04:05")
		healthyLog := fmt.Sprintf("[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[OK] %s\n", tsStr)
		probeOut := buildMockRemoteProbeOutput(true, now.Unix(), healthyLog, now)
		runner := &fakeSSHCommandRunner{output: probeOut}

		var exitCode int
		out := captureStdout(func() {
			var err error
			exitCode, err = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true}, runner, now)
			if err != nil {
				t.Fatalf("runRemoteCheckWithRunner 失败: %v", err)
			}
		})

		if exitCode != 0 {
			t.Fatalf("健康巡检必须退出 0，实际退出码: %d", exitCode)
		}
		if !strings.Contains(out, "[HEALTHY]") {
			t.Fatalf("健康巡检输出必须为 [HEALTHY]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, "正常: "+tsStr) {
			t.Fatalf("输出中必须包含正常更新时间戳，实际输出:\n%s", out)
		}
	})

	t.Run("2_CaseLatestRunFail_PropagatesCriticalAndExitCode", func(t *testing.T) {
		failLog := "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[FAIL 1] CRWV: equity stale 120min\nError: heartbeat check failed (1 problems): CRWV: equity stale 120min\n"
		probeOut := buildMockRemoteProbeOutput(true, now.Unix(), failLog, now)
		runner := &fakeSSHCommandRunner{output: probeOut}

		var exitCode int
		out := captureStdout(func() {
			var err error
			exitCode, err = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true}, runner, now)
			if err != nil {
				t.Fatalf("runRemoteCheckWithRunner 失败: %v", err)
			}
		})

		if exitCode != 1 {
			t.Fatalf("巡检失败在 --strict 下必须退出 1，实际退出码: %d", exitCode)
		}
		if !strings.Contains(out, "[CRITICAL]") {
			t.Fatalf("巡检失败总体状态必须为 [CRITICAL]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, "巡检失败") || !strings.Contains(out, "CRWV: equity stale 120min") {
			t.Fatalf("输出必须携带失败上下文，实际输出:\n%s", out)
		}
	})

	t.Run("3_CaseOldOkFollowedByNewFail_NeverMaskedByOldOk", func(t *testing.T) {
		oldTsStr := now.Add(-15 * time.Minute).Format("2006-01-02 15:04:05")
		mixedLog := fmt.Sprintf("[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[OK] %s\n[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[FAIL 1] CRWV: Gate stale\nError: heartbeat check failed (1 problems): CRWV: Gate stale\n", oldTsStr)
		probeOut := buildMockRemoteProbeOutput(true, now.Unix(), mixedLog, now)
		runner := &fakeSSHCommandRunner{output: probeOut}

		var exitCode int
		out := captureStdout(func() {
			var err error
			exitCode, err = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true}, runner, now)
			if err != nil {
				t.Fatalf("runRemoteCheckWithRunner 失败: %v", err)
			}
		})

		if exitCode != 1 {
			t.Fatalf("最新失败绝不能被旧 OK 覆盖，--strict 必须退出 1，实际: %d", exitCode)
		}
		if !strings.Contains(out, "[CRITICAL]") {
			t.Fatalf("最新失败总体状态必须为 [CRITICAL]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, "覆盖旧成功") {
			t.Fatalf("输出必须明确指出新一轮失败覆盖旧成功，实际输出:\n%s", out)
		}
	})

	t.Run("4_CaseStaleWarning_15mTo60m", func(t *testing.T) {
		tsStr := now.Add(-25 * time.Minute).Format("2006-01-02 15:04:05")
		staleLog := fmt.Sprintf("[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[OK] %s\n", tsStr)
		probeOut := buildMockRemoteProbeOutput(true, now.Add(-25*time.Minute).Unix(), staleLog, now)
		runner := &fakeSSHCommandRunner{output: probeOut}

		var exitCode int
		out := captureStdout(func() {
			var err error
			exitCode, err = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: false}, runner, now)
			if err != nil {
				t.Fatalf("runRemoteCheckWithRunner 失败: %v", err)
			}
		})

		if exitCode != 0 {
			t.Fatalf("非 strict 模式且仅 WARN 退出码为 0，实际: %d", exitCode)
		}
		if !strings.Contains(out, "[DEGRADED]") {
			t.Fatalf("停更 25 分钟时总体评级必须为 [DEGRADED]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, fmt.Sprintf("心跳停更: %s (已停更 25.0 分钟", tsStr)) {
			t.Fatalf("必须包含停更警告，实际输出:\n%s", out)
		}
	})

	t.Run("5_CaseSevereStaleCritical_Over60m", func(t *testing.T) {
		tsStr := now.Add(-180 * time.Minute).Format("2006-01-02 15:04:05")
		severeStaleLog := fmt.Sprintf("[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[OK] %s\n", tsStr)
		probeOut := buildMockRemoteProbeOutput(true, now.Add(-180*time.Minute).Unix(), severeStaleLog, now)
		runner := &fakeSSHCommandRunner{output: probeOut}

		var exitCode int
		out := captureStdout(func() {
			var err error
			exitCode, err = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true}, runner, now)
			if err != nil {
				t.Fatalf("runRemoteCheckWithRunner 失败: %v", err)
			}
		})

		if exitCode != 1 {
			t.Fatalf("严重停更超过 60 分钟在 --strict 下必须退出 1，实际: %d", exitCode)
		}
		if !strings.Contains(out, "[CRITICAL]") {
			t.Fatalf("严重停更评级必须为 [CRITICAL]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, fmt.Sprintf("心跳严重停更: %s (已停更 180.0 分钟", tsStr)) {
			t.Fatalf("必须包含严重过期提示，实际输出:\n%s", out)
		}
	})

	t.Run("6_CaseMissingLog_MustNotBeSkipped", func(t *testing.T) {
		probeOut := buildMockRemoteProbeOutput(false, 0, "", now)
		runner := &fakeSSHCommandRunner{output: probeOut}

		var exitCode int
		out := captureStdout(func() {
			var err error
			exitCode, err = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true}, runner, now)
			if err != nil {
				t.Fatalf("runRemoteCheckWithRunner 失败: %v", err)
			}
		})

		if exitCode != 1 {
			t.Fatalf("日志缺失必须退出 1，实际: %d", exitCode)
		}
		if !strings.Contains(out, "[CRITICAL]") {
			t.Fatalf("日志缺失时评级必须为 [CRITICAL]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, "心跳日志缺失") {
			t.Fatalf("输出中必须明确指出心跳日志缺失，实际输出:\n%s", out)
		}
	})

	t.Run("7_CaseEmptyLog_TreatedAsCritical", func(t *testing.T) {
		probeOut := buildMockRemoteProbeOutput(true, now.Unix(), "", now)
		runner := &fakeSSHCommandRunner{output: probeOut}

		var exitCode int
		out := captureStdout(func() {
			var err error
			exitCode, err = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true}, runner, now)
			if err != nil {
				t.Fatalf("runRemoteCheckWithRunner 失败: %v", err)
			}
		})

		if exitCode != 1 {
			t.Fatalf("日志为空必须退出 1，实际: %d", exitCode)
		}
		if !strings.Contains(out, "[CRITICAL]") {
			t.Fatalf("日志为空评级必须为 [CRITICAL]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, "心跳日志为空 (0 字节, 无巡检记录)") {
			t.Fatalf("输出中必须明确指出日志为空，实际输出:\n%s", out)
		}
	})

	t.Run("8_CaseFutureTimestamp_Rejected", func(t *testing.T) {
		tsStr := now.Add(2 * time.Hour).Format("2006-01-02 15:04:05")
		futureLog := fmt.Sprintf("[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[OK] %s\n", tsStr)
		probeOut := buildMockRemoteProbeOutput(true, now.Unix(), futureLog, now)
		runner := &fakeSSHCommandRunner{output: probeOut}

		var exitCode int
		out := captureStdout(func() {
			var err error
			exitCode, err = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true}, runner, now)
			if err != nil {
				t.Fatalf("runRemoteCheckWithRunner 失败: %v", err)
			}
		})

		if exitCode != 1 {
			t.Fatalf("未来时间必须退出 1，实际: %d", exitCode)
		}
		if !strings.Contains(out, "[CRITICAL]") {
			t.Fatalf("未来时间评级必须为 [CRITICAL]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, "心跳时间来自未来") {
			t.Fatalf("输出中必须明确指出时间来自未来，实际输出:\n%s", out)
		}
	})

	t.Run("9_CaseInvalidTimestampFormat", func(t *testing.T) {
		badLog := "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[OK] NOT_A_DATE_STRING\n"
		probeOut := buildMockRemoteProbeOutput(true, now.Unix(), badLog, now)
		runner := &fakeSSHCommandRunner{output: probeOut}

		var exitCode int
		out := captureStdout(func() {
			var err error
			exitCode, err = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true}, runner, now)
			if err != nil {
				t.Fatalf("runRemoteCheckWithRunner 失败: %v", err)
			}
		})

		if exitCode != 1 {
			t.Fatalf("非法时间格式必须退出 1，实际: %d", exitCode)
		}
		if !strings.Contains(out, "[CRITICAL]") {
			t.Fatalf("非法时间格式必须为 [CRITICAL]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, "心跳时间戳格式非法或损坏") {
			t.Fatalf("必须指出格式非法或损坏，实际输出:\n%s", out)
		}
	})

	t.Run("10_CaseUnknownLogFormat", func(t *testing.T) {
		unknownLog := "some random weird text without standard markers\njust random text\n"
		probeOut := buildMockRemoteProbeOutput(true, now.Unix(), unknownLog, now)
		runner := &fakeSSHCommandRunner{output: probeOut}

		var exitCode int
		out := captureStdout(func() {
			var err error
			exitCode, err = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: false}, runner, now)
			if err != nil {
				t.Fatalf("runRemoteCheckWithRunner 失败: %v", err)
			}
		})

		if exitCode != 0 {
			t.Fatalf("非 strict 下 WARN 退出码为 0，实际: %d", exitCode)
		}
		if !strings.Contains(out, "[DEGRADED]") {
			t.Fatalf("未知格式评级必须为 [DEGRADED]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, "心跳日志格式未知或不完整") {
			t.Fatalf("必须指出格式未知，实际输出:\n%s", out)
		}
	})

	t.Run("11_CaseCorruptStateFilePanic", func(t *testing.T) {
		panicLog := "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\nthread 'main' panicked at bins/xnlh-ops/src/heartbeat.rs:188:14: corrupt state file\nstack backtrace:\n"
		probeOut := buildMockRemoteProbeOutput(true, now.Unix(), panicLog, now)
		runner := &fakeSSHCommandRunner{output: probeOut}

		var exitCode int
		out := captureStdout(func() {
			var err error
			exitCode, err = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true}, runner, now)
			if err != nil {
				t.Fatalf("runRemoteCheckWithRunner 失败: %v", err)
			}
		})

		if exitCode != 1 {
			t.Fatalf("panic 堆栈必须退出 1，实际: %d", exitCode)
		}
		if !strings.Contains(out, "[CRITICAL]") {
			t.Fatalf("panic 评级必须为 [CRITICAL]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, "巡检失败") || !strings.Contains(out, "panicked at") {
			t.Fatalf("必须捕获 panic 错误输出，实际输出:\n%s", out)
		}
	})

	t.Run("12_CaseSSHRunError", func(t *testing.T) {
		runner := &fakeSSHCommandRunner{err: fmt.Errorf("ssh connection refused")}

		var exitCode int
		var err error
		_ = captureStdout(func() {
			exitCode, err = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true}, runner, now)
		})

		if err == nil {
			t.Fatal("SSH 探针执行失败时必须返回非空 error")
		}
		if exitCode != 1 {
			t.Fatalf("SSH 探针失败退出码必须为 1，实际: %d", exitCode)
		}
	})

	t.Run("13_CaseJSONOutputContract", func(t *testing.T) {
		tsStr := now.Add(-1 * time.Minute).Format("2006-01-02 15:04:05")
		healthyLog := fmt.Sprintf("[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[OK] %s\n", tsStr)
		probeOut := buildMockRemoteProbeOutput(true, now.Unix(), healthyLog, now)
		runner := &fakeSSHCommandRunner{output: probeOut}

		out := captureStdout(func() {
			_, _ = runRemoteCheckWithRunner(cfg, CheckOptions{JSON: true}, runner, now)
		})

		if !strings.Contains(out, `"overall_status": "HEALTHY"`) {
			t.Fatalf("JSON 输出必须包含 HEALTHY 状态，实际输出:\n%s", out)
		}
		if !strings.Contains(out, `"name": "最近心跳巡检"`) {
			t.Fatalf("JSON 输出必须包含心跳巡检项，实际输出:\n%s", out)
		}
	})
}

// ----------------------------------------------------------------------------
// 三、Codex 集中预审 R1–R3 边界与反例固化
// ----------------------------------------------------------------------------

func TestCodexHeartbeatReviewEdges(t *testing.T) {
	now := time.Date(2026, 10, 19, 13, 0, 0, 0, time.UTC)
	ok := "[OK] " + now.Add(-time.Minute).Format("2006-01-02 15:04:05")

	// 1. 纯评估 R1 & R3 边界用例
	t.Run("R1_R3_EvaluationEdges", func(t *testing.T) {
		cases := []struct {
			name        string
			log         string
			expectLevel string
			expectSub   string
		}{
			{
				name:        "unfinished_new_run",
				log:         ok + "\n[heartbeat] 监控池 (pool_symbols): [CRWV]",
				expectLevel: "WARN",
				expectSub:   "巡检进行中",
			},
			{
				name:        "unknown_after_ok",
				log:         ok + "\nUNRECOGNIZED NEW RUN FAILURE",
				expectLevel: "CRIT",
				expectSub:   "新一轮失败覆盖旧成功",
			},
			{
				name:        "unknown_nonfail_after_ok",
				log:         ok + "\nUNRECOGNIZED NEW RUN FOOBAR",
				expectLevel: "WARN",
				expectSub:   "存在未知后续输出",
			},
			{
				name:        "inline_ok_in_failure",
				log:         "[FAIL 1] bad state containing [OK] " + now.Format("2006-01-02 15:04:05"),
				expectLevel: "CRIT",
				expectSub:   "巡检失败",
			},
			{
				name:        "future_30s",
				log:         "[OK] " + now.Add(30*time.Second).Format("2006-01-02 15:04:05"),
				expectLevel: "CRIT",
				expectSub:   "来自未来",
			},
			{
				name:        "future_1s",
				log:         "[OK] " + now.Add(1*time.Second).Format("2006-01-02 15:04:05"),
				expectLevel: "CRIT",
				expectSub:   "来自未来",
			},
			{
				name:        "now_exact",
				log:         "[OK] " + now.Format("2006-01-02 15:04:05"),
				expectLevel: "OK",
				expectSub:   "正常:",
			},
			{
				name:        "invalid_timestamp_suffix",
				log:         "[OK] " + now.Format("2006-01-02 15:04:05") + "MALFORMED",
				expectLevel: "CRIT",
				expectSub:   "格式非法或损坏",
			},
			{
				name:        "recovery_new_success_covers_old_failure",
				log:         "[heartbeat] 监控池: [CRWV]\n[FAIL 1] CRWV: error\n[heartbeat] 监控池: [CRWV]\n[OK] " + now.Add(-time.Minute).Format("2006-01-02 15:04:05"),
				expectLevel: "OK",
				expectSub:   "正常:",
			},
		}

		for _, tc := range cases {
			item := EvaluateHeartbeatStatus(HeartbeatEvaluationInput{
				FileExists: true,
				MTime:      now.Unix(),
				LogTail:    tc.log,
				Now:        now,
			})
			if item.Level != tc.expectLevel {
				t.Errorf("[%s] 期望 Level=%s，实际 Level=%s (Detail=%s)", tc.name, tc.expectLevel, item.Level, item.Detail)
			}
			if !strings.Contains(item.Detail, tc.expectSub) {
				t.Errorf("[%s] 详情未包含预期子串 '%s'，实际: %s", tc.name, tc.expectSub, item.Detail)
			}
		}
	})

	// 2. R2 远端探针解码错误与数据损坏拦截 (绝不回退至旧 HEARTBEAT 洗白)
	t.Run("R2_RemoteProtocolDecodeAndFallbackEdges", func(t *testing.T) {
		cfg := &config.Config{}
		output := buildMockRemoteProbeOutput(true, now.Unix(), ok, now)
		goodEncoded := base64.StdEncoding.EncodeToString([]byte(ok))

		// 2.1 非法 Base64 -> 必须拦截为 CRITICAL，不能被旧 HEARTBEAT 洗白
		badBase64 := strings.Replace(output, "HB_TAIL_B64:"+goodEncoded, "HB_TAIL_B64:%%%CORRUPT%%%", 1)
		var codeBad int
		var errBad error
		renderedBad := captureStdout(func() {
			codeBad, errBad = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true, JSON: true}, &fakeSSHCommandRunner{output: badBase64}, now)
		})
		if errBad != nil {
			t.Fatalf("runRemoteCheckWithRunner 不应返回错误: %v", errBad)
		}
		if codeBad != 1 {
			t.Fatalf("Base64 损坏在 --strict 下退出码必须为 1，实际: %d", codeBad)
		}
		if strings.Contains(renderedBad, `"overall_status": "HEALTHY"`) {
			t.Fatalf("Base64 损坏绝不能报告 HEALTHY，实际输出:\n%s", renderedBad)
		}
		if !strings.Contains(renderedBad, `"overall_status": "CRITICAL"`) {
			t.Fatalf("Base64 损坏必须报告 CRITICAL，实际输出:\n%s", renderedBad)
		}

		// 2.2 状态为 OK 但载荷为空 -> 必须拦截为 CRITICAL
		emptyBase64 := strings.Replace(output, "HB_TAIL_B64:"+goodEncoded, "HB_TAIL_B64:", 1)
		var codeEmpty int
		var errEmpty error
		renderedEmpty := captureStdout(func() {
			codeEmpty, errEmpty = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true, JSON: true}, &fakeSSHCommandRunner{output: emptyBase64}, now)
		})
		if errEmpty != nil {
			t.Fatalf("runRemoteCheckWithRunner 不应返回错误: %v", errEmpty)
		}
		if codeEmpty != 1 {
			t.Fatalf("新协议空 Base64 载荷在 --strict 下退出码必须为 1，实际: %d", codeEmpty)
		}
		if strings.Contains(renderedEmpty, `"overall_status": "HEALTHY"`) {
			t.Fatalf("新协议空 Base64 载荷绝不能报告 HEALTHY，实际输出:\n%s", renderedEmpty)
		}

		// 2.3 远端明确采集读取错误 (TAIL_FAILED / PERMISSION_DENIED) -> 必须正确透传并拦截
		tailFailedOutput := buildMockRemoteProbeOutputFull(true, "TAIL_FAILED", now.Unix(), "tail: error reading file", "", now)
		var codeTailFail int
		renderedTailFail := captureStdout(func() {
			codeTailFail, _ = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true, JSON: true}, &fakeSSHCommandRunner{output: tailFailedOutput}, now)
		})
		if codeTailFail != 1 {
			t.Fatalf("远端读取失败在 --strict 下必须退出 1，实际: %d", codeTailFail)
		}
		if !strings.Contains(renderedTailFail, "远端读取心跳日志失败 (TAIL_FAILED)") {
			t.Fatalf("必须透传远端读取失败原因，实际输出:\n%s", renderedTailFail)
		}

		// 2.4 真正的旧协议兼容性正例 (新字段完全缺席，仅存在 HEARTBEAT 单行)
		legacyOkOutput := fmt.Sprintf(`SVC_REAL:active
SVC_DASH:active
SVC_MKT:active
TBL_TRADES:20
TBL_EQUITY:100
TBL_SNAPS:5
TBL_SIGNALS:10
BREAKER:0
REASON:
EQ_ROW:%s|785.76|0
BREADTH_STATE:{"state":"OFF","b_now":0.15,"b_ref_7d":0.20}
ACTIVE_POOL:CRWV,GME,HIMS,SAMSUNG,SOXL
SYS_DISK:45%%%%
SYS_MEM:1200MB/3900MB (30.8%%%%)
SYS_UPTIME:up 3 days, 4 hours
LATEST_TRADE:2026-09-28 14:00:00
HEARTBEAT:%s
`, time.Now().UTC().Add(-time.Minute).Format("2006-01-02 15:04:05"), ok)

		var codeLegacy int
		renderedLegacy := captureStdout(func() {
			codeLegacy, _ = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true, JSON: true}, &fakeSSHCommandRunner{output: legacyOkOutput}, now)
		})
		if codeLegacy != 0 {
			t.Fatalf("真正旧协议新鲜成功在 --strict 下退出码必须为 0，实际: %d", codeLegacy)
		}
		if !strings.Contains(renderedLegacy, `"overall_status": "HEALTHY"`) {
			t.Fatalf("真正旧协议新鲜成功必须报告 HEALTHY，实际输出:\n%s", renderedLegacy)
		}

		// 2.5 真正的旧协议失败负例 (仅存在 HEARTBEAT 单行且为失败)
		legacyFailOutput := fmt.Sprintf(`SVC_REAL:active
SVC_DASH:active
SVC_MKT:active
TBL_TRADES:20
TBL_EQUITY:100
TBL_SNAPS:5
TBL_SIGNALS:10
BREAKER:0
REASON:
EQ_ROW:%s|785.76|0
BREADTH_STATE:{"state":"OFF","b_now":0.15,"b_ref_7d":0.20}
ACTIVE_POOL:CRWV,GME,HIMS,SAMSUNG,SOXL
SYS_DISK:45%%%%
SYS_MEM:1200MB/3900MB (30.8%%%%)
SYS_UPTIME:up 3 days, 4 hours
LATEST_TRADE:2026-09-28 14:00:00
HEARTBEAT:[FAIL 1] Gate stale
`, time.Now().UTC().Add(-time.Minute).Format("2006-01-02 15:04:05"))

		var codeLegacyFail int
		renderedLegacyFail := captureStdout(func() {
			codeLegacyFail, _ = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true, JSON: true}, &fakeSSHCommandRunner{output: legacyFailOutput}, now)
		})
		if codeLegacyFail != 1 {
			t.Fatalf("真正旧协议失败在 --strict 下退出码必须为 1，实际: %d", codeLegacyFail)
		}
		if !strings.Contains(renderedLegacyFail, `"overall_status": "CRITICAL"`) {
			t.Fatalf("真正旧协议失败必须报告 CRITICAL，实际输出:\n%s", renderedLegacyFail)
		}

		// 2.6 新协议未知采集状态 -> 必须拦截为 CRITICAL
		unknownStatusOutput := buildMockRemoteProbeOutputFull(true, "UNKNOWN_STATUS", now.Unix(), "", ok, now)
		var codeUnknownStatus int
		renderedUnknownStatus := captureStdout(func() {
			codeUnknownStatus, _ = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true, JSON: true}, &fakeSSHCommandRunner{output: unknownStatusOutput}, now)
		})
		if codeUnknownStatus != 1 {
			t.Fatalf("新协议未知状态在 --strict 下退出码必须为 1，实际: %d", codeUnknownStatus)
		}
		if strings.Contains(renderedUnknownStatus, `"overall_status": "HEALTHY"`) {
			t.Fatalf("新协议未知状态绝不能报告 HEALTHY，实际输出:\n%s", renderedUnknownStatus)
		}
		if !strings.Contains(renderedUnknownStatus, "新协议心跳状态未知或残缺") {
			t.Fatalf("必须提示新协议状态未知或残缺，实际输出:\n%s", renderedUnknownStatus)
		}

		// 2.7 新协议状态为 EMPTY 但存在有效载荷 (状态矛盾) -> 必须拦截为 CRITICAL
		emptyWithPayloadOutput := buildMockRemoteProbeOutputFull(true, "EMPTY", now.Unix(), "", ok, now)
		var codeEmptyWithPayload int
		renderedEmptyWithPayload := captureStdout(func() {
			codeEmptyWithPayload, _ = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true, JSON: true}, &fakeSSHCommandRunner{output: emptyWithPayloadOutput}, now)
		})
		if codeEmptyWithPayload != 1 {
			t.Fatalf("状态矛盾 (EMPTY 但有载荷) 在 --strict 下退出码必须为 1，实际: %d", codeEmptyWithPayload)
		}
		if strings.Contains(renderedEmptyWithPayload, `"overall_status": "HEALTHY"`) {
			t.Fatalf("状态矛盾绝不能报告 HEALTHY，实际输出:\n%s", renderedEmptyWithPayload)
		}
		if !strings.Contains(renderedEmptyWithPayload, "新协议心跳状态矛盾") {
			t.Fatalf("必须指出状态矛盾，实际输出:\n%s", renderedEmptyWithPayload)
		}

		// 2.8 所有 HB_* 键存在但值均为空 (残缺新协议)，同时旧 HEARTBEAT 包含有效 OK -> 严禁降级为旧协议洗白
		allEmptyLines := strings.Split(output, "\n")
		for i, line := range allEmptyLines {
			if strings.HasPrefix(line, "HB_") {
				allEmptyLines[i] = strings.SplitN(line, ":", 2)[0] + ":"
			}
		}
		emptyKeysOutput := strings.Join(allEmptyLines, "\n")
		var codeEmptyKeys int
		renderedEmptyKeys := captureStdout(func() {
			codeEmptyKeys, _ = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true, JSON: true}, &fakeSSHCommandRunner{output: emptyKeysOutput}, now)
		})
		if codeEmptyKeys != 1 {
			t.Fatalf("所有新键存在但为空在 --strict 下退出码必须为 1，实际: %d", codeEmptyKeys)
		}
		if strings.Contains(renderedEmptyKeys, `"overall_status": "HEALTHY"`) {
			t.Fatalf("新键残缺绝不能借旧 HEARTBEAT 报告 HEALTHY，实际输出:\n%s", renderedEmptyKeys)
		}

		// 2.9 时钟接线对照：响应后取时 (zero clock) 与请求前提前时钟 (non-zero clock)
		// 模拟远端在 SSH 期间产出最新心跳 (以当前真实时刻为准)
		nowCurrent := time.Now().UTC()
		freshOk := "[OK] " + nowCurrent.Format("2006-01-02 15:04:05")
		healthyCurrent := buildMockRemoteProbeOutput(true, nowCurrent.Unix(), freshOk, nowCurrent)

		// 提前 5 秒的非零时钟 (模拟请求前时钟): 相对响应中的当前秒判定为未来时间 -> 退出 1
		var codePreClock int
		renderedPreClock := captureStdout(func() {
			codePreClock, _ = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true, JSON: true}, &fakeSSHCommandRunner{output: healthyCurrent}, nowCurrent.Add(-5*time.Second))
		})
		if codePreClock != 1 || !strings.Contains(renderedPreClock, "心跳时间来自未来") {
			t.Fatalf("提前时钟必须拦截为来自未来 CRIT，实际 code=%d, 输出:\n%s", codePreClock, renderedPreClock)
		}

		// 响应后采样时钟 (零值 clock): 采样在 SSH 之后，不产生未来错误 -> 退出 0
		var codePostClock int
		renderedPostClock := captureStdout(func() {
			codePostClock, _ = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true, JSON: true}, &fakeSSHCommandRunner{output: healthyCurrent}, time.Time{})
		})
		if codePostClock != 0 || strings.Contains(renderedPostClock, "心跳时间来自未来") {
			t.Fatalf("响应后采样时钟绝不能产生未来错误，实际 code=%d, 输出:\n%s", codePostClock, renderedPostClock)
		}
	})
}

// ----------------------------------------------------------------------------
// 四、本地受控 Fixture 执行真实采集脚本片段验证 (复用生产脚本同源函数)
// ----------------------------------------------------------------------------

func TestRemoteHeartbeatBashSnippet_LocalFixture(t *testing.T) {
	tempDir := t.TempDir()

	runSnippet := func(filePath string, envPrefix string) map[string]string {
		cmdStr := fmt.Sprintf(`%s
%s
echo "HB_EXISTS:$HB_EXISTS"
echo "HB_STATUS:$HB_STATUS"
echo "HB_READ_ERR:$HB_READ_ERR"
echo "HB_TAIL_B64:$HB_TAIL_B64"
echo "HEARTBEAT:$HEARTBEAT"
`, envPrefix, HeartbeatRemoteScriptSnippet(filePath))

		cmd := exec.Command("bash", "-c", cmdStr)
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("bash 执行失败: %v, 输出: %s", err, string(out))
		}
		lines := strings.Split(string(out), "\n")
		res := make(map[string]string)
		for _, l := range lines {
			l = strings.TrimSpace(l)
			if idx := strings.Index(l, ":"); idx != -1 {
				res[l[:idx]] = l[idx+1:]
			}
		}
		return res
	}

	// 1. 文件不存在
	t.Run("Snippet_FileNotFound", func(t *testing.T) {
		res := runSnippet(filepath.Join(tempDir, "non_existent.log"), "")
		if res["HB_EXISTS"] != "0" || res["HB_STATUS"] != "NOT_FOUND" {
			t.Fatalf("文件不存在预期 HB_EXISTS=0, HB_STATUS=NOT_FOUND，实际: %v", res)
		}
	})

	// 2. 文件为空 (0 字节)
	t.Run("Snippet_EmptyFile", func(t *testing.T) {
		emptyPath := filepath.Join(tempDir, "empty.log")
		if err := os.WriteFile(emptyPath, []byte(""), 0644); err != nil {
			t.Fatal(err)
		}
		res := runSnippet(emptyPath, "")
		if res["HB_EXISTS"] != "1" || res["HB_STATUS"] != "EMPTY" {
			t.Fatalf("空文件预期 HB_EXISTS=1, HB_STATUS=EMPTY，实际: %v", res)
		}
	})

	// 3. 文件正常多行
	t.Run("Snippet_ValidFile", func(t *testing.T) {
		validPath := filepath.Join(tempDir, "valid.log")
		content := "[heartbeat] 监控池: [CRWV]\n[OK] 2026-10-19 12:00:00\n"
		if err := os.WriteFile(validPath, []byte(content), 0644); err != nil {
			t.Fatal(err)
		}
		res := runSnippet(validPath, "")
		if res["HB_EXISTS"] != "1" || res["HB_STATUS"] != "OK" {
			t.Fatalf("正常文件预期 HB_EXISTS=1, HB_STATUS=OK，实际: %v", res)
		}
		dec, err := base64.StdEncoding.DecodeString(res["HB_TAIL_B64"])
		if err != nil {
			t.Fatalf("Base64 解码失败: %v", err)
		}
		if string(dec) != strings.TrimSpace(content) {
			t.Fatalf("解码内容不匹配，实际: %q", string(dec))
		}
		if res["HEARTBEAT"] != "[OK] 2026-10-19 12:00:00" {
			t.Fatalf("HEARTBEAT 单行不匹配，实际: %q", res["HEARTBEAT"])
		}
	})

	// 4. 文件不可读 (000 权限)
	t.Run("Snippet_PermissionDenied", func(t *testing.T) {
		unreadablePath := filepath.Join(tempDir, "unreadable.log")
		if err := os.WriteFile(unreadablePath, []byte("secret"), 0000); err != nil {
			t.Fatal(err)
		}
		if os.Geteuid() != 0 {
			res := runSnippet(unreadablePath, "")
			if res["HB_EXISTS"] != "1" || res["HB_STATUS"] != "PERMISSION_DENIED" {
				t.Fatalf("无读权限预期 HB_EXISTS=1, HB_STATUS=PERMISSION_DENIED，实际: %v", res)
			}
		}
	})

	// 5. 编码器异常且输出空内容: 必须捕获非零退出码并清除载荷
	t.Run("Snippet_EncoderFailureWithEmptyOutput", func(t *testing.T) {
		logPath := filepath.Join(tempDir, "encoder_fail_empty.log")
		content := "[OK] 2026-10-19 12:00:00\n[FAIL 1] latest run failed\n"
		if err := os.WriteFile(logPath, []byte(content), 0644); err != nil {
			t.Fatal(err)
		}

		binDir := filepath.Join(tempDir, "bin_empty")
		if err := os.MkdirAll(binDir, 0755); err != nil {
			t.Fatal(err)
		}
		fakeB64 := filepath.Join(binDir, "base64")
		script := `#!/bin/sh
exit 13
`
		if err := os.WriteFile(fakeB64, []byte(script), 0755); err != nil {
			t.Fatal(err)
		}

		res := runSnippet(logPath, fmt.Sprintf(`export PATH="%s:$PATH"`, binDir))
		if res["HB_STATUS"] != "ENCODE_FAILED" {
			t.Fatalf("编码器空输出失败时预期 HB_STATUS=ENCODE_FAILED，实际: %s", res["HB_STATUS"])
		}
		if res["HB_TAIL_B64"] != "" {
			t.Fatalf("编码器失败时载荷必须为空，实际: %s", res["HB_TAIL_B64"])
		}
		if !strings.Contains(res["HB_READ_ERR"], "base64 failed (13)") {
			t.Fatalf("HB_READ_ERR 未包含编码器退出码: %s", res["HB_READ_ERR"])
		}
	})

	// 6. 编码器异常且输出部分合法 Base64: 必须捕获非零退出码并清除载荷
	t.Run("Snippet_EncoderFailureWithPartialOutput", func(t *testing.T) {
		logPath := filepath.Join(tempDir, "encoder_fail_partial.log")
		content := "[OK] 2026-10-19 12:00:00\n[FAIL 1] latest run failed\n"
		if err := os.WriteFile(logPath, []byte(content), 0644); err != nil {
			t.Fatal(err)
		}

		binDir := filepath.Join(tempDir, "bin_partial")
		if err := os.MkdirAll(binDir, 0755); err != nil {
			t.Fatal(err)
		}
		fakeB64 := filepath.Join(binDir, "base64")
		script := `#!/bin/sh
printf "%s" "W09LXSAyMDI2LTEwLTE5IDEyOjAwOjAw"
exit 13
`
		if err := os.WriteFile(fakeB64, []byte(script), 0755); err != nil {
			t.Fatal(err)
		}

		res := runSnippet(logPath, fmt.Sprintf(`export PATH="%s:$PATH"`, binDir))
		if res["HB_STATUS"] != "ENCODE_FAILED" {
			t.Fatalf("编码器失败时预期 HB_STATUS=ENCODE_FAILED，实际: %s", res["HB_STATUS"])
		}
		if res["HB_TAIL_B64"] != "" {
			t.Fatalf("编码器失败时部分载荷必须清空，实际残留: %s", res["HB_TAIL_B64"])
		}
		if !strings.Contains(res["HB_READ_ERR"], "base64 failed (13)") {
			t.Fatalf("HB_READ_ERR 未包含编码器退出码: %s", res["HB_READ_ERR"])
		}
	})

	// 7. 规范化步骤 (tr) 异常且输出部分内容: 必须捕获非零退出码并清除载荷
	t.Run("Snippet_NormaliseFailureWithPartialOutput", func(t *testing.T) {
		logPath := filepath.Join(tempDir, "norm_fail_partial.log")
		content := "[OK] 2026-10-19 12:00:00\n[FAIL 1] latest run failed\n"
		if err := os.WriteFile(logPath, []byte(content), 0644); err != nil {
			t.Fatal(err)
		}

		stub := `tr() { printf "%s" "W09LXSAyMDI2LTEwLTE5IDEyOjAwOjAw"; return 17; }`
		res := runSnippet(logPath, stub)
		if res["HB_STATUS"] != "ENCODE_FAILED" {
			t.Fatalf("规范化步骤失败时预期 HB_STATUS=ENCODE_FAILED，实际: %s", res["HB_STATUS"])
		}
		if res["HB_TAIL_B64"] != "" {
			t.Fatalf("规范化步骤失败时部分载荷必须清空，实际残留: %s", res["HB_TAIL_B64"])
		}
		if !strings.Contains(res["HB_READ_ERR"], "normalise failed (17)") {
			t.Fatalf("HB_READ_ERR 未包含规范化退出码: %s", res["HB_READ_ERR"])
		}
	})

	// 8. 规范化步骤 (tr) 异常且输出空内容: 必须捕获非零退出码并清除载荷
	t.Run("Snippet_NormaliseFailureWithEmptyOutput", func(t *testing.T) {
		logPath := filepath.Join(tempDir, "norm_fail_empty.log")
		content := "[OK] 2026-10-19 12:00:00\n[FAIL 1] latest run failed\n"
		if err := os.WriteFile(logPath, []byte(content), 0644); err != nil {
			t.Fatal(err)
		}

		stub := `tr() { return 17; }`
		res := runSnippet(logPath, stub)
		if res["HB_STATUS"] != "ENCODE_FAILED" {
			t.Fatalf("规范化步骤失败时预期 HB_STATUS=ENCODE_FAILED，实际: %s", res["HB_STATUS"])
		}
		if res["HB_TAIL_B64"] != "" {
			t.Fatalf("规范化步骤失败时载荷必须为空，实际残留: %s", res["HB_TAIL_B64"])
		}
		if !strings.Contains(res["HB_READ_ERR"], "normalise failed (17)") {
			t.Fatalf("HB_READ_ERR 未包含规范化退出码: %s", res["HB_READ_ERR"])
		}
	})

	// 9. 纯只读断言：采集过程中绝不创建任何临时文件
	t.Run("Snippet_NoTemporaryFilesCreated", func(t *testing.T) {
		tmpDir := t.TempDir()
		validPath := filepath.Join(tempDir, "valid_readonly.log")
		content := "[heartbeat] 监控池: [CRWV]\n[OK] 2026-10-19 12:00:00\n"
		if err := os.WriteFile(validPath, []byte(content), 0644); err != nil {
			t.Fatal(err)
		}

		res := runSnippet(validPath, fmt.Sprintf(`export TMPDIR="%s"`, tmpDir))
		if res["HB_STATUS"] != "OK" {
			t.Fatalf("正常文件预期 HB_STATUS=OK，实际: %v", res)
		}
		entries, err := os.ReadDir(tmpDir)
		if err != nil {
			t.Fatal(err)
		}
		if len(entries) != 0 {
			t.Fatalf("巡检采集必须严格为只读，禁止创建临时文件，实际遗留文件数: %d (%v)", len(entries), entries)
		}
	})
}

// ----------------------------------------------------------------------------
// 五、生产包装入口接线回归 (验证生产调用使用响应后采样时钟)
// ----------------------------------------------------------------------------

func TestRunRemoteCheck_ProductionWrapperWiring(t *testing.T) {
	now := time.Now().UTC()
	ok := fmt.Sprintf("[heartbeat] 监控池: [\"CRWV\"]\n[OK] %s\n", now.Format("2006-01-02 15:04:05"))
	healthyOutput := buildMockRemoteProbeOutput(true, now.Unix(), ok, now)

	runner := &fakeSSHCommandRunner{output: healthyOutput}
	cfg := &config.Config{}

	var code int
	rendered := captureStdout(func() {
		code, _ = runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true, JSON: true}, runner, time.Time{})
	})

	if code != 0 {
		t.Fatalf("生产接线 (零值时钟) 预期退出码为 0，实际: %d, 输出:\n%s", code, rendered)
	}
	if strings.Contains(rendered, "心跳时间来自未来") {
		t.Fatalf("生产接线绝不能报告时间来自未来，实际输出:\n%s", rendered)
	}
	if !strings.Contains(rendered, `"overall_status": "HEALTHY"`) {
		t.Fatalf("生产接线预期报告 HEALTHY，实际输出:\n%s", rendered)
	}
}
