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
	ActionHalt   ControlAction = "halt"
	ActionTrip   ControlAction = "trip"
	ActionUntrip ControlAction = "untrip"
	ActionStatus ControlAction = "status"
)

// ControlOptions 包含拉停与熔断参数
type ControlOptions struct {
	Action  ControlAction
	Confirm bool
	Reason  string
	Status  bool // 仅查看状态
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

func submitBreakerRequest(runner controlRunner, action, reason string) (int, error) {
	sql, id := buildBreakerRequestSQL(action, reason, time.Now())
	b64 := base64.StdEncoding.EncodeToString([]byte(sql))
	command := fmt.Sprintf("echo \"%s\" | base64 -d | sqlite3 /opt/xnlh/data/trading_log.db", b64)
	if _, err := runner.RunSSH(command); err != nil {
		return 1, fmt.Errorf("write breaker %s request: %w", action, err)
	}
	fmt.Printf("  [WRITTEN] 控制请求已写入: %s\n", id)
	ack, err := runner.RunSSH("sqlite3 /opt/xnlh/data/trading_log.db \"SELECT value FROM shadow_state WHERE key='breaker_control_ack';\"")
	if err != nil {
		return 2, fmt.Errorf("request written, adoption unconfirmed: %w", err)
	}
	if strings.TrimSpace(ack) != id {
		fmt.Println("  [PENDING] 引擎尚未确认采纳；未确认停止或恢复，需核查引擎日志/确认键。")
		return 2, nil
	}
	fmt.Println("  [ADOPTED] 引擎已采纳请求；是否允许开仓仍受真实风控和Gate约束。")
	return 0, nil
}

// RunControl 执行拉停与断路器应急控制
func RunControl(cfg *config.Config, opts ControlOptions) (int, error) {
	// 1. 护栏检查：非状态查询且未传二次确认时，本地直接拦截返回 1
	if !opts.Status && opts.Action != ActionStatus && !opts.Confirm {
		printControlConfirmationWarning(opts)
		return 1, nil
	}

	runner := NewSSHRunner()
	if !runner.PickProxy() {
		return 2, fmt.Errorf("SSH 代理探测失败")
	}

	// 2. 状态查询
	if opts.Status || opts.Action == ActionStatus {
		return queryControlStatus(runner)
	}

	switch opts.Action {
	case ActionHalt:
		return executeHalt(runner)
	case ActionTrip:
		return executeTrip(runner, opts.Reason)
	case ActionUntrip:
		return executeUntrip(runner)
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
		fmt.Println("  - 执行请携带: --confirm")
	}
	fmt.Println("======================================================================")
	fmt.Println()
}

func queryControlStatus(runner *SSHRunner) (int, error) {
	fmt.Println("[status] 查询云端实盘服务与风控全景状态...")

	remoteCmd := `
		SERVICE_STATE=$(systemctl is-active xnlh-real.service 2>/dev/null || echo "inactive")
		DB="/opt/xnlh/data/trading_log.db"
		if [ -f "$DB" ]; then
			IS_STOPPED=$(sqlite3 "$DB" "SELECT value FROM shadow_state WHERE key='kill_switch_stopped';" 2>/dev/null)
			REASON=$(sqlite3 "$DB" "SELECT value FROM shadow_state WHERE key='kill_switch_reason';" 2>/dev/null)
			STOPPED_AT=$(sqlite3 "$DB" "SELECT value FROM shadow_state WHERE key='stopped_at';" 2>/dev/null)
			CONSEC=$(sqlite3 "$DB" "SELECT value FROM shadow_state WHERE key='consecutive_losses';" 2>/dev/null || echo 0)
			PEAK=$(sqlite3 "$DB" "SELECT value FROM shadow_state WHERE key='peak_equity';" 2>/dev/null || echo 0)
			EQ_INFO=$(sqlite3 "$DB" "SELECT equity || '|' || positions || '|' || ts FROM equity ORDER BY ts DESC LIMIT 1;" 2>/dev/null || echo "")
			SL_ALERTS=$(sqlite3 "$DB" "SELECT group_concat(replace(key, 'sl_alert_', '')) FROM shadow_state WHERE key LIKE 'sl_alert_%';" 2>/dev/null || echo "")
		else
			IS_STOPPED="DB_NOT_FOUND"
		fi
		echo "SERVICE:$SERVICE_STATE"
		echo "BREAKER:$IS_STOPPED"
		echo "REASON:$REASON"
		echo "STOPPED_AT:$STOPPED_AT"
		echo "CONSEC:$CONSEC"
		echo "PEAK:$PEAK"
		echo "EQ_INFO:$EQ_INFO"
		echo "SL_ALERTS:$SL_ALERTS"
	`
	out, err := runner.RunSSH(remoteCmd)
	if err != nil {
		return 1, fmt.Errorf("查询云端控制状态失败: %w", err)
	}

	lines := strings.Split(out, "\n")
	var svc, brk, reason, stoppedAt, consec, peak, eqInfo, slAlerts string
	for _, l := range lines {
		l = strings.TrimSpace(l)
		if strings.HasPrefix(l, "SERVICE:") {
			svc = strings.TrimPrefix(l, "SERVICE:")
		} else if strings.HasPrefix(l, "BREAKER:") {
			brk = strings.TrimPrefix(l, "BREAKER:")
		} else if strings.HasPrefix(l, "REASON:") {
			reason = strings.TrimPrefix(l, "REASON:")
		} else if strings.HasPrefix(l, "STOPPED_AT:") {
			stoppedAt = strings.TrimPrefix(l, "STOPPED_AT:")
		} else if strings.HasPrefix(l, "CONSEC:") {
			consec = strings.TrimPrefix(l, "CONSEC:")
		} else if strings.HasPrefix(l, "PEAK:") {
			peak = strings.TrimPrefix(l, "PEAK:")
		} else if strings.HasPrefix(l, "EQ_INFO:") {
			eqInfo = strings.TrimPrefix(l, "EQ_INFO:")
		} else if strings.HasPrefix(l, "SL_ALERTS:") {
			slAlerts = strings.TrimPrefix(l, "SL_ALERTS:")
		}
	}

	fmt.Println("----------------------------------------------------------------------")
	if svc == "active" {
		fmt.Printf("  实盘服务 (xnlh-real):   \033[32m[RUNNING (active)]\033[0m\n")
	} else {
		fmt.Printf("  实盘服务 (xnlh-real):   \033[31m[STOPPED (%s)]\033[0m\n", svc)
	}

	if brk == "1" {
		fmt.Printf("  断路器状态:             \033[31m[TRIPPED (已熔断)]\033[0m\n")
		fmt.Printf("  熔断原因:               %s\n", reason)
		fmt.Printf("  触发时间:               %s\n", stoppedAt)
	} else {
		fmt.Printf("  断路器状态:             \033[32m[NORMAL (正常运行)]\033[0m\n")
	}

	consecInt := 0
	if consec != "" {
		_, _ = fmt.Sscanf(consec, "%d", &consecInt)
	}
	consecTag := "\033[32m安全\033[0m"
	if consecInt >= 4 && consecInt < 6 {
		consecTag = "\033[33m预警 (接近熔断)\033[0m"
	} else if consecInt >= 6 {
		consecTag = "\033[31m已达上限 (熔断)\033[0m"
	}
	fmt.Printf("  连续亏损计数:           %d / 6 (%s)\n", consecInt, consecTag)

	peakVal := 0.0
	if peak != "" {
		_, _ = fmt.Sscanf(peak, "%f", &peakVal)
	}
	if peakVal > 0 {
		fmt.Printf("  历史权益峰值:           $%.2f USDC\n", peakVal)
	}

	if eqInfo != "" {
		parts := strings.Split(eqInfo, "|")
		if len(parts) >= 3 {
			currEq := 0.0
			posNum := 0
			_, _ = fmt.Sscanf(parts[0], "%f", &currEq)
			_, _ = fmt.Sscanf(parts[1], "%d", &posNum)
			tsStr := parts[2]
			ddPct := 0.0
			if peakVal > 0 && currEq > 0 {
				ddPct = (currEq - peakVal) / peakVal * 100.0
			}
			fmt.Printf("  最新账户权益:           $%.2f USDC (回撤 %+.2f%% | 门禁 -10.0%%) [时间: %s]\n",
				currEq, ddPct, tsStr)
			fmt.Printf("  存量持仓标的:           %d 只\n", posNum)
		}
	}

	if slAlerts != "" {
		fmt.Printf("  🚨 交易所止损报警:      \033[31m标的 [%s] 连续 3 次挂设失败，持仓无硬止损！\033[0m\n", slAlerts)
	}

	fmt.Println("----------------------------------------------------------------------")
	return 0, nil
}

func executeHalt(runner *SSHRunner) (int, error) {
	fmt.Println("[halt] 正在执行云端实盘引擎安全拉停...")
	remoteCmd := "sudo systemctl stop xnlh-real.service && systemctl is-active xnlh-real.service || true"
	out, err := runner.RunSSH(remoteCmd)
	if err != nil {
		return 1, fmt.Errorf("停止实盘服务失败: %w", err)
	}
	fmt.Printf("  [OK] 命令执行完毕，当前状态: %s\n", strings.TrimSpace(out))
	return 0, nil
}

func executeTrip(runner *SSHRunner, reason string) (int, error) {
	return submitBreakerRequest(runner, "trip", reason)
}

func executeUntrip(runner *SSHRunner) (int, error) {
	return submitBreakerRequest(runner, "untrip", "")
}
