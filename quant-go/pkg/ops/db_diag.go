package ops

import (
	"context"
	"database/sql"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/db"
	"xnlh/ops/pkg/output"
)

// DBDiagOptions 数据库诊断选项
type DBDiagOptions struct {
	Action      string // "freshness" (默认), "tables", "stats", "integrity"
	TargetDB    string // "trading", "universe", "alpha", "hl", "all"
	TargetTable string
}

// FreshnessItem 单表新鲜度报告
type FreshnessItem struct {
	DBName    string `json:"db_name"`
	Table     string `json:"table"`
	LatestTS  string `json:"latest_ts"`
	RowCount  int64  `json:"row_count"`
	Age       string `json:"age"`
	IsStale   bool   `json:"is_stale"`
	Threshold string `json:"threshold"`
	Status    string `json:"status"` // "OK", "STALE", "EMPTY", "MISSING"
}

// EquityGap 记录丢点区间
type EquityGap struct {
	PrevTS string  `json:"prev_ts"`
	NextTS string  `json:"next_ts"`
	GapSec float64 `json:"gap_seconds"`
}

// EquityContinuityReport 连续性报告
type EquityContinuityReport struct {
	DBPath          string      `json:"db_path"`
	PointsChecked   int         `json:"points_checked"`
	MaxGapSec       float64     `json:"max_gap_sec"`
	GapThresholdSec float64     `json:"gap_threshold_sec"`
	GapsCount       int         `json:"gaps_count"`
	Gaps            []EquityGap `json:"gaps,omitempty"`
	Status          string      `json:"status"` // "OK", "GAP_DETECTED", "NO_DATA", "ERR"
	Detail          string      `json:"detail"`
}

// DBStatsItem 数据库指标报告
type DBStatsItem struct {
	Name        string  `json:"name"`
	Path        string  `json:"path"`
	SizeMB      float64 `json:"size_mb"`
	JournalMode string  `json:"journal_mode"`
	Integrity   string  `json:"integrity"` // "ok" or error
	TableCount  int     `json:"table_count"`
}

// RunDBDiag 执行 SQLite 多维只读诊断 (第九轮: 严格只读 mode=ro)
func RunDBDiag(ctx context.Context, cfg *config.Config, p *output.Printer, opts DBDiagOptions) error {
	action := strings.ToLower(strings.TrimSpace(opts.Action))
	if action == "" {
		action = "freshness"
	}

	dbMap := map[string]string{
		"trading":  cfg.TradingDBPath,
		"universe": cfg.UniverseDBPath,
		"alpha":    cfg.AlphaOSDBPath,
		"hl":       filepath.Join(cfg.ProjectRoot, "quant", "data", "hyperliquid_1h.db"),
	}

	switch action {
	case "freshness":
		return runFreshnessCheck(ctx, cfg, dbMap, p)
	case "continuity":
		return runContinuityCheck(ctx, cfg, dbMap, p)
	case "integrity":
		return runIntegrityCheck(ctx, dbMap, p)
	case "stats":
		return runStatsCheck(ctx, dbMap, p)
	case "tables":
		return runTablesCheck(ctx, dbMap, opts.TargetDB, p)
	default:
		return fmt.Errorf("未知 db 动作: %s (可选: freshness, continuity, integrity, stats, tables)", action)
	}
}

// CheckEquityContinuity 检查 trading_log.db 中 equity 表最近 24 小时的采样连续性 (阈值默认 90 秒)
func CheckEquityContinuity(ctx context.Context, tradingDBPath string, gapThreshold time.Duration) EquityContinuityReport {
	if gapThreshold <= 0 {
		gapThreshold = 90 * time.Second
	}
	report := EquityContinuityReport{
		DBPath:          tradingDBPath,
		GapThresholdSec: gapThreshold.Seconds(),
		Status:          "OK",
	}

	if _, err := os.Stat(tradingDBPath); err != nil {
		report.Status = "ERR"
		report.Detail = "数据库文件不存在"
		return report
	}

	d, err := db.OpenReadOnly(tradingDBPath)
	if err != nil {
		report.Status = "ERR"
		report.Detail = fmt.Sprintf("无法只读打开数据库: %v", err)
		return report
	}
	defer d.Close()

	var maxTSStr sql.NullString
	_ = d.RawConn().QueryRowContext(ctx, "SELECT max(ts) FROM equity").Scan(&maxTSStr)
	if !maxTSStr.Valid || maxTSStr.String == "" {
		report.Status = "NO_DATA"
		report.Detail = "equity 表无数据"
		return report
	}

	maxT, err := db.ParseDBTime(maxTSStr.String)
	if err != nil {
		report.Status = "ERR"
		report.Detail = fmt.Sprintf("解析最大时间戳失败: %v", err)
		return report
	}

	startTime := maxT.Add(-24 * time.Hour)
	startTimeStr := startTime.UTC().Format("2006-01-02 15:04:05")

	rows, err := d.RawConn().QueryContext(ctx, "SELECT ts FROM equity WHERE ts >= ? ORDER BY ts ASC", startTimeStr)
	if err != nil {
		report.Status = "ERR"
		report.Detail = fmt.Sprintf("查询 equity 失败: %v", err)
		return report
	}
	defer rows.Close()

	var prevT time.Time
	var prevTS string
	var maxGap float64

	for rows.Next() {
		var ts string
		if err := rows.Scan(&ts); err != nil {
			continue
		}
		tParsed, errParse := db.ParseDBTime(ts)
		if errParse != nil {
			continue
		}

		report.PointsChecked++
		if !prevT.IsZero() {
			gap := tParsed.Sub(prevT).Seconds()
			if gap > maxGap {
				maxGap = gap
			}
			if gap > gapThreshold.Seconds() {
				report.Gaps = append(report.Gaps, EquityGap{
					PrevTS: prevTS,
					NextTS: ts,
					GapSec: gap,
				})
			}
		}
		prevT = tParsed
		prevTS = ts
	}

	report.MaxGapSec = maxGap
	report.GapsCount = len(report.Gaps)
	if report.GapsCount > 0 {
		report.Status = "GAP_DETECTED"
		report.Detail = fmt.Sprintf("检出 %d 次采样间隔超过 %.0f 秒", report.GapsCount, gapThreshold.Seconds())
	} else {
		report.Status = "OK"
		report.Detail = "未发现丢点"
	}

	return report
}

func runContinuityCheck(ctx context.Context, cfg *config.Config, dbMap map[string]string, p *output.Printer) error {
	report := CheckEquityContinuity(ctx, dbMap["trading"], 90*time.Second)
	if p.Format() == output.FormatJSON {
		return p.PrintJSON(report)
	}

	p.PrintInfo("\n=== XNLH 账户权益序列采样连续性核查 (阈值: %.0fs) ===\n\n", report.GapThresholdSec)
	p.PrintInfo("  数据库路径: %s\n", report.DBPath)
	p.PrintInfo("  扫描点数:   %d\n", report.PointsChecked)
	p.PrintInfo("  最大间隔:   %.1fs\n", report.MaxGapSec)
	p.PrintInfo("  检出断档:   %d 次\n", report.GapsCount)
	p.PrintInfo("  状态:       %s\n\n", report.Status)
	if len(report.Gaps) > 0 {
		p.PrintInfo("断档明细列表:\n")
		for i, g := range report.Gaps {
			p.PrintInfo("  %d. %s -> %s (断档时长: %.1fs)\n", i+1, g.PrevTS, g.NextTS, g.GapSec)
		}
		p.PrintInfo("\n")
	}
	return nil
}

func runFreshnessCheck(ctx context.Context, cfg *config.Config, dbMap map[string]string, p *output.Printer) error {
	start := time.Now()
	var items []FreshnessItem

	checks := []struct {
		dbKey          string
		dbName         string
		table          string
		tsCol          string
		staleThreshold time.Duration
	}{
		{"trading", "trading_log.db", "equity", "ts", 20 * time.Minute},
		{"trading", "trading_log.db", "position_snapshots", "ts", 20 * time.Minute},
		{"trading", "trading_log.db", "trades", "ts", 48 * time.Hour},
		{"trading", "trading_log.db", "event_log", "timestamp", 24 * time.Hour},
		{"trading", "trading_log.db", "pool_symbols", "updated_at", 15 * 24 * time.Hour},
		{"universe", "universe.db", "rolling_eval", "evaluated_at", 15 * 24 * time.Hour},
		{"universe", "universe.db", "asset_scores", "scored_at", 15 * 24 * time.Hour},
	}

	for _, c := range checks {
		path := dbMap[c.dbKey]
		if _, err := os.Stat(path); err != nil {
			items = append(items, FreshnessItem{
				DBName:    c.dbName,
				Table:     c.table,
				Status:    "MISSING",
				Threshold: output.FormatDuration(c.staleThreshold),
			})
			continue
		}

		d, err := db.OpenReadOnly(path)
		if err != nil {
			items = append(items, FreshnessItem{
				DBName:    c.dbName,
				Table:     c.table,
				Status:    "ERR_OPEN",
				Threshold: output.FormatDuration(c.staleThreshold),
			})
			continue
		}

		var count int64
		_ = d.RawConn().QueryRowContext(ctx, fmt.Sprintf("SELECT count(*) FROM %s", c.table)).Scan(&count)

		tsCol := c.tsCol
		if detected := detectTimestampColumn(ctx, d, c.table); detected != "" {
			tsCol = detected
		}

		var latestTS sql.NullString
		if tsCol != "" {
			_ = d.RawConn().QueryRowContext(ctx, fmt.Sprintf("SELECT max(%s) FROM %s", tsCol, c.table)).Scan(&latestTS)
		}
		_ = d.Close()

		if !latestTS.Valid || latestTS.String == "" {
			items = append(items, FreshnessItem{
				DBName:    c.dbName,
				Table:     c.table,
				RowCount:  count,
				Status:    "EMPTY",
				Threshold: output.FormatDuration(c.staleThreshold),
			})
			continue
		}

		tParsed, errParse := db.ParseDBTime(latestTS.String)
		ageStr := "-"
		isStale := false
		status := "OK"
		if errParse == nil {
			age := time.Since(tParsed)
			ageStr = output.FormatAge(tParsed)
			if age > c.staleThreshold {
				isStale = true
				status = "STALE"
			}
		}

		items = append(items, FreshnessItem{
			DBName:    c.dbName,
			Table:     c.table,
			LatestTS:  latestTS.String,
			RowCount:  count,
			Age:       ageStr,
			IsStale:   isStale,
			Threshold: output.FormatDuration(c.staleThreshold),
			Status:    status,
		})
	}

	contReport := CheckEquityContinuity(ctx, dbMap["trading"], 90*time.Second)
	duration := time.Since(start).Milliseconds()

	if p.Format() == output.FormatJSON {
		return p.PrintJSON(map[string]interface{}{
			"duration_ms":       duration,
			"items":             items,
			"equity_continuity": contReport,
		})
	}

	p.PrintInfo("\n=== XNLH 生产数据库关键表数据新鲜度看板 (耗时: %d ms) ===\n\n", duration)
	p.PrintInfo("%-18s %-20s %-8s %-12s %-12s %-12s %s\n",
		"数据库", "数据表", "状态", "记录行数", "数据新鲜度", "老化阈值", "最新入库时间 (UTC)")
	p.PrintInfo(strings.Repeat("-", 100) + "\n")

	for _, it := range items {
		statusTag := ""
		switch it.Status {
		case "OK":
			statusTag = "\033[32m[OK]\033[0m"
		case "STALE":
			statusTag = "\033[33m[STALE]\033[0m"
		case "EMPTY":
			statusTag = "\033[34m[EMPTY]\033[0m"
		case "MISSING":
			statusTag = "\033[31m[MISSING]\033[0m"
		default:
			statusTag = fmt.Sprintf("[%s]", it.Status)
		}
		p.PrintInfo("%-18s %-20s %-16s %-12d %-12s %-12s %s\n",
			it.DBName, it.Table, statusTag, it.RowCount, it.Age, it.Threshold, it.LatestTS)
	}
	p.PrintInfo(strings.Repeat("-", 100) + "\n\n")

	p.PrintInfo("--- 账户权益序列采样连续性 (最近 24h, 阈值 90s) ---\n")
	if contReport.Status == "OK" {
		p.PrintInfo("  \033[32m[PASS]\033[0m 采样点: %d, 最大间隔: %.1fs, 丢点次数 (>90s): 0\n\n",
			contReport.PointsChecked, contReport.MaxGapSec)
	} else if contReport.Status == "GAP_DETECTED" {
		p.PrintInfo("  \033[33m[WARN]\033[0m 采样点: %d, 最大间隔: %.1fs, 检出 %d 次丢点 (>90s):\n",
			contReport.PointsChecked, contReport.MaxGapSec, contReport.GapsCount)
		for _, g := range contReport.Gaps {
			p.PrintInfo("    - %s -> %s (间隔 %.1fs)\n", g.PrevTS, g.NextTS, g.GapSec)
		}
		p.PrintInfo("\n")
	} else {
		p.PrintInfo("  [%s] %s\n\n", contReport.Status, contReport.Detail)
	}
	return nil
}

func runIntegrityCheck(ctx context.Context, dbMap map[string]string, p *output.Printer) error {
	p.PrintInfo("\n=== XNLH 生产数据库完整性只读校验 (PRAGMA integrity_check) ===\n\n")

	type res struct {
		Name   string `json:"name"`
		Status string `json:"status"`
		Detail string `json:"detail"`
	}
	var results []res

	for name, path := range dbMap {
		if _, err := os.Stat(path); err != nil {
			results = append(results, res{Name: name, Status: "MISSING", Detail: "文件不存在"})
			continue
		}
		d, err := db.OpenReadOnly(path)
		if err != nil {
			results = append(results, res{Name: name, Status: "ERR_OPEN", Detail: err.Error()})
			continue
		}

		var checkRes string
		errScan := d.RawConn().QueryRowContext(ctx, "PRAGMA quick_check").Scan(&checkRes)
		if errScan != nil {
			checkRes = fmt.Sprintf("检查失败: %v", errScan)
		}
		_ = d.Close()

		status := "PASS"
		if checkRes != "ok" {
			status = "FAIL"
		}
		results = append(results, res{Name: name, Status: status, Detail: checkRes})
	}

	if p.Format() == output.FormatJSON {
		return p.PrintJSON(results)
	}

	for _, r := range results {
		tag := "\033[32m[PASS]\033[0m"
		if r.Status != "PASS" {
			tag = "\033[31m[FAIL]\033[0m"
		}
		p.PrintInfo("  %-16s %-14s 校验结果: %s\n", tag, r.Name, r.Detail)
	}
	p.PrintInfo("\n")
	return nil
}

func runStatsCheck(ctx context.Context, dbMap map[string]string, p *output.Printer) error {
	var items []DBStatsItem

	for name, path := range dbMap {
		fi, err := os.Stat(path)
		if err != nil {
			continue
		}
		sizeMB := float64(fi.Size()) / (1024 * 1024)

		d, errDB := db.OpenReadOnly(path)
		if errDB != nil {
			continue
		}

		var journalMode string
		_ = d.RawConn().QueryRowContext(ctx, "PRAGMA journal_mode").Scan(&journalMode)

		var integrity string
		_ = d.RawConn().QueryRowContext(ctx, "PRAGMA quick_check").Scan(&integrity)

		rows, _ := d.RawConn().QueryContext(ctx, "SELECT count(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
		var tableCount int
		if rows != nil {
			_ = rows.Scan(&tableCount)
			rows.Close()
		}
		_ = d.Close()

		items = append(items, DBStatsItem{
			Name:        name,
			Path:        path,
			SizeMB:      sizeMB,
			JournalMode: journalMode,
			Integrity:   integrity,
			TableCount:  tableCount,
		})
	}

	if p.Format() == output.FormatJSON {
		return p.PrintJSON(items)
	}

	p.PrintInfo("\n=== XNLH 生产数据库物理指标概览 ===\n\n")
	p.PrintInfo("%-12s %-10s %-14s %-12s %s\n", "数据库", "大小", "Journal Mode", "完整性", "物理路径")
	p.PrintInfo(strings.Repeat("-", 80) + "\n")
	for _, it := range items {
		p.PrintInfo("%-12s %-10.2fMB %-14s %-12s %s\n",
			it.Name, it.SizeMB, it.JournalMode, it.Integrity, it.Path)
	}
	p.PrintInfo(strings.Repeat("-", 80) + "\n\n")
	return nil
}

func runTablesCheck(ctx context.Context, dbMap map[string]string, targetDB string, p *output.Printer) error {
	if targetDB == "" {
		targetDB = "trading"
	}
	path, ok := dbMap[targetDB]
	if !ok {
		return fmt.Errorf("未知数据库目标: %s", targetDB)
	}

	d, err := db.OpenReadOnly(path)
	if err != nil {
		return fmt.Errorf("打开数据库失败: %w", err)
	}
	defer d.Close()

	rows, err := d.RawConn().QueryContext(ctx, "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
	if err != nil {
		return err
	}
	defer rows.Close()

	type tableStat struct {
		Name  string `json:"name"`
		Rows  int64  `json:"rows"`
	}
	var tables []tableStat

	for rows.Next() {
		var name string
		_ = rows.Scan(&name)
		var cnt int64
		_ = d.RawConn().QueryRowContext(ctx, fmt.Sprintf("SELECT count(*) FROM %s", name)).Scan(&cnt)
		tables = append(tables, tableStat{Name: name, Rows: cnt})
	}

	if p.Format() == output.FormatJSON {
		return p.PrintJSON(tables)
	}

	p.PrintInfo("\n=== %s 数据库表清单 (%s) ===\n\n", targetDB, path)
	p.PrintInfo("%-28s %s\n", "数据表名", "行数 (count)")
	p.PrintInfo(strings.Repeat("-", 45) + "\n")
	for _, t := range tables {
		p.PrintInfo("%-28s %d\n", t.Name, t.Rows)
	}
	p.PrintInfo("\n")
	return nil
}

func detectTimestampColumn(ctx context.Context, d *db.DB, table string) string {
	rows, err := d.RawConn().QueryContext(ctx, fmt.Sprintf("PRAGMA table_info(%s)", table))
	if err != nil {
		return ""
	}
	defer rows.Close()

	candidates := []string{
		"ts", "timestamp", "eval_date", "updated_at", "selected_at", "evaluated_at", "scored_at",
		"created_at", "time", "date", "entry_time",
	}
	candMap := make(map[string]int)
	for i, c := range candidates {
		candMap[c] = i
	}

	bestCol := ""
	bestPriority := 9999

	for rows.Next() {
		var cid int
		var name, colType string
		var notNull, pk int
		var dfltVal sql.NullString
		if err := rows.Scan(&cid, &name, &colType, &notNull, &dfltVal, &pk); err == nil {
			nameLower := strings.ToLower(name)
			if prio, ok := candMap[nameLower]; ok && prio < bestPriority {
				bestCol = name
				bestPriority = prio
			}
		}
	}
	return bestCol
}

