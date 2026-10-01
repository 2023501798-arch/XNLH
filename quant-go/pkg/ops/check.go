package ops

import (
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

func runRemoteCheck(cfg *config.Config, opts CheckOptions) (int, error) {
	start := time.Now()

	runner := NewSSHRunner()
	if !runner.PickProxy() {
		return 2, fmt.Errorf("SSH 代理探测失败")
	}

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
HEARTBEAT=$(tail -n 1 /opt/xnlh/data/logs/heartbeat.log 2>/dev/null || echo "")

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
echo "HEARTBEAT:$HEARTBEAT"
`
	out, err := runner.RunSSH(remoteScript)
	if err != nil {
		return 1, fmt.Errorf("云端状态探针执行失败: %w", err)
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
	if hb := res["HEARTBEAT"]; hb != "" {
		items = append(items, CheckItem{
			Level:    "OK",
			Category: "OPS",
			Name:     "最近心跳巡检",
			Detail:   hb,
		})
	}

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
