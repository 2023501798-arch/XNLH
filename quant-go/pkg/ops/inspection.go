package ops

import (
	"fmt"
	"math"
	"os"
	"path/filepath"
	"strings"
	"time"
	"xnlh/ops/pkg/db"
)

// Inspection never creates/downloads a snapshot. The caller supplies an already authorized local copy.
func openInspectionDB(path string) (*db.DB, error) {
	if strings.TrimSpace(path) == "" {
		return nil, fmt.Errorf("需要指定本地数据库副本路径")
	}
	resolved, err := filepath.EvalSymlinks(path)
	if err != nil {
		return nil, fmt.Errorf("核查副本 %q: %w", path, err)
	}
	resolved, err = filepath.Abs(resolved)
	if err != nil {
		return nil, err
	}
	if resolved == "/opt/xnlh" || strings.HasPrefix(resolved, "/opt/xnlh/") {
		return nil, fmt.Errorf("禁止以核查入口读取生产运行区: %s；请使用已获批下载的副本", resolved)
	}
	info, err := os.Stat(resolved)
	if err != nil || !info.Mode().IsRegular() {
		return nil, fmt.Errorf("核查输入不是可读普通文件: %s", resolved)
	}
	return db.OpenReadOnly(resolved)
}
func validInspectionEquity(eq *db.EquityRecord, now time.Time) error {
	if eq == nil {
		return fmt.Errorf("没有权益记录")
	}
	for _, v := range []float64{eq.Equity, eq.Capital} {
		if math.IsNaN(v) || math.IsInf(v, 0) || v < 0 {
			return fmt.Errorf("权益/本金不是有限非负值")
		}
	}
	if eq.Positions < 0 {
		return fmt.Errorf("持仓数量为负")
	}
	ts, err := db.ParseDBTime(eq.Timestamp)
	if err != nil {
		return err
	}
	if ts.After(now) {
		return fmt.Errorf("权益时间来自未来: %s", eq.Timestamp)
	}
	return nil
}
func inspectionPositions(d *db.DB, now time.Time) ([]db.PositionSnapshot, error) {
	rows, err := d.RawConn().Query("SELECT symbol,size,entry_price,mark_price,ts FROM position_snapshots WHERE ts=(SELECT MAX(ts) FROM position_snapshots)")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var positions []db.PositionSnapshot
	flat, total := 0, 0
	seen := map[string]bool{}
	for rows.Next() {
		var p db.PositionSnapshot
		if err := rows.Scan(&p.Symbol, &p.Size, &p.EntryPrice, &p.MarkPrice, &p.Timestamp); err != nil {
			return nil, err
		}
		total++
		ts, err := db.ParseDBTime(p.Timestamp)
		if err != nil {
			return nil, err
		}
		if ts.After(now) {
			return nil, fmt.Errorf("持仓快照时间来自未来")
		}
		if strings.TrimSpace(p.Symbol) == "" {
			return nil, fmt.Errorf("持仓标的为空")
		}
		for _, v := range []float64{p.Size, p.EntryPrice, p.MarkPrice} {
			if math.IsNaN(v) || math.IsInf(v, 0) {
				return nil, fmt.Errorf("持仓 %s 包含非有限数值", p.Symbol)
			}
		}
		if p.Symbol == "__FLAT__" {
			if p.Size != 0 {
				return nil, fmt.Errorf("空仓哨兵数量非零")
			}
			flat++
			continue
		}
		if p.Size == 0 || p.EntryPrice <= 0 || p.MarkPrice < 0 {
			return nil, fmt.Errorf("持仓 %s 数量或价格无效", p.Symbol)
		}
		if seen[p.Symbol] {
			return nil, fmt.Errorf("持仓批次含重复标的: %s", p.Symbol)
		}
		seen[p.Symbol] = true
		if p.Size > 0 {
			p.Side = "LONG"
		} else {
			p.Side = "SHORT"
		}
		positions = append(positions, p)
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	if total == 0 || (flat > 0 && len(positions) > 0) || flat > 1 {
		return nil, fmt.Errorf("持仓批次缺失或空仓哨兵与真实持仓冲突")
	}
	return positions, nil
}

// Shared validation prevents check, doctor and diff from interpreting a failed read as normal.
func inspectDatabase(d *db.DB, now time.Time) ([]CheckItem, map[string]int64, bool) {
	var items []CheckItem
	invalid := false
	addFailure := func(category, name string, err error) {
		invalid = true
		items = append(items, CheckItem{Level: "CRIT", Category: category, Name: name, Detail: "读取/校验失败: " + err.Error()})
	}
	stats := d.TableStats()
	tables := []string{"trades", "equity", "position_snapshots", "signals", "event_log", "shadow_state"}
	tablesOK := true
	for _, table := range tables {
		if stats[table] < 0 {
			tablesOK = false
			addFailure("DB", "表 "+table, fmt.Errorf("表不存在或查询失败"))
		}
	}
	if tablesOK {
		items = append(items, CheckItem{Level: "OK", Category: "DB", Name: "核心表完整性", Detail: fmt.Sprintf("trades: %d | equity: %d | snaps: %d | signals: %d", stats["trades"], stats["equity"], stats["position_snapshots"], stats["signals"])})
	}
	tripped, reason, err := d.ReadBreakerState()
	if err != nil {
		addFailure("RISK", "风控断路器", err)
	} else {
		level, detail := "OK", "副本记录未熔断"
		if tripped {
			level = "CRIT"
			detail = "副本记录已熔断: " + reason
		}
		items = append(items, CheckItem{Level: level, Category: "RISK", Name: "风控断路器", Detail: detail})
	}
	eq, err := d.GetLatestEquity()
	if err == nil {
		err = validInspectionEquity(eq, now)
	}
	if err != nil {
		addFailure("STATE", "Equity 记录", err)
	} else {
		ts, _ := db.ParseDBTime(eq.Timestamp)
		age := now.Sub(ts).Minutes()
		level := "OK"
		if age > 15 {
			level = "WARN"
		}
		items = append(items, CheckItem{Level: level, Category: "STATE", Name: "Equity 新鲜度", Detail: fmt.Sprintf("权益: $%.2f | 持仓数: %d | 时间: %s UTC (%.1f 分钟前)", eq.Equity, eq.Positions, eq.Timestamp, age)})
	}
	positions, err := inspectionPositions(d, now)
	if err != nil {
		addFailure("STATE", "持仓快照", err)
	} else {
		var batchTS string
		if err := d.RawConn().QueryRow("SELECT MAX(ts) FROM position_snapshots").Scan(&batchTS); err != nil {
			addFailure("STATE", "持仓快照", err)
		} else {
			batchTime, _ := db.ParseDBTime(batchTS)
			level := "OK"
			if now.Sub(batchTime) > 15*time.Minute || (eq != nil && eq.Positions != len(positions)) {
				level = "WARN"
			}
			items = append(items, CheckItem{Level: level, Category: "STATE", Name: "持仓快照", Detail: fmt.Sprintf("副本批次 %s UTC | %d 个活跃仓位", batchTS, len(positions))})
		}
	}
	entry, e1 := d.GetAllShadowKeys("entry_time_")
	sl, e2 := d.GetAllShadowKeys("sl_cloid_")
	if e1 != nil {
		addFailure("STATE", "跟踪状态键", e1)
	} else if e2 != nil {
		addFailure("STATE", "跟踪状态键", e2)
	} else {
		items = append(items, CheckItem{Level: "OK", Category: "STATE", Name: "跟踪状态键", Detail: fmt.Sprintf("entry_time: %d | sl_cloid: %d；键存在不等于交易所保护已验收", len(entry), len(sl))})
	}
	alerts, err := d.GetActiveSlAlerts()
	if err != nil {
		addFailure("RISK", "止损告警记录", err)
	} else if len(alerts) > 0 {
		symbols := []string{}
		for _, alert := range alerts {
			symbols = append(symbols, alert.Symbol)
		}
		items = append(items, CheckItem{Level: "WARN", Category: "RISK", Name: "止损告警记录", Detail: "副本记录挂设失败告警: " + strings.Join(symbols, ",")})
	}
	return items, stats, invalid
}

// ServiceStatusScript contains no database access or remote file writes.
const ServiceStatusScript = "REAL=$(systemctl is-active xnlh-real.service 2>/dev/null)\nDASH=$(systemctl is-active xnlh-dashboard.service 2>/dev/null)\nMKT=$(systemctl is-active xnlh-market-collector.service 2>/dev/null)\nprintf 'SVC_REAL:%s\\nSVC_DASH:%s\\nSVC_MKT:%s\\n' \"$REAL\" \"$DASH\" \"$MKT\"\n"

func doctorDatabaseResults(path string, now time.Time) []DoctorResult {
	d, err := openInspectionDB(path)
	if err != nil {
		return []DoctorResult{{Category: "DATABASE", Name: "本地 trading_log.db", Status: "FAIL", Detail: err.Error()}}
	}
	defer d.Close()
	items, _, _ := inspectDatabase(d, now)
	results := []DoctorResult{{Category: "DATABASE", Name: "本地 trading_log.db", Status: "PASS", Detail: "只读打开本地输入: " + d.Path()}}
	for _, item := range items {
		status := "PASS"
		if item.Level == "CRIT" {
			status = "FAIL"
		} else if item.Level == "WARN" {
			status = "WARN"
		}
		results = append(results, DoctorResult{Category: item.Category, Name: item.Name, Status: status, Detail: item.Detail})
	}
	return results
}
func doctorServiceResults(out string) []DoctorResult {
	fields := map[string]string{}
	for _, line := range strings.Split(out, "\n") {
		pair := strings.SplitN(strings.TrimSpace(line), ":", 2)
		if len(pair) == 2 {
			fields[pair[0]] = pair[1]
		}
	}
	var results []DoctorResult
	for _, svc := range []struct{ key, name string }{{"SVC_REAL", "xnlh-real"}, {"SVC_DASH", "xnlh-dashboard"}, {"SVC_MKT", "xnlh-market-collector"}} {
		state := fields[svc.key]
		status := "PASS"
		if state != "active" {
			status = "FAIL"
		}
		if state == "" {
			state = "未取得服务状态"
		}
		results = append(results, DoctorResult{Category: "SERVICE", Name: svc.name, Status: status, Detail: state + "；未查询生产财务"})
	}
	return results
}
