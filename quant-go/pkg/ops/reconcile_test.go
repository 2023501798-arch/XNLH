package ops

import (
	"bytes"
	"context"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/output"
)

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

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	// 真实连通链上与本地对比
	err := RunReconcile(ctx, cfg, p)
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
}
