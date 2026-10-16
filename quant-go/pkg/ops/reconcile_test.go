package ops

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"path/filepath"
	"strings"
	"testing"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/hyperliquid"
	"xnlh/ops/pkg/output"
)

type fixedAccountSummary struct {
	value *hyperliquid.AccountSummary
	err   error
}

func (source fixedAccountSummary) FetchAccountSummary(context.Context, string) (*hyperliquid.AccountSummary, error) {
	return source.value, source.err
}

func TestRunReconcile_EmptyAddress(t *testing.T) {
	cfg := &config.Config{
		AccountAddress: "",
	}
	var stdout, stderr bytes.Buffer
	p := output.NewPrinter(&stdout, &stderr, output.FormatTable, true, false, false)

	err := RunReconcile(context.Background(), cfg, p)
	if err == nil || !strings.Contains(err.Error(), "未配置账户地址") {
		t.Errorf("期望未配置地址报错，得到: %v", err)
	}
}

func TestRunReconcile_StructureValidation(t *testing.T) {
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")
	createMockTradingDB(t, dbPath)

	cfg := &config.Config{
		ProjectRoot:    tmpDir,
		DataDir:        tmpDir,
		TradingDBPath:  dbPath,
		AccountAddress: "0x48DD016824F6977211e894ca89AAbFfEB529dD46",
	}

	var stdout, stderr bytes.Buffer
	p := output.NewPrinter(&stdout, &stderr, output.FormatTable, true, false, false)

	// Gate tests exercise reconciliation against fixed facts without live network access.
	source := fixedAccountSummary{value: &hyperliquid.AccountSummary{AccountValue: 1100}}
	err := runReconcile(context.Background(), cfg, p, source)
	if err != nil {
		t.Fatalf("RunReconcile 失败: %v", err)
	}

	outStr := stdout.String()
	if !strings.Contains(outStr, "XNLH 链上事实 vs 本地记录 纯只读对账单") {
		t.Errorf("未包含对账单标题: %s", outStr)
	}
	if !strings.Contains(outStr, "EQUITY") {
		t.Errorf("未包含 EQUITY 对账项: %s", outStr)
	}
	if !strings.Contains(outStr, "$1100.00") {
		t.Errorf("未使用注入的链上权益事实: %s", outStr)
	}
}

func TestRunReconcile_AccountFailurePropagates(t *testing.T) {
	errAccount := errors.New("offline account source failed")
	var stdout, stderr bytes.Buffer
	p := output.NewPrinter(&stdout, &stderr, output.FormatTable, true, false, false)
	cfg := &config.Config{AccountAddress: "0xABC"}
	err := runReconcile(context.Background(), cfg, p, fixedAccountSummary{err: errAccount})
	if !errors.Is(err, errAccount) || !strings.Contains(err.Error(), "拉取链上账户事实失败") {
		t.Fatalf("account failure must preserve its cause and context: %v", err)
	}
	if stdout.Len() != 0 {
		t.Fatalf("failed account lookup must not print a success report: %s", stdout.String())
	}
}

func TestRunReconcile_STOP02_MissingProtectionWhenHoldingPosition(t *testing.T) {
	// STOP-02 反例复现:
	// 场景: 本地与链上权益匹配 ($789.64)，且持有完全匹配的 NBIS 仓位 (size=1.27, entry=247.70)。
	// 但链上 OpenOrders 为空 (无任何止损单保护)。
	// 断言当前实现事实:
	// 1. reconcile 仅以 OpenOrders 为主体循环，导致在缺单时根本不生成 ORDER category 的对账条目。
	// 2. is_matched 最终被错误判定为 true (通过)，完全遗漏了“有仓无止损保护”的严重风险。
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")
	createMockTradingDB(t, dbPath)

	cfg := &config.Config{
		ProjectRoot:    tmpDir,
		DataDir:        tmpDir,
		TradingDBPath:  dbPath,
		AccountAddress: "0x48DD016824F6977211e894ca89AAbFfEB529dD46",
	}

	var stdout, stderr bytes.Buffer
	p := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)

	// 链上事实: 权益 789.64 (与 localEq 匹配), 持仓 NBIS 1.27 (与 localPositions 匹配), 但挂单为空!
	source := fixedAccountSummary{
		value: &hyperliquid.AccountSummary{
			AccountValue: 789.64,
			Positions: []hyperliquid.OnchainPosition{
				{Symbol: "NBIS", Size: 1.27, EntryPx: 247.70},
			},
			OpenOrders: []hyperliquid.TriggerOrder{}, // 链上无保护单!
		},
	}

	err := runReconcile(context.Background(), cfg, p, source)
	if err != nil {
		t.Fatalf("runReconcile 失败: %v", err)
	}

	var report ReconcileReport
	if err := json.Unmarshal(stdout.Bytes(), &report); err != nil {
		t.Fatalf("解析 JSON 对账报告失败: %v, raw output: %s", err, stdout.String())
	}

	// 事实记录 1: 有仓位且无挂单时，由于缺少反向检查，is_matched 竟被算为 true!
	if !report.IsMatched {
		t.Errorf("预期当前缺陷实现输出 IsMatched=true，实际得到 false")
	}

	// 事实记录 2: 遍历条目，确认完全缺失 ORDER category 的对账条目
	hasOrderCategory := false
	for _, it := range report.Items {
		if it.Category == "ORDER" {
			hasOrderCategory = true
		}
	}
	if hasOrderCategory {
		t.Errorf("反例证实: 当前实现未对空挂单进行持仓反向断言，本不应包含 ORDER 条目")
	}

	// 打印实测 JSON 报告留底
	t.Logf("[STOP-02 实测记录] 有仓缺止损但 IsMatched=%v, Items 总数=%d, JSON 报告:\n%s",
		report.IsMatched, len(report.Items), stdout.String())
}

