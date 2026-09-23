package ops

import (
	"encoding/json"
	"fmt"
	"os"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/db"
)

// CheckItem 检查单项
type CheckItem struct {
	Level       string `json:"level"` // "OK", "WARN", "CRIT"
	Category    string `json:"category"`
	Name        string `json:"name"`
	Detail      string `json:"detail"`
}

// CheckReport 完整健康检查报告
type CheckReport struct {
	Timestamp   string      `json:"timestamp"`
	DurationMs  int64       `json:"duration_ms"`
	DBPath      string      `json:"db_path"`
	Passed      bool        `json:"passed"`
	Items       []CheckItem `json:"items"`
	TableStats  map[string]int64 `json:"table_stats"`
}

// RunCheck 极速本地 DB 与状态健康核验 (替代 healthcheck.py)
func RunCheck(cfg *config.Config, strict bool, asJSON bool) (int, error) {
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
	for _, it := range items {
		if it.Level == "CRIT" {
			hasCrit = true
			break
		}
	}

	report := CheckReport{
		Timestamp:  time.Now().UTC().Format(time.RFC3339),
		DurationMs: duration,
		DBPath:     cfg.TradingDBPath,
		Passed:     !hasCrit,
		Items:      items,
		TableStats: stats,
	}

	if asJSON {
		b, _ := json.MarshalIndent(report, "", "  ")
		fmt.Println(string(b))
		if hasCrit && strict {
			return 1, nil
		}
		return 0, nil
	}

	printCheckReport(report)

	if hasCrit && strict {
		return 1, nil
	}
	return 0, nil
}

func printCheckReport(r CheckReport) {
	fmt.Printf("\n=== XNLH 本地状态体检 (耗时: %d ms) ===\n", r.DurationMs)
	fmt.Printf("数据库: %s\n\n", r.DBPath)

	for _, it := range r.Items {
		switch it.Level {
		case "OK":
			fmt.Printf("  [OK]   %-14s %s\n", it.Name, it.Detail)
		case "WARN":
			fmt.Printf("  [WARN] %-14s %s\n", it.Name, it.Detail)
		case "CRIT":
			fmt.Printf("  [CRIT] %-14s %s\n", it.Name, it.Detail)
		}
	}

	fmt.Println()
	if r.Passed {
		fmt.Printf("体检结论: [通过] 0 致命项 (耗时 %d ms)\n\n", r.DurationMs)
	} else {
		fmt.Fprintf(os.Stderr, "体检结论: [警告/异常] 存在 CRIT 致命项！(耗时 %d ms)\n\n", r.DurationMs)
	}
}
