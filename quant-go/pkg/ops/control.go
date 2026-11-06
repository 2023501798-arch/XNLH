package ops

import (
	"encoding/base64"
	"encoding/json"
	"fmt"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
)

// ControlAction 表示控制动作枚举
type ControlAction string

const (
	ActionHalt         ControlAction = "halt"
	ActionTrip         ControlAction = "trip"
	ActionUntrip       ControlAction = "untrip"
	ActionResumeReview ControlAction = "resume_review"
	ActionStatus       ControlAction = "status"
)

// ControlOptions 包含拉停与熔断参数
type ControlOptions struct {
	Action       ControlAction
	Confirm      bool
	Reason       string
	Status       bool // 仅查看状态
	SnapshotPath string
	JSON         bool
}

// Commands and acknowledgements are separate from mirror state keys. An older engine
// leaves the command pending rather than falsely reporting that it stopped/restored trading.
func buildBreakerRequestSQL(action, reason string, now time.Time) (string, string) {
	if strings.TrimSpace(reason) == "" {
		reason = "manual_emergency_trip_by_ops"
	}
	id := now.UTC().Format(time.RFC3339Nano) + "-" + action
	payload, _ := json.Marshal(map[string]string{"id": id, "action": action, "reason": reason})
	escaped := strings.ReplaceAll(string(payload), "'", "''")
	return fmt.Sprintf("BEGIN IMMEDIATE; INSERT OR REPLACE INTO shadow_state (key, value) VALUES ('breaker_control_request', '%s'); COMMIT;", escaped), id
}

func BuildTripSQL(reason string, now time.Time) string {
	sql, _ := buildBreakerRequestSQL("trip", reason, now)
	return sql
}

func BuildUntripSQL() string {
	sql, _ := buildBreakerRequestSQL("untrip", "", time.Now())
	return sql
}

type controlRunner interface{ RunSSH(string) (string, error) }

var (
	ackPollAttempts = 10
	ackPollGap      = 5 * time.Second
)

func submitBreakerRequest(runner controlRunner, action, reason string) (int, error) {
	sql, id := buildBreakerRequestSQL(action, reason, time.Now())
	b64 := base64.StdEncoding.EncodeToString([]byte(sql))
	command := fmt.Sprintf("echo \"%s\" | base64 -d | sqlite3 /opt/xnlh/data/trading_log.db", b64)
	if _, err := runner.RunSSH(command); err != nil {
		return 1, fmt.Errorf("write breaker %s request: %w", action, err)
	}
	fmt.Printf("  [WRITTEN] 控制请求已写入: %s\n", id)
	// The engine adopts requests on its 30s equity cycle, so the first read is normally too early.
	adopted := false
	for attempt := 0; attempt < ackPollAttempts && !adopted; attempt++ {
		if attempt > 0 {
			time.Sleep(ackPollGap)
		}
		ack, err := runner.RunSSH("sqlite3 /opt/xnlh/data/trading_log.db \"SELECT value FROM shadow_state WHERE key='breaker_control_ack';\"")
		if err != nil {
			return 2, fmt.Errorf("request written, adoption unconfirmed: %w", err)
		}
		adopted = strings.TrimSpace(ack) == id
	}
	if !adopted {
		fmt.Println("  [PENDING] 引擎尚未确认采纳；未确认停止或恢复，需核查引擎日志/确认键。")
		return 2, nil
	}
	fmt.Println("  [ADOPTED] 引擎已采纳请求；是否允许开仓仍受真实风控和Gate约束。")
	return 0, nil
}

// RunControl 执行拉停与断路器应急控制
func RunControl(cfg *config.Config, opts ControlOptions) (int, error) {
	if opts.Action == ActionResumeReview && strings.TrimSpace(opts.Reason) == "" {
		return 2, fmt.Errorf("resume-review 需要 --reason：写明复盘结论")
	}
	// 1. 护栏检查：非状态查询且未传二次确认时，本地直接拦截返回 1
	if !opts.Status && opts.Action != ActionStatus && !opts.Confirm {
		printControlConfirmationWarning(opts)
		return 1, nil
	}

	if opts.Status || opts.Action == ActionStatus {
		if opts.SnapshotPath != "" {
			return RunCheckWithOptions(cfg, CheckOptions{SnapshotPath: opts.SnapshotPath, Strict: true, JSON: opts.JSON})
		}
		runner := NewSSHRunnerWithConfig(cfg)
		if !runner.PickProxy() {
			return 2, fmt.Errorf("SSH 代理探测失败")
		}
		return queryControlStatus(runner, CheckOptions{Strict: true, JSON: opts.JSON})
	}
	runner := NewSSHRunner()
	if !runner.PickProxy() {
		return 2, fmt.Errorf("SSH 代理探测失败")
	}

	switch opts.Action {
	case ActionHalt:
		return executeHalt(runner)
	case ActionTrip:
		return executeTrip(runner, opts.Reason)
	case ActionUntrip:
		return executeUntrip(runner)
	case ActionResumeReview:
		return submitBreakerRequest(runner, "resume_review", opts.Reason)
	default:
		return 1, fmt.Errorf("未知控制动作: %s", opts.Action)
	}
}

func printControlConfirmationWarning(opts ControlOptions) {
	fmt.Println()
	fmt.Println("======================================================================")
	fmt.Printf("  [CONFIRMATION REQUIRED] 生产机应急拉停 / 熔断拦截护栏\n")
	fmt.Println("======================================================================")
	switch opts.Action {
	case ActionHalt:
		fmt.Println("  ⚠ 警告: 即将停止云端实盘撮合引擎 (xnlh-real.service)！")
		fmt.Println("  - 行情轮询、新开仓与订单管理将立即完全中断；")
		fmt.Println("  - 存量持仓与止损挂单保留在交易所链上，不会自动市价平仓。")
		fmt.Println("  - 执行请携带: --confirm")
	case ActionTrip:
		fmt.Println("  ⚠ 警告: 即将向云端生产数据库写入 trip 控制请求（需引擎确认采纳）！")
		fmt.Println("  - 实盘引擎采纳请求后的风控周期将拦截新开仓；")
		fmt.Println("  - 存量持仓仍将继续遵守出场规则（止损/止盈/超时）；")
		fmt.Printf("  - 熔断原因: %s\n", opts.Reason)
		fmt.Println("  - 执行请携带: --confirm")
	case ActionUntrip:
		fmt.Println("  ⚠ 警告: 即将向云端生产数据库写入 untrip 控制请求（需引擎确认采纳）！")
		fmt.Println("  - 实盘引擎采纳请求后会重新检查风控和Gate，不保证恢复开仓；")
		fmt.Println("  - 请确认黑天鹅或引发连续亏损的异常行情已完全排除。")
		fmt.Println("  - 回撤复盘节点不会被 untrip 解除，请用 resume-review。")
		fmt.Println("  - 执行请携带: --confirm")
	case ActionResumeReview:
		fmt.Println("  ⚠ 警告: 即将从 10% 回撤复盘节点恢复！")
		fmt.Println("  - 回撤基准会重设为引擎采纳时的权益，旧峰值和原因会记录在账本；")
		fmt.Printf("  - 复盘结论: %s\n", opts.Reason)
		fmt.Println("  - 执行请携带: --confirm")
	}
	fmt.Println("======================================================================")
	fmt.Println()
}

func queryControlStatus(runner sshCommandRunner, opts CheckOptions) (int, error) {
	return runRemoteCheckWithRunner(&config.Config{}, opts, runner, time.Time{})
}

func executeHalt(runner controlRunner) (int, error) {
	fmt.Println("[halt] 正在执行云端实盘引擎安全拉停...")
	// A failed stop must still reach is-active, so the printed state is the real one.
	out, err := runner.RunSSH("sudo systemctl stop xnlh-real.service; systemctl is-active xnlh-real.service || true")
	if err != nil {
		return 1, fmt.Errorf("停止实盘服务失败: %w", err)
	}
	state := strings.TrimSpace(out)
	if state != "inactive" && state != "failed" {
		return 1, fmt.Errorf("停止实盘服务后状态仍为 %q，引擎可能还在运行", state)
	}
	fmt.Printf("  [OK] 已停止，当前状态: %s\n", state)
	return 0, nil
}

func executeTrip(runner *SSHRunner, reason string) (int, error) {
	return submitBreakerRequest(runner, "trip", reason)
}

func executeUntrip(runner *SSHRunner) (int, error) {
	return submitBreakerRequest(runner, "untrip", "")
}
