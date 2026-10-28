package main

import (
	"bytes"
	"context"
	"database/sql"
	"encoding/json"
	"math"
	"os"
	"path/filepath"
	"strings"
	"testing"

	_ "modernc.org/sqlite"
	"xnlh/ops/pkg/hyperliquid"
	"xnlh/ops/pkg/ops"
)

type cliMockReader struct {
	summary *hyperliquid.AccountSummary
	err     error
}

func (m cliMockReader) FetchAccountSummary(ctx context.Context, addr string) (*hyperliquid.AccountSummary, error) {
	return m.summary, m.err
}

func setupTestDB(t *testing.T, dbPath string) {
	t.Helper()
	d, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("连接 db 失败: %v", err)
	}
	defer d.Close()

	sqlStmt := `
		CREATE TABLE equity (ts TEXT, equity REAL, capital REAL, positions INTEGER);
		CREATE TABLE position_snapshots (symbol TEXT, size REAL, entry_price REAL, mark_price REAL, ts TEXT);
		CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);
		INSERT INTO equity VALUES ('2026-09-24T17:00:00Z', 789.64, 789.64, 1);
		INSERT INTO position_snapshots VALUES ('NBIS', 1.27, 247.70, 248.00, '2026-09-24T17:00:00Z');
		INSERT INTO shadow_state VALUES ('sl_cloid_NBIS', '0xabc123');
		INSERT INTO shadow_state VALUES ('sl_px_NBIS', '240.0000');
	`
	if _, err := d.Exec(sqlStmt); err != nil {
		t.Fatalf("初始化测试 db 失败: %v", err)
	}
}

func TestRunApp_NoArgs(t *testing.T) {
	var stdout, stderr bytes.Buffer
	code := runApp([]string{}, &stdout, &stderr)
	if code != 1 {
		t.Errorf("runApp 无参数期望返回 1, 得到 %d", code)
	}
	if !strings.Contains(stdout.String(), "XNLH 统一外测与极速运维控制台") {
		t.Errorf("stdout 未输出帮助信息: %s", stdout.String())
	}
}

func TestRunApp_Help(t *testing.T) {
	subcmds := []string{"help", "-h", "--help"}
	for _, cmd := range subcmds {
		var stdout, stderr bytes.Buffer
		code := runApp([]string{cmd}, &stdout, &stderr)
		if code != 0 {
			t.Errorf("runApp %s 期望返回 0, 得到 %d", cmd, code)
		}
		if !strings.Contains(stdout.String(), "使用方式:") {
			t.Errorf("runApp %s 未输出帮助用法", cmd)
		}
		if !strings.Contains(stdout.String(), "diff") {
			t.Errorf("runApp %s 帮助信息中未包含 diff 子命令", cmd)
		}
		if !strings.Contains(stdout.String(), "breadth") {
			t.Errorf("runApp %s 帮助信息中未包含 breadth 子命令", cmd)
		}
		if !strings.Contains(stdout.String(), "doctor") {
			t.Errorf("runApp %s 帮助信息中未包含 doctor 子命令", cmd)
		}
		if !strings.Contains(stdout.String(), "reconcile") {
			t.Errorf("runApp %s 帮助信息中未包含 reconcile 子命令", cmd)
		}
		if !strings.Contains(stdout.String(), "config") {
			t.Errorf("runApp %s 帮助信息中未包含 config 子命令", cmd)
		}
		if !strings.Contains(stdout.String(), "serve") {
			t.Errorf("runApp %s 帮助信息中未包含 serve 子命令", cmd)
		}
	}
}

func TestRunApp_Version(t *testing.T) {
	subcmds := []string{"version", "-v", "--version"}
	for _, cmd := range subcmds {
		var stdout, stderr bytes.Buffer
		code := runApp([]string{cmd}, &stdout, &stderr)
		if code != 0 {
			t.Errorf("runApp %s 期望返回 0, 得到 %d", cmd, code)
		}
		if !strings.Contains(stdout.String(), Version) {
			t.Errorf("runApp %s 未包含版本号 %s, 得到: %s", cmd, Version, stdout.String())
		}
	}
}

func TestRunApp_UnknownCommand(t *testing.T) {
	var stdout, stderr bytes.Buffer
	code := runApp([]string{"nonexistent-cmd"}, &stdout, &stderr)
	if code != 2 {
		t.Errorf("未知命令期望返回 2, 得到 %d", code)
	}
	if !strings.Contains(stderr.String(), "未知子命令: nonexistent-cmd") {
		t.Errorf("stderr 未包含未知命令提示: %s", stderr.String())
	}
}

func TestRunApp_ProbeMissingSymbol(t *testing.T) {
	var stdout, stderr bytes.Buffer
	code := runApp([]string{"probe"}, &stdout, &stderr)
	if code != 2 {
		t.Errorf("probe 缺失参数期望返回 2, 得到 %d", code)
	}
	if !strings.Contains(stderr.String(), "必须指定 --symbol") {
		t.Errorf("stderr 未提示必须指定 --symbol: %s", stderr.String())
	}
}

func TestRunApp_InvalidFlag(t *testing.T) {
	var stdout, stderr bytes.Buffer
	code := runApp([]string{"check", "--unknown-flag"}, &stdout, &stderr)
	if code != 2 {
		t.Errorf("非法 flag 期望返回 2, 得到 %d", code)
	}
}

func TestRunApp_ControlConfirmationGuard(t *testing.T) {
	cases := [][]string{
		{"halt"},
		{"trip"},
		{"untrip"},
	}
	for _, c := range cases {
		var stdout, stderr bytes.Buffer
		code := runApp(c, &stdout, &stderr)
		if code != 1 {
			t.Errorf("runApp %v 缺失 confirm 期望被护栏拦截返回 1, 得到 %d", c, code)
		}
	}
}

func TestRunApp_ConfigShowAndCheck(t *testing.T) {
	var stdout, stderr bytes.Buffer
	// 1. config show
	code := runApp([]string{"config", "show"}, &stdout, &stderr)
	if code != 0 {
		t.Fatalf("config show 失败: %d, err: %s", code, stderr.String())
	}
	if !strings.Contains(stdout.String(), "XNLH 当前运行配置") {
		t.Errorf("config show 未包含标题: %s", stdout.String())
	}

	// 2. config show --json
	stdout.Reset()
	code = runApp([]string{"config", "show", "--json"}, &stdout, &stderr)
	if code != 0 {
		t.Fatalf("config show --json 失败: %d", code)
	}
	if !strings.Contains(stdout.String(), `"cloud_host":`) {
		t.Errorf("config show --json 未输出 JSON 格式: %s", stdout.String())
	}

	// 3. config check
	stdout.Reset()
	code = runApp([]string{"config", "check"}, &stdout, &stderr)
	if code != 0 && code != 1 {
		t.Errorf("config check 期望返回 0 或 1, 得到 %d", code)
	}
	if !strings.Contains(stdout.String(), "配置环境诊断") {
		t.Errorf("config check 未包含诊断标题: %s", stdout.String())
	}
}

func TestRunApp_ReconcileCLI_MissingProtection_Exit1(t *testing.T) {
	tmpDir := t.TempDir()
	dbDir := filepath.Join(tmpDir, "data")
	_ = os.MkdirAll(dbDir, 0755)
	dbPath := filepath.Join(dbDir, "trading_log.db")
	setupTestDB(t, dbPath)

	origRoot := os.Getenv("XNLH_PROJECT_ROOT")
	origData := os.Getenv("XNLH_DATA_DIR")
	origAddr := os.Getenv("HL_MASTER_ADDRESS")
	defer func() {
		os.Setenv("XNLH_PROJECT_ROOT", origRoot)
		os.Setenv("XNLH_DATA_DIR", origData)
		os.Setenv("HL_MASTER_ADDRESS", origAddr)
		reconcileReader = nil
	}()

	os.Setenv("XNLH_PROJECT_ROOT", tmpDir)
	os.Setenv("XNLH_DATA_DIR", dbDir)
	os.Setenv("HL_MASTER_ADDRESS", "0x48DD016824F6977211e894ca89AAbFfEB529dD46")

	// 注入无保护单的链上事实
	reconcileReader = cliMockReader{
		summary: &hyperliquid.AccountSummary{
			AccountValue: 789.64,
			Positions: []hyperliquid.OnchainPosition{
				{Symbol: "NBIS", DEX: "xyz", Size: 1.27, EntryPx: 247.70},
			},
			OpenOrders: []hyperliquid.TriggerOrder{}, // 缺止损挂单
		},
	}

	var stdout, stderr bytes.Buffer
	code := runApp([]string{"reconcile", "--json"}, &stdout, &stderr)
	if code != 1 {
		t.Fatalf("缺止损保护时 CLI 期望退出码 1，实际得到 %d, stderr: %s", code, stderr.String())
	}

	var rep ops.ReconcileReport
	if err := json.Unmarshal(stdout.Bytes(), &rep); err != nil {
		t.Fatalf("stdout 必须输出合法 JSON: %v, raw: %s", err, stdout.String())
	}
	if rep.IsMatched {
		t.Errorf("期望 IsMatched=false")
	}
	if !rep.HasMissingProtection() {
		t.Errorf("期望 HasMissingProtection=true")
	}
}

func TestRunApp_ReconcileCLI_Matched_Exit0(t *testing.T) {
	tmpDir := t.TempDir()
	dbDir := filepath.Join(tmpDir, "data")
	_ = os.MkdirAll(dbDir, 0755)
	dbPath := filepath.Join(dbDir, "trading_log.db")
	setupTestDB(t, dbPath)

	origRoot := os.Getenv("XNLH_PROJECT_ROOT")
	origData := os.Getenv("XNLH_DATA_DIR")
	origAddr := os.Getenv("HL_MASTER_ADDRESS")
	defer func() {
		os.Setenv("XNLH_PROJECT_ROOT", origRoot)
		os.Setenv("XNLH_DATA_DIR", origData)
		os.Setenv("HL_MASTER_ADDRESS", origAddr)
		reconcileReader = nil
	}()

	os.Setenv("XNLH_PROJECT_ROOT", tmpDir)
	os.Setenv("XNLH_DATA_DIR", dbDir)
	os.Setenv("HL_MASTER_ADDRESS", "0x48DD016824F6977211e894ca89AAbFfEB529dD46")

	// 注入匹配的挂单
	reconcileReader = cliMockReader{
		summary: &hyperliquid.AccountSummary{
			AccountValue: 789.64,
			Positions: []hyperliquid.OnchainPosition{
				{Symbol: "NBIS", DEX: "xyz", Size: 1.27, EntryPx: 247.70},
			},
			OpenOrders: []hyperliquid.TriggerOrder{
				{
					Symbol:           "NBIS",
					DEX:              "xyz",
					Side:             "SELL",
					Size:             1.27,
					OID:              999,
					Cloid:            "0xabc123",
					TriggerCondition: "<= 240.0",
					TriggerPx:        240.0,
					IsReduceOnly:     true,
				},
			},
		},
	}

	var stdout, stderr bytes.Buffer
	code := runApp([]string{"reconcile", "--json"}, &stdout, &stderr)
	if code != 0 {
		t.Fatalf("全部匹配时 CLI 期望退出码 0，实际得到 %d, stderr: %s", code, stderr.String())
	}

	var rep ops.ReconcileReport
	if err := json.Unmarshal(stdout.Bytes(), &rep); err != nil {
		t.Fatalf("stdout 必须输出合法 JSON: %v, raw: %s", err, stdout.String())
	}
	if !rep.IsMatched {
		t.Errorf("期望 IsMatched=true")
	}
}

func TestRunApp_ReconcileCLI_IncompleteDEX_Exit2(t *testing.T) {
	tmpDir := t.TempDir()
	dbDir := filepath.Join(tmpDir, "data")
	_ = os.MkdirAll(dbDir, 0755)
	dbPath := filepath.Join(dbDir, "trading_log.db")
	setupTestDB(t, dbPath)

	origRoot := os.Getenv("XNLH_PROJECT_ROOT")
	origData := os.Getenv("XNLH_DATA_DIR")
	origAddr := os.Getenv("HL_MASTER_ADDRESS")
	defer func() {
		os.Setenv("XNLH_PROJECT_ROOT", origRoot)
		os.Setenv("XNLH_DATA_DIR", origData)
		os.Setenv("HL_MASTER_ADDRESS", origAddr)
		reconcileReader = nil
	}()

	os.Setenv("XNLH_PROJECT_ROOT", tmpDir)
	os.Setenv("XNLH_DATA_DIR", dbDir)
	os.Setenv("HL_MASTER_ADDRESS", "0x48DD016824F6977211e894ca89AAbFfEB529dD46")

	// 注入部分 DEX 查询失败
	reconcileReader = cliMockReader{
		summary: &hyperliquid.AccountSummary{
			AccountValue:       789.64,
			FailedPositionDEXs: []string{"flx"},
		},
	}

	var stdout, stderr bytes.Buffer
	code := runApp([]string{"reconcile", "--json"}, &stdout, &stderr)
	if code != 2 {
		t.Fatalf("查询不完整时 CLI 期望退出码 2，实际得到 %d", code)
	}
	if !strings.Contains(stderr.String(), "对账异常") || !strings.Contains(stderr.String(), "拉取链上账户事实不完整") {
		t.Errorf("stderr 期望包含不完整提示，得到: %s", stderr.String())
	}
}

func TestRunApp_ReconcileCLI_BadPositionSize_Exit2(t *testing.T) {
	tmpDir := t.TempDir()
	dbDir := filepath.Join(tmpDir, "data")
	_ = os.MkdirAll(dbDir, 0755)
	dbPath := filepath.Join(dbDir, "trading_log.db")
	setupTestDB(t, dbPath)

	origRoot := os.Getenv("XNLH_PROJECT_ROOT")
	origData := os.Getenv("XNLH_DATA_DIR")
	origAddr := os.Getenv("HL_MASTER_ADDRESS")
	defer func() {
		os.Setenv("XNLH_PROJECT_ROOT", origRoot)
		os.Setenv("XNLH_DATA_DIR", origData)
		os.Setenv("HL_MASTER_ADDRESS", origAddr)
		reconcileReader = nil
	}()

	os.Setenv("XNLH_PROJECT_ROOT", tmpDir)
	os.Setenv("XNLH_DATA_DIR", dbDir)
	os.Setenv("HL_MASTER_ADDRESS", "0x48DD016824F6977211e894ca89AAbFfEB529dD46")

	// 注入持仓数量非法 (NaN) 的链上事实
	reconcileReader = cliMockReader{
		summary: &hyperliquid.AccountSummary{
			AccountValue: 789.64,
			Positions: []hyperliquid.OnchainPosition{
				{Symbol: "NBIS", DEX: "xyz", Size: math.NaN(), EntryPx: 247.70},
			},
		},
	}

	var stdout, stderr bytes.Buffer
	code := runApp([]string{"reconcile", "--json"}, &stdout, &stderr)
	if code != 2 {
		t.Fatalf("持仓数量非法时 CLI 期望退出码 2，实际得到 %d, stdout: %s", code, stdout.String())
	}
	if stdout.Len() != 0 {
		t.Errorf("持仓数量非法时 stdout 严禁输出对账成功报告: %s", stdout.String())
	}
	if !strings.Contains(stderr.String(), "链上持仓数量非法") {
		t.Errorf("stderr 期望包含数量非法提示，得到: %s", stderr.String())
	}
}
