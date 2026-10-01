package ops

import (
	"encoding/json"
	"fmt"
	"math"
	"strconv"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/db"
)

// TableDiff 单表行数对比
type TableDiff struct {
	Table       string `json:"table"`
	LocalCount  int64  `json:"local_count"`
	RemoteCount int64  `json:"remote_count"`
	Delta       int64  `json:"delta"` // LocalCount - RemoteCount
}

// EquityDiff 最新权益与新鲜度对比
type EquityDiff struct {
	LocalTS      string  `json:"local_ts"`
	RemoteTS     string  `json:"remote_ts"`
	LocalEquity  float64 `json:"local_equity"`
	RemoteEquity float64 `json:"remote_equity"`
	EquityDelta  float64 `json:"equity_delta"`
	LagMinutes   float64 `json:"lag_minutes"` // 本地比云端滞后时间 (分钟)
}

// BreakerDiff 断路器状态对比
type BreakerDiff struct {
	LocalStopped  bool   `json:"local_stopped"`
	RemoteStopped bool   `json:"remote_stopped"`
	LocalReason   string `json:"local_reason"`
	RemoteReason  string `json:"remote_reason"`
	Match         bool   `json:"match"`
}

// PositionDiff 单标的持仓差异
type PositionDiff struct {
	Symbol     string  `json:"symbol"`
	LocalSize  float64 `json:"local_size"`
	RemoteSize float64 `json:"remote_size"`
	Match      bool    `json:"match"`
}

// KeyValueDiff 影子状态关键键值比对
type KeyValueDiff struct {
	Key         string `json:"key"`
	LocalValue  string `json:"local_value"`
	RemoteValue string `json:"remote_value"`
	Match       bool   `json:"match"`
}

// DiffReport 综合对账报告
type DiffReport struct {
	Timestamp      string         `json:"timestamp"`
	IsSynchronized bool           `json:"is_synchronized"` // 表行数、持仓、断路器全部一致
	TableDiffs     []TableDiff    `json:"table_diffs"`
	EquityDiff     EquityDiff     `json:"equity_diff"`
	BreakerDiff    BreakerDiff    `json:"breaker_diff"`
	PositionDiffs  []PositionDiff `json:"position_diffs"`
	KeyDiffs       []KeyValueDiff `json:"key_diffs"`
}

// DBDataSnapshot 数据库状态快照 (解耦纯计算与 IO)
type DBDataSnapshot struct {
	TableCounts    map[string]int64
	LatestEquity   *db.EquityRecord
	BreakerStopped bool
	BreakerReason  string
	Positions      map[string]float64
	ShadowKeys     map[string]string
}

// DiffOptions 对账运行选项
type DiffOptions struct {
	AsJSON  bool
	Strict  bool // 若存在非同步则以退出码 1 退出
	Verbose bool // 输出全部 shadow_state 匹配行
}

// RunDiff 执行本地与云端生产数据库对账 (T-OPS-03)
func RunDiff(cfg *config.Config, opts DiffOptions) (int, error) {
	// 1. 读取本地数据库快照
	localDB, err := db.OpenReadOnly(cfg.TradingDBPath)
	if err != nil {
		return 1, fmt.Errorf("打开本地数据库失败 (%s): %w", cfg.TradingDBPath, err)
	}
	defer localDB.Close()

	localSnap, err := collectLocalSnapshot(localDB)
	if err != nil {
		return 1, fmt.Errorf("收集本地数据库快照失败: %w", err)
	}

	// 2. 远端收集数据库快照
	runner := NewSSHRunner()
	if !runner.PickProxy() {
		return 2, fmt.Errorf("SSH 代理探测失败")
	}

	remoteRaw, err := fetchRemoteRawSnapshot(runner)
	if err != nil {
		return 1, fmt.Errorf("获取云端数据库数据失败: %w", err)
	}

	remoteSnap, err := ParseRemoteSnapshot(remoteRaw)
	if err != nil {
		return 1, fmt.Errorf("解析云端快照数据失败: %w", err)
	}

	// 3. 纯计算对账报告
	report := ComputeDiff(localSnap, remoteSnap)

	// 4. 格式化输出
	if opts.AsJSON {
		b, errJSON := json.MarshalIndent(report, "", "  ")
		if errJSON != nil {
			return 1, errJSON
		}
		fmt.Println(string(b))
	} else {
		printDiffReport(report, opts.Verbose)
	}

	if opts.Strict && !report.IsSynchronized {
		return 1, nil
	}
	return 0, nil
}

func collectLocalSnapshot(d *db.DB) (DBDataSnapshot, error) {
	counts := d.TableStats()
	eq, err := d.GetLatestEquity()
	if err != nil {
		return DBDataSnapshot{}, err
	}
	stopped, reason := d.IsBreakerTripped()

	posList, err := d.GetLatestPositions()
	if err != nil {
		return DBDataSnapshot{}, err
	}
	positions := make(map[string]float64)
	for _, p := range posList {
		positions[p.Symbol] = p.Size
	}

	shadow := make(map[string]string)
	coreKeys := []string{"peak_equity", "day_start_equity", "daily_anchor_day", "consecutive_losses"}
	for _, k := range coreKeys {
		if val, ok := d.GetShadowStateKey(k); ok {
			shadow[k] = val
		}
	}
	allocKeys, _ := d.GetAllShadowKeys("alloc_")
	for _, k := range allocKeys {
		if val, ok := d.GetShadowStateKey(k); ok {
			shadow[k] = val
		}
	}

	return DBDataSnapshot{
		TableCounts:    counts,
		LatestEquity:   eq,
		BreakerStopped: stopped,
		BreakerReason:  reason,
		Positions:      positions,
		ShadowKeys:     shadow,
	}, nil
}

func fetchRemoteRawSnapshot(runner *SSHRunner) (string, error) {
	remoteScript := `
		DB="/opt/xnlh/data/trading_log.db"
		if [ ! -f "$DB" ]; then
			echo "ERR:DB_NOT_FOUND"
			exit 0
		fi
		TMP_BAK="/tmp/xnlh_diff_$$.db"
		sqlite3 "$DB" ".backup $TMP_BAK"
		TARGET="$TMP_BAK"
		if [ ! -f "$TARGET" ]; then
			TARGET="$DB"
		fi
		echo "---TABLES---"
		for t in trades equity position_snapshots signals event_log shadow_state; do
			cnt=$(sqlite3 "$TARGET" "SELECT count(*) FROM $t;" 2>/dev/null || echo -1)
			echo "$t:$cnt"
		done
		echo "---EQUITY---"
		sqlite3 -separator '|' "$TARGET" "SELECT ts, equity, capital, positions FROM equity ORDER BY ts DESC LIMIT 1;" 2>/dev/null
		echo "---BREAKER---"
		sqlite3 -separator '|' "$TARGET" "SELECT (SELECT value FROM shadow_state WHERE key='kill_switch_stopped'), (SELECT value FROM shadow_state WHERE key='kill_switch_reason');" 2>/dev/null
		echo "---POSITIONS---"
		sqlite3 -separator '|' "$TARGET" "SELECT symbol, size FROM position_snapshots WHERE ts = (SELECT MAX(ts) FROM position_snapshots) AND symbol != '__FLAT__' AND size != 0;" 2>/dev/null
		echo "---SHADOW---"
		sqlite3 -separator '|' "$TARGET" "SELECT key, value FROM shadow_state WHERE key IN ('peak_equity', 'day_start_equity', 'daily_anchor_day', 'consecutive_losses') OR key LIKE 'alloc_%' ORDER BY key;" 2>/dev/null
		rm -f "$TMP_BAK"
	`
	out, err := runner.RunSSH(remoteScript)
	if err != nil {
		return "", err
	}
	if strings.Contains(out, "ERR:DB_NOT_FOUND") {
		return "", fmt.Errorf("云端未找到 /opt/xnlh/data/trading_log.db")
	}
	return out, nil
}

// ParseRemoteSnapshot 纯函数：解析云端轻量对账格式
func ParseRemoteSnapshot(raw string) (DBDataSnapshot, error) {
	snap := DBDataSnapshot{
		TableCounts: make(map[string]int64),
		Positions:   make(map[string]float64),
		ShadowKeys:  make(map[string]string),
	}

	lines := strings.Split(raw, "\n")
	section := ""

	for _, line := range lines {
		l := strings.TrimSpace(line)
		if l == "" {
			continue
		}
		if strings.HasPrefix(l, "---") && strings.HasSuffix(l, "---") {
			section = strings.Trim(l, "-")
			continue
		}

		switch section {
		case "TABLES":
			parts := strings.SplitN(l, ":", 2)
			if len(parts) == 2 {
				cnt, _ := strconv.ParseInt(strings.TrimSpace(parts[1]), 10, 64)
				snap.TableCounts[strings.TrimSpace(parts[0])] = cnt
			}
		case "EQUITY":
			parts := strings.Split(l, "|")
			if len(parts) >= 4 {
				eq, _ := strconv.ParseFloat(strings.TrimSpace(parts[1]), 64)
				cap, _ := strconv.ParseFloat(strings.TrimSpace(parts[2]), 64)
				pos, _ := strconv.Atoi(strings.TrimSpace(parts[3]))
				snap.LatestEquity = &db.EquityRecord{
					Timestamp: strings.TrimSpace(parts[0]),
					Equity:    eq,
					Capital:   cap,
					Positions: pos,
				}
			}
		case "BREAKER":
			parts := strings.Split(l, "|")
			stoppedVal := strings.TrimSpace(parts[0])
			reasonVal := ""
			if len(parts) > 1 {
				reasonVal = strings.TrimSpace(parts[1])
			}
			snap.BreakerStopped = stoppedVal == "1" || strings.ToLower(stoppedVal) == "true"
			snap.BreakerReason = reasonVal
		case "POSITIONS":
			parts := strings.Split(l, "|")
			if len(parts) >= 2 {
				sym := strings.TrimSpace(parts[0])
				sz, _ := strconv.ParseFloat(strings.TrimSpace(parts[1]), 64)
				if sym != "" && sz != 0 {
					snap.Positions[sym] = sz
				}
			}
		case "SHADOW":
			parts := strings.SplitN(l, "|", 2)
			if len(parts) == 2 {
				k := strings.TrimSpace(parts[0])
				v := strings.TrimSpace(parts[1])
				snap.ShadowKeys[k] = v
			}
		}
	}

	return snap, nil
}

// ComputeDiff 纯函数：比对本地与云端快照，生成差分报告
func ComputeDiff(local, remote DBDataSnapshot) DiffReport {
	report := DiffReport{
		Timestamp:      time.Now().UTC().Format(time.RFC3339),
		IsSynchronized: true,
	}

	// 1. 表行数对比
	tables := []string{"trades", "equity", "position_snapshots", "signals", "event_log", "shadow_state"}
	for _, t := range tables {
		loc := local.TableCounts[t]
		rem := remote.TableCounts[t]
		delta := loc - rem
		if delta != 0 {
			report.IsSynchronized = false
		}
		report.TableDiffs = append(report.TableDiffs, TableDiff{
			Table:       t,
			LocalCount:  loc,
			RemoteCount: rem,
			Delta:       delta,
		})
	}

	// 2. 权益对比
	eqDiff := EquityDiff{}
	if local.LatestEquity != nil {
		eqDiff.LocalTS = local.LatestEquity.Timestamp
		eqDiff.LocalEquity = local.LatestEquity.Equity
	}
	if remote.LatestEquity != nil {
		eqDiff.RemoteTS = remote.LatestEquity.Timestamp
		eqDiff.RemoteEquity = remote.LatestEquity.Equity
	}
	eqDiff.EquityDelta = eqDiff.LocalEquity - eqDiff.RemoteEquity

	if eqDiff.LocalTS != "" && eqDiff.RemoteTS != "" {
		locTime, errL := db.ParseDBTime(eqDiff.LocalTS)
		remTime, errR := db.ParseDBTime(eqDiff.RemoteTS)
		if errL == nil && errR == nil {
			// 正数表示本地滞后于云端
			lag := remTime.Sub(locTime).Minutes()
			eqDiff.LagMinutes = lag
			if math.Abs(lag) > 1.0 {
				report.IsSynchronized = false
			}
		}
	}
	report.EquityDiff = eqDiff

	// 3. 断路器对比
	brkMatch := (local.BreakerStopped == remote.BreakerStopped)
	if !brkMatch {
		report.IsSynchronized = false
	}
	report.BreakerDiff = BreakerDiff{
		LocalStopped:  local.BreakerStopped,
		RemoteStopped: remote.BreakerStopped,
		LocalReason:   local.BreakerReason,
		RemoteReason:  remote.BreakerReason,
		Match:         brkMatch,
	}

	// 4. 持仓对比
	allSyms := make(map[string]bool)
	for s := range local.Positions {
		allSyms[s] = true
	}
	for s := range remote.Positions {
		allSyms[s] = true
	}
	for s := range allSyms {
		locSz := local.Positions[s]
		remSz := remote.Positions[s]
		match := math.Abs(locSz-remSz) < 1e-6
		if !match {
			report.IsSynchronized = false
		}
		report.PositionDiffs = append(report.PositionDiffs, PositionDiff{
			Symbol:     s,
			LocalSize:  locSz,
			RemoteSize: remSz,
			Match:      match,
		})
	}

	// 5. 影子状态键值对比
	allKeys := make(map[string]bool)
	for k := range local.ShadowKeys {
		allKeys[k] = true
	}
	for k := range remote.ShadowKeys {
		allKeys[k] = true
	}
	for k := range allKeys {
		locVal := local.ShadowKeys[k]
		remVal := remote.ShadowKeys[k]
		match := (locVal == remVal)
		if !match {
			report.IsSynchronized = false
		}
		report.KeyDiffs = append(report.KeyDiffs, KeyValueDiff{
			Key:         k,
			LocalValue:  locVal,
			RemoteValue: remVal,
			Match:       match,
		})
	}

	return report
}

func printDiffReport(report DiffReport, verbose bool) {
	fmt.Println()
	fmt.Println("======================================================================")
	fmt.Println("  XNLH 本地 vs 云端生产数据库状态对账 (xnlh-ctl diff)")
	fmt.Println("======================================================================")

	// 1. 同步概览状态
	if report.IsSynchronized {
		fmt.Printf("  总体同步状态: \033[32m[SYNCHRONIZED (完全同源一致)]\033[0m\n")
	} else {
		fmt.Printf("  总体同步状态: \033[33m[DRIFTED / OUTDATED (存在漂移或本地落后)]\033[0m\n")
		fmt.Println("  提示: 可执行 `xnlh-ctl sync [--backup]` 快速镜像最新生产数据库")
	}
	fmt.Println("----------------------------------------------------------------------")

	// 2. 表行数对比表
	fmt.Println("  [核心表记录条数对比]")
	fmt.Printf("    %-20s %10s %10s %10s\n", "Table", "Local", "Remote", "Diff")
	for _, t := range report.TableDiffs {
		diffStr := fmt.Sprintf("%+d", t.Delta)
		if t.Delta == 0 {
			diffStr = "0 (match)"
		}
		color := "\033[32m"
		if t.Delta != 0 {
			color = "\033[33m"
		}
		fmt.Printf("    %-20s %10d %10d %s%10s\033[0m\n", t.Table, t.LocalCount, t.RemoteCount, color, diffStr)
	}
	fmt.Println("----------------------------------------------------------------------")

	// 3. 最新权益与时间戳对比
	fmt.Println("  [最新权益与时间差]")
	eq := report.EquityDiff
	fmt.Printf("    本地最新时间戳: %s (权益: $%.2f)\n", eq.LocalTS, eq.LocalEquity)
	fmt.Printf("    云端最新时间戳: %s (权益: $%.2f)\n", eq.RemoteTS, eq.RemoteEquity)
	if eq.LagMinutes > 1.0 {
		fmt.Printf("    时效偏差:       \033[33m本地落后云端 %.1f 分钟\033[0m (权益差: $%.2f)\n", eq.LagMinutes, eq.EquityDelta)
	} else if eq.LagMinutes < -1.0 {
		fmt.Printf("    时效偏差:       \033[36m本地超前云端 %.1f 分钟\033[0m\n", -eq.LagMinutes)
	} else {
		fmt.Printf("    时效偏差:       \033[32m完全同步 (< 1分钟)\033[0m\n")
	}
	fmt.Println("----------------------------------------------------------------------")

	// 4. 断路器对比
	brk := report.BreakerDiff
	fmt.Println("  [风控断路器状态]")
	locBrkStr := "NORMAL"
	if brk.LocalStopped {
		locBrkStr = "TRIPPED (" + brk.LocalReason + ")"
	}
	remBrkStr := "NORMAL"
	if brk.RemoteStopped {
		remBrkStr = "TRIPPED (" + brk.RemoteReason + ")"
	}

	if brk.Match {
		fmt.Printf("    两端断路器状态一致: \033[32m%s\033[0m\n", locBrkStr)
	} else {
		fmt.Printf("    \033[31m[MISMATCH] 本地: %s vs 云端: %s\033[0m\n", locBrkStr, remBrkStr)
	}
	fmt.Println("----------------------------------------------------------------------")

	// 5. 持仓对比
	fmt.Println("  [最新持仓快照对比]")
	if len(report.PositionDiffs) == 0 {
		fmt.Println("    两端最新批次均为空仓 (__FLAT__)")
	} else {
		for _, p := range report.PositionDiffs {
			if p.Match {
				fmt.Printf("    %-10s Size: %8.4f  \033[32m[MATCH]\033[0m\n", p.Symbol, p.LocalSize)
			} else {
				fmt.Printf("    %-10s 本地: %8.4f vs 云端: %8.4f  \033[31m[MISMATCH]\033[0m\n", p.Symbol, p.LocalSize, p.RemoteSize)
			}
		}
	}

	// 6. 影子状态参数对比 (若 verbose 或有差异)
	hasKeyMismatch := false
	for _, k := range report.KeyDiffs {
		if !k.Match {
			hasKeyMismatch = true
			break
		}
	}
	if hasKeyMismatch || verbose {
		fmt.Println("----------------------------------------------------------------------")
		fmt.Println("  [影子状态关键参数对比 (shadow_state)]")
		for _, k := range report.KeyDiffs {
			if k.Match {
				if verbose {
					fmt.Printf("    %-20s = %s  \033[32m[MATCH]\033[0m\n", k.Key, k.LocalValue)
				}
			} else {
				fmt.Printf("    %-20s 本地: %q vs 云端: %q  \033[33m[DIFF]\033[0m\n", k.Key, k.LocalValue, k.RemoteValue)
			}
		}
	}
	fmt.Println("======================================================================")
	fmt.Println()
}
