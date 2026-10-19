package ops

import (
	"encoding/base64"
	"encoding/json"
	"fmt"
	"os"
	"strconv"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/db"
)

// CheckItem 检查单项
type CheckItem struct {
	Level    string `json:"level"` // "OK", "WARN", "CRIT"
	Category string `json:"category"`
	Name     string `json:"name"`
	Detail   string `json:"detail"`
	Age      string `json:"age,omitempty"`
	Message  string `json:"message,omitempty"`
}

// CheckReport 完整健康检查报告
type CheckReport struct {
	Timestamp     string           `json:"timestamp"`
	DurationMs    int64            `json:"duration_ms"`
	Target        string           `json:"target"`
	OverallStatus string           `json:"overall_status"` // "HEALTHY", "DEGRADED", "CRITICAL"
	Passed        bool             `json:"passed"`
	Items         []CheckItem      `json:"items"`
	TableStats    map[string]int64 `json:"table_stats,omitempty"`
}

// CheckOptions 检查参数选项
type CheckOptions struct {
	Strict   bool
	JSON     bool
	Remote   bool
	FailFast bool
}

// RunCheck 极速本地 DB 与状态健康核验 (兼容旧签名)
func RunCheck(cfg *config.Config, strict bool, asJSON bool) (int, error) {
	return RunCheckWithOptions(cfg, CheckOptions{Strict: strict, JSON: asJSON})
}

// RunCheckWithOptions 支持本地与云端远程体检
func RunCheckWithOptions(cfg *config.Config, opts CheckOptions) (int, error) {
	if opts.Remote {
		return runRemoteCheck(cfg, opts)
	}
	return runLocalCheck(cfg, opts)
}

func runLocalCheck(cfg *config.Config, opts CheckOptions) (int, error) {
	start := time.Now()

	database, err := db.OpenReadOnly(cfg.TradingDBPath)
	if err != nil {
		return 1, fmt.Errorf("打开本地数据库失败 (%s): %w", cfg.TradingDBPath, err)
	}
	defer database.Close()

	var items []CheckItem

	// 1. 核心表统计
	stats := database.TableStats()
	allTablesFound := true
	for tbl, cnt := range stats {
		if cnt < 0 {
			allTablesFound = false
			items = append(items, CheckItem{
				Level:    "CRIT",
				Category: "DB",
				Name:     "表缺失: " + tbl,
				Detail:   "该表不存在或读取失败",
			})
		}
	}
	if allTablesFound {
		items = append(items, CheckItem{
			Level:    "OK",
			Category: "DB",
			Name:     "核心表完整性",
			Detail:   fmt.Sprintf("trades: %d | equity: %d | snaps: %d | signals: %d", stats["trades"], stats["equity"], stats["position_snapshots"], stats["signals"]),
		})
	}

	// 2. 断路器熔断检查
	tripped, reason := database.IsBreakerTripped()
	if tripped {
		items = append(items, CheckItem{
			Level:    "CRIT",
			Category: "RISK",
			Name:     "风控断路器",
			Detail:   "断路器已熔断: " + reason,
		})
	} else {
		items = append(items, CheckItem{
			Level:    "OK",
			Category: "RISK",
			Name:     "风控断路器",
			Detail:   "正常 (未熔断)",
		})
	}

	// 3. 最新权益与新鲜度
	eq, err := database.GetLatestEquity()
	if err != nil || eq == nil {
		items = append(items, CheckItem{
			Level:    "WARN",
			Category: "STATE",
			Name:     "Equity 记录",
			Detail:   "无权益记录",
		})
	} else {
		eqTime, parseErr := db.ParseDBTime(eq.Timestamp)
		freshDetail := fmt.Sprintf("权益: $%.2f | 持仓数: %d | 时间: %s", eq.Equity, eq.Positions, eq.Timestamp)
		if parseErr == nil {
			diff := time.Since(eqTime).Minutes()
			if diff > 15 {
				items = append(items, CheckItem{
					Level:    "WARN",
					Category: "STATE",
					Name:     "Equity 新鲜度",
					Detail:   fmt.Sprintf("%s (已停更 %.1f 分钟)", freshDetail, diff),
				})
			} else {
				items = append(items, CheckItem{
					Level:    "OK",
					Category: "STATE",
					Name:     "Equity 新鲜度",
					Detail:   fmt.Sprintf("%s (%.1f 分钟前更新)", freshDetail, diff),
				})
			}
		} else {
			items = append(items, CheckItem{
				Level:    "OK",
				Category: "STATE",
				Name:     "Equity 记录",
				Detail:   freshDetail,
			})
		}
	}

	// 4. 最新持仓快照
	positions, err := database.GetLatestPositions()
	if err != nil {
		items = append(items, CheckItem{
			Level:    "WARN",
			Category: "STATE",
			Name:     "持仓快照",
			Detail:   "查询快照失败: " + err.Error(),
		})
	} else if len(positions) == 0 {
		items = append(items, CheckItem{
			Level:    "OK",
			Category: "STATE",
			Name:     "持仓快照",
			Detail:   "最新批次为空仓 (0 活跃仓位)",
		})
	} else {
		var posDetails []string
		for _, p := range positions {
			posDetails = append(posDetails, fmt.Sprintf("%s(%s, size=%.4f, entry=%.4f)", p.Symbol, p.Side, p.Size, p.EntryPrice))
		}
		items = append(items, CheckItem{
			Level:    "OK",
			Category: "STATE",
			Name:     "持仓快照",
			Detail:   fmt.Sprintf("%d 笔持仓: %s", len(positions), strings.Join(posDetails, ", ")),
		})
	}

	// 5. 活跃状态键统计
	entryKeys, _ := database.GetAllShadowKeys("entry_time_")
	slKeys, _ := database.GetAllShadowKeys("sl_cloid_")
	items = append(items, CheckItem{
		Level:    "OK",
		Category: "STATE",
		Name:     "跟踪状态键",
		Detail:   fmt.Sprintf("entry_time: %d 个 | sl_cloid: %d 个", len(entryKeys), len(slKeys)),
	})

	duration := time.Since(start).Milliseconds()

	hasCrit := false
	hasWarn := false
	for _, it := range items {
		if it.Level == "CRIT" {
			hasCrit = true
		} else if it.Level == "WARN" {
			hasWarn = true
		}
	}

	overallStatus := "HEALTHY"
	if hasCrit {
		overallStatus = "CRITICAL"
	} else if hasWarn {
		overallStatus = "DEGRADED"
	}

	report := CheckReport{
		Timestamp:     time.Now().UTC().Format(time.RFC3339),
		DurationMs:    duration,
		Target:        "本地快照 (" + cfg.TradingDBPath + ")",
		OverallStatus: overallStatus,
		Passed:        !hasCrit,
		Items:         items,
		TableStats:    stats,
	}

	if opts.JSON {
		b, _ := json.MarshalIndent(report, "", "  ")
		fmt.Println(string(b))
		if hasCrit && opts.Strict {
			return 1, nil
		}
		return 0, nil
	}

	printCheckReport(report, "本地状态体检")

	if hasCrit && opts.Strict {
		return 1, nil
	}
	return 0, nil
}

type sshCommandRunner interface {
	RunSSH(string) (string, error)
}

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
        B64_OUT=$(printf "%%s" "$TAIL_OUT" | base64 2>&1)
        B64_RC=$?
        if [ $B64_RC -ne 0 ]; then
            HB_STATUS="ENCODE_FAILED"
            HB_READ_ERR="base64 failed ($B64_RC)"
            HB_TAIL_B64=""
        else
            NORM_OUT=$(printf "%%s" "$B64_OUT" | tr -d '\r\n')
            NORM_RC=$?
            if [ $NORM_RC -ne 0 ]; then
                HB_STATUS="ENCODE_FAILED"
                HB_READ_ERR="normalise failed ($NORM_RC)"
                HB_TAIL_B64=""
            else
                HB_STATUS="OK"
                HB_TAIL_B64="$NORM_OUT"
            fi
        fi
    fi
fi
HEARTBEAT=$(tail -n 1 "$HB_PATH" 2>/dev/null || echo "")
`, logPath)
}

func runRemoteCheck(cfg *config.Config, opts CheckOptions) (int, error) {
	runner := NewSSHRunner()
	if !runner.PickProxy() {
		return 2, fmt.Errorf("SSH 代理探测失败")
	}
	// 生产入口传零值时钟，使 runRemoteCheckWithRunner 在 SSH 响应返回后即时采样当前 UTC 时钟
	return runRemoteCheckWithRunner(cfg, opts, runner, time.Time{})
}

func runRemoteCheckWithRunner(cfg *config.Config, opts CheckOptions, runner sshCommandRunner, clockNow time.Time) (int, error) {
	start := time.Now()

	remoteScript := `
REAL=$(systemctl is-active xnlh-real.service 2>/dev/null || echo "inactive")
DASH=$(systemctl is-active xnlh-dashboard.service 2>/dev/null || echo "inactive")
MKT=$(systemctl is-active xnlh-market-collector.service 2>/dev/null || echo "inactive")

DB="/opt/xnlh/data/trading_log.db"
TRADES=0; EQUITY=0; SNAPS=0; SIGNALS=0; BREAKER=0; REASON=""; EQ_ROW=""; BREADTH=""; LATEST_TRADE=""
if [ -f "$DB" ]; then
    TRADES=$(sqlite3 "$DB" "SELECT count(*) FROM trades;" 2>/dev/null || echo 0)
    EQUITY=$(sqlite3 "$DB" "SELECT count(*) FROM equity;" 2>/dev/null || echo 0)
    SNAPS=$(sqlite3 "$DB" "SELECT count(*) FROM position_snapshots;" 2>/dev/null || echo 0)
    SIGNALS=$(sqlite3 "$DB" "SELECT count(*) FROM signals;" 2>/dev/null || echo 0)
    BREAKER=$(sqlite3 "$DB" "SELECT value FROM shadow_state WHERE key='kill_switch_stopped';" 2>/dev/null || echo 0)
    REASON=$(sqlite3 "$DB" "SELECT value FROM shadow_state WHERE key='kill_switch_reason';" 2>/dev/null || echo "")
    EQ_ROW=$(sqlite3 "$DB" "SELECT ts, equity, positions FROM equity ORDER BY rowid DESC LIMIT 1;" 2>/dev/null || echo "")
    BREADTH=$(sqlite3 "$DB" "SELECT value FROM shadow_state WHERE key='breadth_gate_state';" 2>/dev/null || echo "")
    POOL=$(sqlite3 "$DB" "SELECT group_concat(symbol, ',') FROM (SELECT symbol FROM pool_symbols ORDER BY symbol);" 2>/dev/null || echo "")
fi

if [ -z "$POOL" ]; then
    UNIV_DB="/opt/xnlh/quant/universe/universe.db"
    if [ -f "$UNIV_DB" ]; then
        POOL=$(sqlite3 "$UNIV_DB" "SELECT group_concat(symbol, ',') FROM (SELECT symbol FROM pool_symbols WHERE is_active=1 ORDER BY symbol);" 2>/dev/null || echo "")
    fi
fi

DISK=$(df -h /opt/xnlh 2>/dev/null | awk 'NR==2{print $5}')
MEM=$(free -m 2>/dev/null | awk 'NR==2{printf "%dMB/%dMB (%.1f%%)", $3, $2, $3*100/$2}')
UPTIME=$(uptime -p 2>/dev/null || echo "")

` + HeartbeatRemoteScriptSnippet("/opt/xnlh/data/logs/heartbeat.log") + `

echo "SVC_REAL:$REAL"
echo "SVC_DASH:$DASH"
echo "SVC_MKT:$MKT"
echo "TBL_TRADES:$TRADES"
echo "TBL_EQUITY:$EQUITY"
echo "TBL_SNAPS:$SNAPS"
echo "TBL_SIGNALS:$SIGNALS"
echo "BREAKER:$BREAKER"
echo "REASON:$REASON"
echo "EQ_ROW:$EQ_ROW"
echo "BREADTH_STATE:$BREADTH"
echo "ACTIVE_POOL:$POOL"
echo "SYS_DISK:$DISK"
echo "SYS_MEM:$MEM"
echo "SYS_UPTIME:$UPTIME"
echo "LATEST_TRADE:$LATEST_TRADE"
echo "HB_EXISTS:$HB_EXISTS"
echo "HB_STATUS:$HB_STATUS"
echo "HB_MTIME:$HB_MTIME"
echo "HB_READ_ERR:$HB_READ_ERR"
echo "HB_TAIL_B64:$HB_TAIL_B64"
echo "HEARTBEAT:$HEARTBEAT"
`
	out, err := runner.RunSSH(remoteScript)
	if err != nil {
		return 1, fmt.Errorf("云端状态探针执行失败: %w", err)
	}

	// 取得远端响应后确定当前评估时钟 (支持外部注入，未注入则在 SSH 成功返回后取当前 UTC)
	now := clockNow
	if now.IsZero() {
		now = time.Now().UTC()
	}

	lines := strings.Split(out, "\n")
	res := make(map[string]string)
	for _, l := range lines {
		l = strings.TrimSpace(l)
		parts := strings.SplitN(l, ":", 2)
		if len(parts) == 2 {
			res[parts[0]] = parts[1]
		}
	}

	var items []CheckItem

	// 1. 服务存活检查
	svcs := []struct {
		key  string
		name string
		desc string
	}{
		{"SVC_REAL", "xnlh-real", "纯 Rust 实盘撮合引擎"},
		{"SVC_DASH", "xnlh-dash", "Web 监控面板"},
		{"SVC_MKT", "xnlh-market", "行情高频采集服务"},
	}

	for _, s := range svcs {
		state := res[s.key]
		if state == "active" {
			items = append(items, CheckItem{
				Level:    "OK",
				Category: "SVC",
				Name:     "服务 " + s.name,
				Detail:   fmt.Sprintf("active (%s)", s.desc),
			})
		} else {
			items = append(items, CheckItem{
				Level:    "CRIT",
				Category: "SVC",
				Name:     "服务 " + s.name,
				Detail:   fmt.Sprintf("%s (非活跃! %s)", state, s.desc),
			})
		}
	}

	// 2. 核心表行数
	items = append(items, CheckItem{
		Level:    "OK",
		Category: "DB",
		Name:     "核心表完整性",
		Detail: fmt.Sprintf("trades: %s | equity: %s | snaps: %s | signals: %s",
			res["TBL_TRADES"], res["TBL_EQUITY"], res["TBL_SNAPS"], res["TBL_SIGNALS"]),
	})

	// 3. 断路器
	if res["BREAKER"] == "1" {
		items = append(items, CheckItem{
			Level:    "CRIT",
			Category: "RISK",
			Name:     "风控断路器",
			Detail:   "已熔断: " + res["REASON"],
		})
	} else {
		items = append(items, CheckItem{
			Level:    "OK",
			Category: "RISK",
			Name:     "风控断路器",
			Detail:   "正常 (未熔断)",
		})
	}

	// 4. Equity 权益新鲜度
	eqRow := res["EQ_ROW"]
	if eqRow != "" {
		parts := strings.Split(eqRow, "|")
		if len(parts) >= 3 {
			tsStr := parts[0]
			eqVal, _ := strconv.ParseFloat(parts[1], 64)
			posCount, _ := strconv.Atoi(parts[2])

			detail := fmt.Sprintf("权益: $%.2f | 持仓: %d | 时间: %s", eqVal, posCount, tsStr)
			tParsed, pErr := db.ParseDBTime(tsStr)
			if pErr == nil {
				diff := time.Since(tParsed).Minutes()
				if diff > 15 {
					items = append(items, CheckItem{
						Level:    "WARN",
						Category: "STATE",
						Name:     "Equity 新鲜度",
						Detail:   fmt.Sprintf("%s (已停更 %.1f 分钟)", detail, diff),
					})
				} else {
					items = append(items, CheckItem{
						Level:    "OK",
						Category: "STATE",
						Name:     "Equity 新鲜度",
						Detail:   fmt.Sprintf("%s (%.1f 分钟前更新)", detail, diff),
					})
				}
			} else {
				items = append(items, CheckItem{Level: "OK", Category: "STATE", Name: "Equity 记录", Detail: detail})
			}
		}
	} else {
		items = append(items, CheckItem{Level: "WARN", Category: "STATE", Name: "Equity 记录", Detail: "云端未查得权益记录"})
	}

	// 5. 面包度门禁
	breadthJSON := res["BREADTH_STATE"]
	if breadthJSON != "" {
		var bp BreadthGatePayload
		if err := json.Unmarshal([]byte(breadthJSON), &bp); err == nil {
			stateTag := "【OFF】"
			level := "OK"
			if strings.ToUpper(bp.State) == "ON" {
				stateTag = "【ON】"
				level = "WARN"
			}
			items = append(items, CheckItem{
				Level:    level,
				Category: "GATE",
				Name:     "面包度门禁",
				Detail:   fmt.Sprintf("%s (B_now=%.1f%%, 7D高点=%.1f%%, 状态=%s)", stateTag, bp.BNow*100, bp.BRef7d*100, bp.State),
			})
		}
	}

	// 6. 活跃资产池
	pool := res["ACTIVE_POOL"]
	if pool != "" {
		symCount := len(strings.Split(pool, ","))
		items = append(items, CheckItem{
			Level:    "OK",
			Category: "POOL",
			Name:     "活跃资产池",
			Detail:   fmt.Sprintf("%s (%d 标的在位)", pool, symCount),
		})
	}

	// 7. 系统资源与负载
	if disk := res["SYS_DISK"]; disk != "" {
		level := "OK"
		diskClean := strings.TrimSuffix(disk, "%")
		if dVal, err := strconv.Atoi(diskClean); err == nil && dVal >= 85 {
			level = "WARN"
			if dVal >= 95 {
				level = "CRIT"
			}
		}
		items = append(items, CheckItem{
			Level:    level,
			Category: "SYS",
			Name:     "磁盘空间占用",
			Detail:   fmt.Sprintf("使用率: %s (/opt/xnlh)", disk),
		})
	}
	if mem := res["SYS_MEM"]; mem != "" {
		items = append(items, CheckItem{
			Level:    "OK",
			Category: "SYS",
			Name:     "系统内存占用",
			Detail:   mem,
		})
	}
	if uptime := res["SYS_UPTIME"]; uptime != "" {
		items = append(items, CheckItem{
			Level:    "OK",
			Category: "SYS",
			Name:     "系统运行时间",
			Detail:   uptime,
		})
	}

	// 8. 最新成交与心跳
	if latestTrade := res["LATEST_TRADE"]; latestTrade != "" {
		items = append(items, CheckItem{
			Level:    "OK",
			Category: "TRADE",
			Name:     "最新平仓成交",
			Detail:   fmt.Sprintf("时间: %s UTC", latestTrade),
		})
	}
	_, hasHbExists := res["HB_EXISTS"]
	_, hasHbStatus := res["HB_STATUS"]
	_, hasHbTailB64 := res["HB_TAIL_B64"]
	_, hasHbMTime := res["HB_MTIME"]
	_, hasHbReadErr := res["HB_READ_ERR"]
	isNewProtocol := hasHbExists || hasHbStatus || hasHbTailB64 || hasHbMTime || hasHbReadErr

	var hbExists bool
	var hbMTime int64
	var hbLogTail string
	var hbReadErr error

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
			// 包括 UNKNOWN_STATUS、空状态或未识别状态
			hbReadErr = fmt.Errorf("新协议心跳状态未知或残缺 (HB_STATUS=%q, HB_EXISTS=%q)", status, res["HB_EXISTS"])
		}
	} else {
		// 仅在确认连接至未提供新协议字段的旧远端时，兼容回退读取旧 HEARTBEAT 单行
		if hb := res["HEARTBEAT"]; hb != "" {
			hbExists = true
			hbLogTail = hb
		}
	}

	hbItem := EvaluateHeartbeatStatus(HeartbeatEvaluationInput{
		FileExists: hbExists,
		MTime:      hbMTime,
		LogTail:    hbLogTail,
		ReadErr:    hbReadErr,
		Now:        now,
	})
	items = append(items, hbItem)

	duration := time.Since(start).Milliseconds()

	hasCrit := false
	hasWarn := false
	for _, it := range items {
		if it.Level == "CRIT" {
			hasCrit = true
		} else if it.Level == "WARN" {
			hasWarn = true
		}
	}

	overallStatus := "HEALTHY"
	if hasCrit {
		overallStatus = "CRITICAL"
	} else if hasWarn {
		overallStatus = "DEGRADED"
	}

	report := CheckReport{
		Timestamp:     time.Now().UTC().Format(time.RFC3339),
		DurationMs:    duration,
		Target:        "云端生产机 (admin@8.219.7.110:2222)",
		OverallStatus: overallStatus,
		Passed:        !hasCrit,
		Items:         items,
	}

	if opts.JSON {
		b, _ := json.MarshalIndent(report, "", "  ")
		fmt.Println(string(b))
		if hasCrit && opts.Strict {
			return 1, nil
		}
		return 0, nil
	}

	printCheckReport(report, "云端生产机状态体检")

	if hasCrit && opts.Strict {
		return 1, nil
	}
	return 0, nil
}

func printCheckReport(r CheckReport, title string) {
	fmt.Printf("\n=== XNLH %s (耗时: %d ms) ===\n", title, r.DurationMs)
	fmt.Printf("检查目标: %s\n", r.Target)

	var statusTag string
	switch r.OverallStatus {
	case "HEALTHY":
		statusTag = "\033[32m[HEALTHY]\033[0m"
	case "DEGRADED":
		statusTag = "\033[33m[DEGRADED]\033[0m"
	case "CRITICAL":
		statusTag = "\033[31m[CRITICAL]\033[0m"
	default:
		statusTag = fmt.Sprintf("[%s]", r.OverallStatus)
	}
	fmt.Printf("综合评级: %s\n\n", statusTag)

	for _, it := range r.Items {
		switch it.Level {
		case "OK":
			fmt.Printf("  \033[32m[OK]\033[0m   %-18s %s\n", it.Name, it.Detail)
		case "WARN":
			fmt.Printf("  \033[33m[WARN]\033[0m %-18s %s\n", it.Name, it.Detail)
		case "CRIT":
			fmt.Printf("  \033[31m[CRIT]\033[0m %-18s %s\n", it.Name, it.Detail)
		}
	}

	fmt.Println()
	if r.Passed {
		fmt.Printf("体检结论: \033[32m[通过]\033[0m 0 致命项 (耗时 %d ms)\n\n", r.DurationMs)
	} else {
		fmt.Fprintf(os.Stderr, "体检结论: \033[31m[警告/异常]\033[0m 存在 CRIT 致命项！(耗时 %d ms)\n\n", r.DurationMs)
	}
}

// HeartbeatEvaluationInput 心跳判定输入参数
type HeartbeatEvaluationInput struct {
	FileExists bool
	MTime      int64 // 日志文件修改时间 (Unix 秒)
	LogTail    string
	ReadErr    error
	Now        time.Time
}

// EvaluateHeartbeatStatus 纯函数：根据心跳日志及元数据评估巡检健康项 (判跑分离)
func EvaluateHeartbeatStatus(in HeartbeatEvaluationInput) CheckItem {
	item := CheckItem{
		Category: "OPS",
		Name:     "最近心跳巡检",
	}

	now := in.Now
	if now.IsZero() {
		now = time.Now().UTC()
	}

	// 1. 读取失败异常 (包括远端采集错误、Base64解码错误等)
	if in.ReadErr != nil {
		item.Level = "CRIT"
		item.Detail = fmt.Sprintf("读取心跳日志失败: %v", in.ReadErr)
		return item
	}

	// 2. 日志文件缺失
	if !in.FileExists {
		item.Level = "CRIT"
		item.Detail = "心跳日志缺失 (/opt/xnlh/data/logs/heartbeat.log 不存在)"
		return item
	}

	trimmedLog := strings.TrimSpace(in.LogTail)
	// 3. 日志空白 (0 字节)
	if trimmedLog == "" {
		item.Level = "CRIT"
		item.Detail = "心跳日志为空 (0 字节, 无巡检记录)"
		return item
	}

	rawLines := strings.Split(trimmedLog, "\n")
	var lines []string
	for _, l := range rawLines {
		l = strings.TrimSpace(l)
		if l != "" {
			lines = append(lines, l)
		}
	}
	if len(lines) == 0 {
		item.Level = "CRIT"
		item.Detail = "心跳日志为空 (无有效记录行)"
		return item
	}

	// 倒序寻找最后一个合法的独立完整终态成功行 [OK] YYYY-MM-DD HH:MM:SS
	lastOkIdx := -1
	var lastOkTime time.Time
	var lastOkTsStr string

	for i := len(lines) - 1; i >= 0; i-- {
		tParsed, ok := parseOkLine(lines[i])
		if ok {
			lastOkIdx = i
			lastOkTime = tParsed
			lastOkTsStr = strings.TrimSpace(lines[i][len("[OK] "):])
			break
		}
	}

	// 检查是否有失败行或者时间戳格式损坏的行
	if lastOkIdx == -1 {
		// 没有任何合法 [OK] 行
		// 检查是否存在错误或 panic
		var failMsg string
		for i := len(lines) - 1; i >= 0; i-- {
			if isFailureLine(lines[i]) {
				failMsg = lines[i]
				break
			}
		}

		if failMsg != "" {
			item.Level = "CRIT"
			if in.MTime > 0 {
				failAge := now.Sub(time.Unix(in.MTime, 0)).Minutes()
				if failAge < 0 {
					failAge = 0.0
				}
				item.Detail = fmt.Sprintf("巡检失败 (%.1f 分钟前): %s", failAge, failMsg)
			} else {
				item.Detail = fmt.Sprintf("巡检失败: %s", failMsg)
			}
			return item
		}

		// 检查是否有带 [OK] 但损坏的行 (例如带非法后缀 [OK] ...MALFORMED)
		for i := len(lines) - 1; i >= 0; i-- {
			if strings.Contains(lines[i], "[OK]") {
				item.Level = "CRIT"
				item.Detail = fmt.Sprintf("心跳时间戳格式非法或损坏: %s", truncateString(lines[i], 80))
				return item
			}
		}

		// 既无 [OK] 也无明确 FAIL/Error，说明日志格式未知或不完整
		lastLine := lines[len(lines)-1]
		item.Level = "WARN"
		item.Detail = fmt.Sprintf("心跳日志格式未知或不完整: %s", truncateString(lastLine, 80))
		return item
	}

	// 存在合法 [OK] 行 (at lastOkIdx)
	// 检查在其后是否存在后续输出 (旧成功被后续新块覆盖)
	if lastOkIdx < len(lines)-1 {
		var subsequentFail string
		for i := lastOkIdx + 1; i < len(lines); i++ {
			if isFailureLine(lines[i]) {
				subsequentFail = lines[i]
				break
			}
		}

		if subsequentFail != "" {
			// 后续输出包含明确失败 -> CRIT
			item.Level = "CRIT"
			if in.MTime > 0 {
				failAge := now.Sub(time.Unix(in.MTime, 0)).Minutes()
				if failAge < 0 {
					failAge = 0.0
				}
				item.Detail = fmt.Sprintf("巡检失败 (新一轮失败覆盖旧成功, %.1f 分钟前): %s", failAge, subsequentFail)
			} else {
				item.Detail = fmt.Sprintf("巡检失败 (新一轮失败覆盖旧成功): %s", subsequentFail)
			}
			return item
		}

		// 检查后续输出是否为新一轮巡检进行中（如 [heartbeat] 开头）或未知新块
		lastLine := lines[len(lines)-1]
		hasNewRunPrefix := false
		for i := lastOkIdx + 1; i < len(lines); i++ {
			if strings.HasPrefix(lines[i], "[heartbeat]") {
				hasNewRunPrefix = true
				break
			}
		}

		item.Level = "WARN"
		if hasNewRunPrefix {
			item.Detail = fmt.Sprintf("巡检进行中 (新一轮未完成，最近成功于 %s): %s", lastOkTsStr, truncateString(lastLine, 80))
		} else {
			item.Detail = fmt.Sprintf("心跳日志存在未知后续输出 (最近成功于 %s): %s", lastOkTsStr, truncateString(lastLine, 80))
		}
		return item
	}

	// lastOkIdx == len(lines)-1: 最新终态行为合法完整的 [OK]
	// 严格未来时间校验：now 相等可过、now 之前正常，任何未来时间 (>now) 必须判 CRIT
	if lastOkTime.After(now) {
		diffSec := lastOkTime.Sub(now).Seconds()
		item.Level = "CRIT"
		item.Detail = fmt.Sprintf("心跳时间来自未来 (领先 %.1f 秒): %s", diffSec, lastOkTsStr)
		return item
	}

	// 时效判断：调度周期为 5 分钟 (CronHeartbeat */5 * * * *)
	// 本批显示策略：距今 <=15m 为正常 OK；15m~60m 判定为停更 WARN (系统 DEGRADED)；>60m 判定为严重停更 CRIT (系统 CRITICAL)
	ageMin := now.Sub(lastOkTime).Minutes()
	if ageMin < 0 {
		ageMin = 0.0
	}

	if ageMin > 60.0 {
		item.Level = "CRIT"
		item.Detail = fmt.Sprintf("心跳严重停更: %s (已停更 %.1f 分钟, 调度周期 5m)", lastOkTsStr, ageMin)
	} else if ageMin > 15.0 {
		item.Level = "WARN"
		item.Detail = fmt.Sprintf("心跳停更: %s (已停更 %.1f 分钟, 调度周期 5m)", lastOkTsStr, ageMin)
	} else {
		item.Level = "OK"
		item.Detail = fmt.Sprintf("正常: %s (%.1f 分钟前更新)", lastOkTsStr, ageMin)
	}

	return item
}

// parseOkLine 严格解析独立完整终态行: ^\[OK\] \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$
func parseOkLine(line string) (time.Time, bool) {
	trimmed := strings.TrimSpace(line)
	if !strings.HasPrefix(trimmed, "[OK] ") {
		return time.Time{}, false
	}
	if len(trimmed) != 24 {
		return time.Time{}, false
	}
	tsStr := trimmed[len("[OK] "):]
	t, err := time.Parse("2006-01-02 15:04:05", tsStr)
	if err != nil {
		return time.Time{}, false
	}
	return t, true
}

func isFailureLine(line string) bool {
	upper := strings.ToUpper(line)
	if strings.Contains(upper, "[FAIL") {
		return true
	}
	if strings.HasPrefix(upper, "ERROR:") || strings.Contains(upper, " ERROR: ") || strings.HasPrefix(line, "Error:") {
		return true
	}
	if strings.Contains(line, "panicked at") || strings.HasPrefix(line, "panic:") {
		return true
	}
	if strings.Contains(line, "Caused by:") {
		return true
	}
	if strings.Contains(upper, "FAILURE") {
		return true
	}
	return false
}

func truncateString(s string, maxLen int) string {
	if len(s) <= maxLen {
		return s
	}
	return s[:maxLen] + "..."
}
