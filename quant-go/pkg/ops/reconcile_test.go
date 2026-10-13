package ops

import (
	"bytes"
	"context"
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
