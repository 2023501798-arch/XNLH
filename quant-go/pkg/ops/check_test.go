package ops

import (
	"bytes"
	"encoding/base64"
	"fmt"
	"io"
	"os"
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
HB_MTIME:%d
HB_TAIL_B64:%s
HEARTBEAT:%s
`, eqTimeStr, existsStr, hbMTime, b64, lastLine)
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

// ----------------------------------------------------------------------------
// 一、旧实现缺陷反向复现测试
// ----------------------------------------------------------------------------

func TestCheckHeartbeat_LegacyBugReproduction(t *testing.T) {
	now := time.Now().UTC()

	// 场景 1: 失败输出 [FAIL 1] bar stale
	failLog := "[heartbeat] 监控池 (code-default): [\"SNDK\", \"SPCX\"]\n[FAIL 1] SNDK: bar stale 240min\nError: heartbeat check failed (1 problems): SNDK: bar stale 240min"
	// 旧逻辑模拟: tail -n 1 且非空则无脑 Level: "OK"
	oldItemFail := CheckItem{Level: "OK", Category: "OPS", Name: "最近心跳巡检", Detail: "Error: heartbeat check failed (1 problems): SNDK: bar stale 240min"}
	if oldItemFail.Level != "OK" {
		t.Fatal("旧逻辑模拟预期为 OK")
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

	// 场景 2: 过期 60 天的旧 OK 记录
	staleOkLog := "[OK] 2026-08-19 12:00:00"
	newItemStale := EvaluateHeartbeatStatus(HeartbeatEvaluationInput{
		FileExists: true,
		MTime:      now.Unix(),
		LogTail:    staleOkLog,
		Now:        now,
	})
	if newItemStale.Level != "CRIT" || !strings.Contains(newItemStale.Detail, "停更过期") {
		t.Fatalf("新逻辑必须拦截超长过期记录为 CRIT，实际: Level=%s, Detail=%s", newItemStale.Level, newItemStale.Detail)
	}

	// 场景 3: 日志文件缺失
	newItemMissing := EvaluateHeartbeatStatus(HeartbeatEvaluationInput{
		FileExists: false,
		Now:        now,
	})
	if newItemMissing.Level != "CRIT" || !strings.Contains(newItemMissing.Detail, "缺失") {
		t.Fatalf("新逻辑必须在日志缺失时返回 CRIT，实际: Level=%s, Detail=%s", newItemMissing.Level, newItemMissing.Detail)
	}

	// 场景 4: 时间戳来自未来
	futureLog := fmt.Sprintf("[OK] %s", now.Add(2*time.Hour).Format("2006-01-02 15:04:05"))
	newItemFuture := EvaluateHeartbeatStatus(HeartbeatEvaluationInput{
		FileExists: true,
		MTime:      now.Unix(),
		LogTail:    futureLog,
		Now:        now,
	})
	if newItemFuture.Level != "CRIT" || !strings.Contains(newItemFuture.Detail, "来自未来") {
		t.Fatalf("新逻辑必须拦截未来时间戳为 CRIT，实际: Level=%s, Detail=%s", newItemFuture.Level, newItemFuture.Detail)
	}
}

// ----------------------------------------------------------------------------
// 二、真实巡检入口端到端测试 (runRemoteCheckWithRunner 驱动完整流程)
// ----------------------------------------------------------------------------

func TestRunRemoteCheck_EndToEndScenarios(t *testing.T) {
	now := time.Now().UTC()
	cfg := &config.Config{
		TradingDBPath: "/tmp/mock.db",
	}

	t.Run("1_CaseHealthy_FreshOk", func(t *testing.T) {
		tsStr := now.Add(-2 * time.Minute).Format("2006-01-02 15:04:05")
		healthyLog := fmt.Sprintf("[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[WARN] telegram not configured, alert skipped\n[OK] %s\n", tsStr)
		probeOut := buildMockRemoteProbeOutput(true, now.Add(-2*time.Minute).Unix(), healthyLog, now)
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
			t.Fatalf("健康心跳在 --strict 模式下退出码必须为 0，实际得到: %d\n输出:\n%s", exitCode, out)
		}
		if !strings.Contains(out, "[HEALTHY]") {
			t.Fatalf("综合评级必须为 [HEALTHY]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, fmt.Sprintf("正常: %s (2.0 分钟前更新)", tsStr)) {
			t.Fatalf("Detail 必须准确包含更新耗时，实际输出:\n%s", out)
		}
	})

	t.Run("2_CaseLatestRunFail_PropagatesCriticalAndExitCode", func(t *testing.T) {
		failLog := `[heartbeat] 监控池 (code-default): ["SNDK", "SPCX"]
[FAIL 1] SNDK: bar stale 240min
Error: heartbeat check failed (1 problems): SNDK: bar stale 240min
`
		probeOut := buildMockRemoteProbeOutput(true, now.Add(-1*time.Minute).Unix(), failLog, now)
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
			t.Fatalf("最新巡检失败在 --strict 模式下退出码必须为 1，实际得到: %d\n输出:\n%s", exitCode, out)
		}
		if !strings.Contains(out, "[CRITICAL]") {
			t.Fatalf("综合评级必须升级为 [CRITICAL]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, "bar stale 240min") {
			t.Fatalf("输出中必须完整展示巡检失败细节，实际输出:\n%s", out)
		}
	})

	t.Run("3_CaseOldOkFollowedByNewFail_NeverMaskedByOldOk", func(t *testing.T) {
		mixedLog := `[heartbeat] 监控池 (pool_symbols): ["CRWV"]
[OK] 2026-10-19 10:00:00
[heartbeat] 监控池 (pool_symbols): ["CRWV"]
[FAIL 1] CRWV: bar timestamp in future (120.0min ahead)
Error: heartbeat check failed (1 problems): CRWV: bar timestamp in future (120.0min ahead)
`
		probeOut := buildMockRemoteProbeOutput(true, now.Add(-1*time.Minute).Unix(), mixedLog, now)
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
			t.Fatalf("旧成功新失败必须退出 1，绝不能被旧 OK 覆盖，实际退出码: %d\n输出:\n%s", exitCode, out)
		}
		if !strings.Contains(out, "[CRITICAL]") {
			t.Fatalf("综合评级必须为 [CRITICAL]，实际输出:\n%s", out)
		}
		if strings.Contains(out, "2026-10-19 10:00:00") {
			t.Fatalf("严禁展示已失效的旧 OK 时间，实际输出:\n%s", out)
		}
	})

	t.Run("4_CaseStaleWarning_15mTo60m", func(t *testing.T) {
		// 停更 25 分钟 (>15m 但 <=60m)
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
		if !strings.Contains(out, fmt.Sprintf("心跳停更过期: %s (已停更 25.0 分钟", tsStr)) {
			t.Fatalf("必须包含过期停更警告，实际输出:\n%s", out)
		}
	})

	t.Run("5_CaseSevereStaleCritical_Over60m", func(t *testing.T) {
		// 停更 3 小时 (180 分钟 > 60m)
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
		if !strings.Contains(out, fmt.Sprintf("心跳严重停更过期: %s (已停更 180.0 分钟", tsStr)) {
			t.Fatalf("必须包含严重过期提示，实际输出:\n%s", out)
		}
	})

	t.Run("6_CaseMissingLog_MustNotBeSkipped", func(t *testing.T) {
		// 日志文件不存在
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
		// 文件存在但内容为空 (0 字节)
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
		// 时间来自未来 2 小时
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
			t.Fatalf("未来时间戳必须退出 1，实际: %d", exitCode)
		}
		if !strings.Contains(out, "[CRITICAL]") {
			t.Fatalf("未来时间戳评级必须为 [CRITICAL]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, "心跳时间来自未来") {
			t.Fatalf("输出中必须明确指出未来时间戳，实际输出:\n%s", out)
		}
	})

	t.Run("9_CaseInvalidTimestampFormat", func(t *testing.T) {
		invalidLog := "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[OK] 2026/10/19_bad_format\n"
		probeOut := buildMockRemoteProbeOutput(true, now.Unix(), invalidLog, now)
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
		if !strings.Contains(out, "心跳时间戳格式非法") {
			t.Fatalf("输出中必须明确指出时间格式非法，实际输出:\n%s", out)
		}
	})

	t.Run("10_CaseUnknownLogFormat", func(t *testing.T) {
		unknownLog := "[heartbeat] 监控池 (code-default): [\"SNDK\", \"SPCX\"]\n"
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
			t.Fatalf("非 strict 模式且仅 WARN 退出码为 0，实际: %d", exitCode)
		}
		if !strings.Contains(out, "[DEGRADED]") {
			t.Fatalf("未知格式输出评级必须为 [DEGRADED]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, "心跳日志格式未知或不完整") {
			t.Fatalf("必须明确提示格式未知，实际输出:\n%s", out)
		}
	})

	t.Run("11_CaseCorruptStateFilePanic", func(t *testing.T) {
		corruptLog := `[FAIL] 状态文件损坏或不可读: 状态文件反序列化失败: EOF
Error: 状态文件不可用: /opt/xnlh/data/real_heartbeat_state.json
Caused by:
    EOF
`
		probeOut := buildMockRemoteProbeOutput(true, now.Add(-30*time.Second).Unix(), corruptLog, now)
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
			t.Fatalf("状态文件损坏在 --strict 模式下必须退出 1，实际: %d", exitCode)
		}
		if !strings.Contains(out, "[CRITICAL]") {
			t.Fatalf("状态文件损坏评级必须为 [CRITICAL]，实际输出:\n%s", out)
		}
		if !strings.Contains(out, "状态文件损坏或不可读") && !strings.Contains(out, "状态文件不可用") {
			t.Fatalf("必须展示状态损坏信息，实际输出:\n%s", out)
		}
	})

	t.Run("12_CaseSSHRunError", func(t *testing.T) {
		runner := &fakeSSHCommandRunner{err: fmt.Errorf("ssh connection timeout")}
		exitCode, err := runRemoteCheckWithRunner(cfg, CheckOptions{Strict: true}, runner, now)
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
