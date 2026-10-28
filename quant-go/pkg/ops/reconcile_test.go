package ops

import (
	"bytes"
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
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

	_, err := RunReconcile(context.Background(), cfg, p)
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
	_, err := runReconcile(context.Background(), cfg, p, source)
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
	_, err := runReconcile(context.Background(), cfg, p, fixedAccountSummary{err: errAccount})
	if !errors.Is(err, errAccount) || !strings.Contains(err.Error(), "拉取链上账户事实失败") {
		t.Fatalf("account failure must preserve its cause and context: %v", err)
	}
	if stdout.Len() != 0 {
		t.Fatalf("failed account lookup must not print a success report: %s", stdout.String())
	}
}

func TestRunReconcile_STOP02_Fixed_MissingProtectionWhenHoldingPosition(t *testing.T) {
	// STOP-02 修复后验证:
	// 场景: 本地与链上权益匹配 ($789.64)，且持有完全匹配的 NBIS 多头仓位 (size=1.27, entry=247.70)。
	// 但链上 OpenOrders 为空 (无任何止损单保护)。
	// 断言:
	// 1. 检出 ORDER 类别缺失项，Status 为 MISSING_REMOTE。
	// 2. is_matched 判定为 false，HasMissingProtection 为 true。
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

	source := fixedAccountSummary{
		value: &hyperliquid.AccountSummary{
			AccountValue: 789.64,
			Positions: []hyperliquid.OnchainPosition{
				{Symbol: "NBIS", DEX: "xyz", Size: 1.27, EntryPx: 247.70},
			},
			OpenOrders: []hyperliquid.TriggerOrder{}, // 链上无保护单
		},
	}

	report, err := runReconcile(context.Background(), cfg, p, source)
	if err != nil {
		t.Fatalf("runReconcile 失败: %v", err)
	}

	if report.IsMatched {
		t.Errorf("持有持仓且无保护单时 IsMatched 应为 false")
	}
	if !report.HasMissingProtection() {
		t.Errorf("期望 HasMissingProtection 为 true")
	}

	var foundOrder *ReconcileItem
	for idx := range report.Items {
		it := &report.Items[idx]
		if it.Category == "ORDER" && it.Symbol == "NBIS" {
			foundOrder = it
			break
		}
	}
	if foundOrder == nil {
		t.Fatalf("未生成 NBIS 的 ORDER 对账项")
	}
	if foundOrder.Status != StatusMissingRemote {
		t.Errorf("期望状态 MISSING_REMOTE，得到: %s", foundOrder.Status)
	}
	if !strings.Contains(foundOrder.LikelyCause, "未检出有效止损单保护") {
		t.Errorf("原因说明不符合预期: %s", foundOrder.LikelyCause)
	}
}

func TestRunReconcile_ShortPosition_MissingProtection(t *testing.T) {
	// 空头持仓无保护单验证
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

	source := fixedAccountSummary{
		value: &hyperliquid.AccountSummary{
			AccountValue: 789.64,
			Positions: []hyperliquid.OnchainPosition{
				{Symbol: "BTC", Size: -0.5, EntryPx: 60000.0},
			},
			OpenOrders: []hyperliquid.TriggerOrder{},
		},
	}

	report, err := runReconcile(context.Background(), cfg, p, source)
	if err != nil {
		t.Fatalf("runReconcile 失败: %v", err)
	}
	if report.IsMatched {
		t.Errorf("空头持仓无止损单期望 IsMatched=false")
	}
	if !report.HasMissingProtection() {
		t.Errorf("期望 HasMissingProtection=true")
	}
}

func TestRunReconcile_RemotePositionWithoutLocal(t *testing.T) {
	// 链上有持仓而本地无持仓时，同样必须从链上持仓反向核查保护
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

	// 本地 mock DB 只有 NBIS，链上额外有 ETH 持仓且无挂单
	source := fixedAccountSummary{
		value: &hyperliquid.AccountSummary{
			AccountValue: 789.64,
			Positions: []hyperliquid.OnchainPosition{
				{Symbol: "ETH", Size: 2.0, EntryPx: 3000.0},
			},
			OpenOrders: []hyperliquid.TriggerOrder{},
		},
	}

	report, err := runReconcile(context.Background(), cfg, p, source)
	if err != nil {
		t.Fatalf("runReconcile 失败: %v", err)
	}

	foundETHOrder := false
	for _, it := range report.Items {
		if it.Category == "ORDER" && it.Symbol == "ETH" && it.Status == StatusMissingRemote {
			foundETHOrder = true
		}
	}
	if !foundETHOrder {
		t.Errorf("链上有仓本地无仓时，未反向检出 ETH 止损缺失")
	}
}

func TestRunReconcile_QualifyingSL_ExactAndExcessSize(t *testing.T) {
	// 匹配有效 SL: 数量恰好覆盖与偏大均有效；数量不足判缺陷
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")
	createMockTradingDB(t, dbPath)

	// 向 mock DB 写入 shadow_state 跟踪信息
	d, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("打开 db 失败: %v", err)
	}
	_, _ = d.Exec(`
		INSERT INTO shadow_state VALUES ('sl_cloid_NBIS', '0xabc123');
		INSERT INTO shadow_state VALUES ('sl_px_NBIS', '240.0000');
	`)
	d.Close()

	cfg := &config.Config{
		ProjectRoot:    tmpDir,
		DataDir:        tmpDir,
		TradingDBPath:  dbPath,
		AccountAddress: "0x48DD016824F6977211e894ca89AAbFfEB529dD46",
	}

	// 1. 数量恰好覆盖 (1.27) -> MATCH
	{
		var stdout, stderr bytes.Buffer
		p := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)
		source := fixedAccountSummary{
			value: &hyperliquid.AccountSummary{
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
						OID:              1001,
						Cloid:            "0xabc123",
						TriggerCondition: "Trigger: <= 240.0",
						TriggerPx:        240.0,
						IsReduceOnly:     true,
					},
				},
			},
		}

		report, err := runReconcile(context.Background(), cfg, p, source)
		if err != nil {
			t.Fatalf("runReconcile 失败: %v", err)
		}
		if !report.IsMatched {
			t.Errorf("有效止损单恰好覆盖时期望 IsMatched=true")
		}
	}

	// 2. 数量偏大覆盖 (减仓后旧 SL 为 1.50) -> MATCH (允许偏大覆盖)
	{
		var stdout, stderr bytes.Buffer
		p := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)
		source := fixedAccountSummary{
			value: &hyperliquid.AccountSummary{
				AccountValue: 789.64,
				Positions: []hyperliquid.OnchainPosition{
					{Symbol: "NBIS", DEX: "xyz", Size: 1.27, EntryPx: 247.70},
				},
				OpenOrders: []hyperliquid.TriggerOrder{
					{
						Symbol:           "NBIS",
						DEX:              "xyz",
						Side:             "SELL",
						Size:             1.50, // 偏大覆盖
						OID:              1002,
						Cloid:            "0xabc123",
						TriggerCondition: "Trigger: <= 240.0",
						TriggerPx:        240.0,
						IsReduceOnly:     true,
					},
				},
			},
		}

		report, err := runReconcile(context.Background(), cfg, p, source)
		if err != nil {
			t.Fatalf("runReconcile 失败: %v", err)
		}
		if !report.IsMatched {
			t.Errorf("有效止损单超量覆盖时期望 IsMatched=true")
		}
	}

	// 3. 数量不足 (0.80 < 1.27) -> 判定保护不足 (MISSING_REMOTE)
	{
		var stdout, stderr bytes.Buffer
		p := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)
		source := fixedAccountSummary{
			value: &hyperliquid.AccountSummary{
				AccountValue: 789.64,
				Positions: []hyperliquid.OnchainPosition{
					{Symbol: "NBIS", DEX: "xyz", Size: 1.27, EntryPx: 247.70},
				},
				OpenOrders: []hyperliquid.TriggerOrder{
					{
						Symbol:           "NBIS",
						DEX:              "xyz",
						Side:             "SELL",
						Size:             0.80, // 不足
						OID:              1003,
						Cloid:            "0xabc123",
						TriggerCondition: "Trigger: <= 240.0",
						TriggerPx:        240.0,
						IsReduceOnly:     true,
					},
				},
			},
		}

		report, err := runReconcile(context.Background(), cfg, p, source)
		if err != nil {
			t.Fatalf("runReconcile 失败: %v", err)
		}
		if report.IsMatched {
			t.Errorf("止损单数量不足时期望 IsMatched=false")
		}
		if !report.HasMissingProtection() {
			t.Errorf("数量不足时期望 HasMissingProtection=true")
		}
	}
}

func TestRunReconcile_DisqualifiedOrders(t *testing.T) {
	// 验证各种不合格挂单不得冒领保护假绿:
	// 错 side、非 reduce-only、TP/错误触发方向、错 DEX、错 symbol、NaN/非正数值、匹配 cloid 但价格不符
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")
	createMockTradingDB(t, dbPath)

	d, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("打开 db 失败: %v", err)
	}
	_, _ = d.Exec(`
		INSERT INTO shadow_state VALUES ('sl_cloid_NBIS', '0xabc123');
		INSERT INTO shadow_state VALUES ('sl_px_NBIS', '240.0000');
	`)
	d.Close()

	cfg := &config.Config{
		ProjectRoot:    tmpDir,
		DataDir:        tmpDir,
		TradingDBPath:  dbPath,
		AccountAddress: "0x48DD016824F6977211e894ca89AAbFfEB529dD46",
	}

	testCases := []struct {
		name     string
		order    hyperliquid.TriggerOrder
		expected string // 期望原因关键字
	}{
		{
			name: "多头持仓但挂买单 (错 side)",
			order: hyperliquid.TriggerOrder{
				Symbol: "NBIS", DEX: "xyz", Side: "BUY", Size: 1.27, OID: 2001,
				TriggerCondition: "<= 240.0", TriggerPx: 240.0, IsReduceOnly: true,
			},
		},
		{
			name: "非 Reduce-Only 挂单",
			order: hyperliquid.TriggerOrder{
				Symbol: "NBIS", DEX: "xyz", Side: "SELL", Size: 1.27, OID: 2002,
				TriggerCondition: "<= 240.0", TriggerPx: 240.0, IsReduceOnly: false,
			},
		},
		{
			name: "止盈单充当止损 (向上触发 >=)",
			order: hyperliquid.TriggerOrder{
				Symbol: "NBIS", DEX: "xyz", Side: "SELL", Size: 1.27, OID: 2003,
				TriggerCondition: "Trigger: >= 260.0", TriggerPx: 260.0, IsReduceOnly: true,
			},
		},
		{
			name: "止盈单充当止损 (带 take profit 关键词)",
			order: hyperliquid.TriggerOrder{
				Symbol: "NBIS", DEX: "xyz", Side: "SELL", Size: 1.27, OID: 2004,
				TriggerCondition: "Take Profit Market", TriggerPx: 260.0, IsReduceOnly: true,
			},
		},
		{
			name: "DEX 隔离: 跨 DEX 冒领 (持仓在主 DEX，挂单在 flx)",
			order: hyperliquid.TriggerOrder{
				Symbol: "NBIS", DEX: "flx", Side: "SELL", Size: 1.27, OID: 2005,
				TriggerCondition: "<= 240.0", TriggerPx: 240.0, IsReduceOnly: true,
			},
		},
		{
			name: "错误标的",
			order: hyperliquid.TriggerOrder{
				Symbol: "ETH", DEX: "", Side: "SELL", Size: 1.27, OID: 2006,
				TriggerCondition: "<= 240.0", TriggerPx: 240.0, IsReduceOnly: true,
			},
		},
		{
			name: "无效价格 (NaN 或 <= 0)",
			order: hyperliquid.TriggerOrder{
				Symbol: "NBIS", DEX: "xyz", Side: "SELL", Size: 1.27, OID: 2007,
				TriggerCondition: "<= 0.0", TriggerPx: 0.0, IsReduceOnly: true,
			},
		},
	}

	for _, tc := range testCases {
		t.Run(tc.name, func(t *testing.T) {
			var stdout, stderr bytes.Buffer
			p := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)
			source := fixedAccountSummary{
				value: &hyperliquid.AccountSummary{
					AccountValue: 789.64,
					Positions: []hyperliquid.OnchainPosition{
						{Symbol: "NBIS", DEX: "xyz", Size: 1.27, EntryPx: 247.70},
					},
					OpenOrders: []hyperliquid.TriggerOrder{tc.order},
				},
			}

			report, err := runReconcile(context.Background(), cfg, p, source)
			if err != nil {
				t.Fatalf("runReconcile 失败: %v", err)
			}
			if report.IsMatched {
				t.Errorf("%s 期望 IsMatched=false，实际为 true (假绿)", tc.name)
			}
			if !report.HasMissingProtection() {
				t.Errorf("%s 期望 HasMissingProtection=true", tc.name)
			}
		})
	}

	// 匹配 CLOID 但触发价与本地记录严重偏离 (200 vs 240)
	t.Run("匹配CLOID但触发价不一致", func(t *testing.T) {
		var stdout, stderr bytes.Buffer
		p := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)
		source := fixedAccountSummary{
			value: &hyperliquid.AccountSummary{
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
						OID:              2008,
						Cloid:            "0xabc123",
						TriggerCondition: "<= 200.0",
						TriggerPx:        200.0, // 本地为 240.0
						IsReduceOnly:     true,
					},
				},
			},
		}

		report, err := runReconcile(context.Background(), cfg, p, source)
		if err != nil {
			t.Fatalf("runReconcile 失败: %v", err)
		}
		if report.IsMatched {
			t.Errorf("触发价与本地严重不一致时期望 IsMatched=false")
		}
		foundDiff := false
		for _, it := range report.Items {
			if it.Category == "ORDER" && it.Status == StatusDiff && strings.Contains(it.LikelyCause, "止损触发价与本地记录不一致") {
				foundDiff = true
			}
		}
		if !foundDiff {
			t.Errorf("未检出止损触发价不一致的 DIFF 项")
		}
	})
}

func TestRunReconcile_UnattributedOrder(t *testing.T) {
	// 链上存在合格有效止损单，但本地 shadow_state 完全未跟踪该挂单
	// 期望: 判定为 MISSING_LOCAL ("存在保护证据但归属未核实")，且不得写成引擎已跟踪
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

	source := fixedAccountSummary{
		value: &hyperliquid.AccountSummary{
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
					OID:              3001,
					Cloid:            "0xdeadbeef", // 本地无此 CLOID 记录
					TriggerCondition: "<= 240.0",
					TriggerPx:        240.0,
					IsReduceOnly:     true,
				},
			},
		},
	}

	report, err := runReconcile(context.Background(), cfg, p, source)
	if err != nil {
		t.Fatalf("runReconcile 失败: %v", err)
	}
	if report.IsMatched {
		t.Errorf("未归因挂单期望 IsMatched=false")
	}

	var foundOrder *ReconcileItem
	for idx := range report.Items {
		it := &report.Items[idx]
		if it.Category == "ORDER" && it.Symbol == "NBIS" {
			foundOrder = it
			break
		}
	}
	if foundOrder == nil {
		t.Fatalf("未生成 NBIS ORDER 项")
	}
	if foundOrder.Status != StatusMissingLocal {
		t.Errorf("期望状态 MISSING_LOCAL，得到: %s", foundOrder.Status)
	}
	if !strings.Contains(foundOrder.LikelyCause, "存在保护证据但归属未核实") {
		t.Errorf("未包含未核实归属说明: %s", foundOrder.LikelyCause)
	}
	if strings.Contains(foundOrder.LikelyCause, "受本地跟踪") {
		t.Errorf("未核实订单严禁断言为受本地跟踪")
	}
}

func TestRunReconcile_FlatAccountNoFalseAlarm(t *testing.T) {
	// 完整空仓无单: 绝不误报缺单，IsMatched=true
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")

	f, _ := os.Create(dbPath)
	_ = f.Close()
	d, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("打开 db 失败: %v", err)
	}
	_, _ = d.Exec(`
		CREATE TABLE equity (ts TEXT, equity REAL, capital REAL, positions INTEGER);
		CREATE TABLE position_snapshots (symbol TEXT, size REAL, entry_price REAL, mark_price REAL, ts TEXT);
		CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);
		INSERT INTO equity VALUES ('2026-09-24T17:00:00Z', 1000.0, 1000.0, 0);
	`)
	d.Close()

	cfg := &config.Config{
		ProjectRoot:    tmpDir,
		DataDir:        tmpDir,
		TradingDBPath:  dbPath,
		AccountAddress: "0x48DD016824F6977211e894ca89AAbFfEB529dD46",
	}

	var stdout, stderr bytes.Buffer
	p := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)

	source := fixedAccountSummary{
		value: &hyperliquid.AccountSummary{
			AccountValue: 1000.0,
			Positions:    []hyperliquid.OnchainPosition{},
			OpenOrders:   []hyperliquid.TriggerOrder{},
		},
	}

	report, err := runReconcile(context.Background(), cfg, p, source)
	if err != nil {
		t.Fatalf("runReconcile 失败: %v", err)
	}
	if !report.IsMatched {
		t.Errorf("完整空仓无单期望 IsMatched=true")
	}
	for _, it := range report.Items {
		if it.Category == "ORDER" {
			t.Errorf("空仓无单不应生成 ORDER 缺单告警: %+v", it)
		}
	}
}

func TestRunReconcile_OrphanOrder(t *testing.T) {
	// 无仓有孤儿/未归因单: 保留原告警，不自动撤单，IsMatched=false
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")

	f, _ := os.Create(dbPath)
	_ = f.Close()
	d, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("打开 db 失败: %v", err)
	}
	_, _ = d.Exec(`
		CREATE TABLE equity (ts TEXT, equity REAL, capital REAL, positions INTEGER);
		CREATE TABLE position_snapshots (symbol TEXT, size REAL, entry_price REAL, mark_price REAL, ts TEXT);
		CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);
		INSERT INTO equity VALUES ('2026-09-24T17:00:00Z', 1000.0, 1000.0, 0);
	`)
	d.Close()

	cfg := &config.Config{
		ProjectRoot:    tmpDir,
		DataDir:        tmpDir,
		TradingDBPath:  dbPath,
		AccountAddress: "0x48DD016824F6977211e894ca89AAbFfEB529dD46",
	}

	var stdout, stderr bytes.Buffer
	p := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)

	source := fixedAccountSummary{
		value: &hyperliquid.AccountSummary{
			AccountValue: 1000.0,
			Positions:    []hyperliquid.OnchainPosition{},
			OpenOrders: []hyperliquid.TriggerOrder{
				{
					Symbol:           "BTC",
					DEX:              "",
					Side:             "SELL",
					Size:             0.5,
					OID:              4001,
					TriggerCondition: "<= 55000",
					TriggerPx:        55000,
					IsReduceOnly:     true,
				},
			},
		},
	}

	report, err := runReconcile(context.Background(), cfg, p, source)
	if err != nil {
		t.Fatalf("runReconcile 失败: %v", err)
	}
	if report.IsMatched {
		t.Errorf("无仓有孤儿单期望 IsMatched=false")
	}
	foundOrphan := false
	for _, it := range report.Items {
		if it.Category == "ORDER" && it.Symbol == "BTC" && it.Status == StatusMissingLocal {
			foundOrphan = true
		}
	}
	if !foundOrphan {
		t.Errorf("期望检出孤儿单 MISSING_LOCAL 项")
	}
}

func TestRunReconcile_PartialDEXFailure(t *testing.T) {
	// 部分 DEX 扫描失败: 必须返回明确错误，不可归零、不可假绿或在未知时断言缺单
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")
	createMockTradingDB(t, dbPath)

	cfg := &config.Config{
		ProjectRoot:    tmpDir,
		DataDir:        tmpDir,
		TradingDBPath:  dbPath,
		AccountAddress: "0x48DD016824F6977211e894ca89AAbFfEB529dD46",
	}

	// 1. 持仓查询部分 DEX 失败
	{
		var stdout, stderr bytes.Buffer
		p := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)
		source := fixedAccountSummary{
			value: &hyperliquid.AccountSummary{
				AccountValue:       789.64,
				FailedPositionDEXs: []string{"flx"},
			},
		}

		_, err := runReconcile(context.Background(), cfg, p, source)
		if err == nil || !strings.Contains(err.Error(), "拉取链上账户事实不完整") || !strings.Contains(err.Error(), "flx") {
			t.Fatalf("部分持仓 DEX 失败期望返回不完整错误，得到: %v", err)
		}
	}

	// 2. 订单查询部分 DEX 失败
	{
		var stdout, stderr bytes.Buffer
		p := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)
		source := fixedAccountSummary{
			value: &hyperliquid.AccountSummary{
				AccountValue:    789.64,
				FailedOrderDEXs: []string{"xyz"},
			},
		}

		_, err := runReconcile(context.Background(), cfg, p, source)
		if err == nil || !strings.Contains(err.Error(), "拉取链上账户事实不完整") || !strings.Contains(err.Error(), "xyz") {
			t.Fatalf("部分订单 DEX 失败期望返回不完整错误，得到: %v", err)
		}
	}
}

func TestRunReconcile_DBError(t *testing.T) {
	// 私有库损坏/缺关键表明确失败，不可吞错当空仓
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "corrupted.db")
	f, _ := os.Create(dbPath)
	_, _ = f.WriteString("corrupted-not-a-sqlite-file")
	_ = f.Close()

	cfg := &config.Config{
		ProjectRoot:    tmpDir,
		DataDir:        tmpDir,
		TradingDBPath:  dbPath,
		AccountAddress: "0x48DD016824F6977211e894ca89AAbFfEB529dD46",
	}

	var stdout, stderr bytes.Buffer
	p := output.NewPrinter(&stdout, &stderr, output.FormatTable, true, false, false)

	source := fixedAccountSummary{
		value: &hyperliquid.AccountSummary{AccountValue: 1000.0},
	}

	_, err := runReconcile(context.Background(), cfg, p, source)
	if err == nil {
		t.Fatalf("损坏数据库期望对账失败，但返回成功")
	}
}

func TestRunReconcile_HTTPTest_ClientToSummaryToReconcile(t *testing.T) {
	// 端到端 httptest: 模拟真实 Hyperliquid Info API 路由
	// 验证:
	// 1. 当部分 DEX (flx) 失败时，真实 HTTP 客户端能穿透透传失败 DEX 至 AccountSummary，且被 runReconcile 识别并报错 (不假绿)。
	// 2. 诊断日志输出到 stderr，stdout JSON 格式纯净、不混入 WARN 污染。
	// 3. 当全部 DEX 恢复成功时，正常判定 MATCH。
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")
	createMockTradingDB(t, dbPath)

	d, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("打开 db 失败: %v", err)
	}
	_, _ = d.Exec(`
		INSERT INTO shadow_state VALUES ('sl_cloid_NBIS', '0xabc123');
		INSERT INTO shadow_state VALUES ('sl_px_NBIS', '240.0000');
	`)
	d.Close()

	cfg := &config.Config{
		ProjectRoot:    tmpDir,
		DataDir:        tmpDir,
		TradingDBPath:  dbPath,
		AccountAddress: "0x48DD016824F6977211e894ca89AAbFfEB529dD46",
	}

	flxShouldFail := true

	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Type string `json:"type"`
			User string `json:"user"`
			DEX  string `json:"dex"`
		}
		_ = json.NewDecoder(r.Body).Decode(&req)

		if flxShouldFail && req.DEX == "flx" {
			http.Error(w, "flx dex simulated failure", http.StatusInternalServerError)
			return
		}

		w.Header().Set("Content-Type", "application/json")

		switch req.Type {
		case "clearinghouseState":
			if req.DEX == "xyz" {
				// xyz DEX 返回 NBIS 持仓；主账户权益独立返回
				resp := `{
					"marginSummary": {
						"accountValue": "789.64",
						"totalMarginUsed": "0.0"
					},
					"withdrawable": "789.64",
					"assetPositions": [
						{
							"position": {
								"coin": "NBIS",
								"szi": "1.27",
								"entryPx": "247.70",
								"unrealizedPnl": "0.0",
								"liquidationPx": "0.0",
								"leverage": {"type": "cross", "value": 1.0}
							}
						}
					]
				}`
				_, _ = w.Write([]byte(resp))
			} else {
				// 其他 DEX 空持仓
				_, _ = w.Write([]byte(`{"marginSummary":{"accountValue":"789.64","totalMarginUsed":"0"},"withdrawable":"789.64","assetPositions":[]}`))
			}
		case "frontendOpenOrders":
			if req.DEX == "xyz" {
				// xyz DEX 挂单
				resp := `[
					{
						"coin": "NBIS",
						"oid": 8888,
						"cloid": "0xabc123",
						"triggerCondition": "Trigger: <= 240.0",
						"triggerPx": "240.0",
						"limitPx": "238.0",
						"sz": "1.27",
						"side": "SELL",
						"reduceOnly": true,
						"orderType": "Stop Market"
					}
				]`
				_, _ = w.Write([]byte(resp))
			} else {
				_, _ = w.Write([]byte(`[]`))
			}
		default:
			_, _ = w.Write([]byte(`{}`))
		}
	}))
	defer server.Close()

	client := hyperliquid.NewClientWithBaseURL(server.Client(), server.URL)

	// 1. 部分 DEX (flx) 失败时: 必须报错，不能假绿
	flxShouldFail = true
	{
		var stdout, stderr bytes.Buffer
		p := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)

		origWriter := hyperliquid.DiagnosticWriter
		hyperliquid.SetDiagnosticWriter(&stderr)
		defer func() { hyperliquid.SetDiagnosticWriter(origWriter) }()

		_, errReconcile := runReconcile(context.Background(), cfg, p, client)
		if errReconcile == nil || !strings.Contains(errReconcile.Error(), "拉取链上账户事实不完整") {
			t.Fatalf("部分 DEX 失败时期望 runReconcile 明确报错，得到: %v", errReconcile)
		}
		if stdout.Len() != 0 {
			t.Fatalf("部分 DEX 失败时 stdout 严禁输出对账成功报告: %s", stdout.String())
		}
		// 诊断日志应在 stderr，而不是污染 stdout
		if !strings.Contains(stderr.String(), "[WARN]") || !strings.Contains(stderr.String(), "flx") {
			t.Errorf("期望 stderr 输出诊断 WARN，得到: %s", stderr.String())
		}
	}

	// 2. 全部 DEX 恢复正常时: 成功对账，IsMatched=true，且 stdout 纯净 JSON
	flxShouldFail = false
	{
		var stdout, stderr bytes.Buffer
		p := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)

		report, errReconcile := runReconcile(context.Background(), cfg, p, client)
		if errReconcile != nil {
			t.Fatalf("全部正常时期望成功，得到: %v", errReconcile)
		}
		if !report.IsMatched {
			t.Errorf("全部正常且止损吻合时期望 IsMatched=true")
		}

		// 验证 stdout 是纯净且合法的 JSON，绝无 WARN 混入
		var parsed ReconcileReport
		if errJSON := json.Unmarshal(stdout.Bytes(), &parsed); errJSON != nil {
			t.Fatalf("stdout 输出必须为可解析 JSON: %v, raw: %s", errJSON, stdout.String())
		}
		if strings.Contains(stdout.String(), "[WARN]") {
			t.Errorf("stdout 严禁包含 [WARN] 污染: %s", stdout.String())
		}
	}
}

// TestRunReconcile_STOP02_BoundaryRegressions 验证 R1-R4 返工后的正确对账语义回归
func TestRunReconcile_STOP02_BoundaryRegressions(t *testing.T) {
	cases := []struct {
		name              string
		expectMatched     bool
		expectMissingProt bool
		expectStatus      ReconcileStatus
		causeCheck        string
	}{
		{
			name:              "empty_condition",
			expectMatched:     false,
			expectMissingProt: true,
			expectStatus:      StatusMissingRemote,
			causeCheck:        "未检出有效止损单保护",
		},
		{
			name:              "missing_remote_cloid",
			expectMatched:     false,
			expectMissingProt: false,
			expectStatus:      StatusMissingLocal,
			causeCheck:        "缺少 CLOID 归属证据",
		},
		{
			name:              "price_only_tracking",
			expectMatched:     false,
			expectMissingProt: false,
			expectStatus:      StatusMissingLocal,
			causeCheck:        "缺少 CLOID 归属证据",
		},
		{
			name:              "tiny_unprotected",
			expectMatched:     false,
			expectMissingProt: true,
			expectStatus:      StatusMissingRemote,
			causeCheck:        "未检出有效止损单保护",
		},
		{
			name:              "tiny_undercovered",
			expectMatched:     false,
			expectMissingProt: true,
			expectStatus:      StatusMissingRemote,
			causeCheck:        "未检出有效止损单保护",
		},
		{
			name:              "rounded_stop_price",
			expectMatched:     true,
			expectMissingProt: false,
			expectStatus:      StatusMatch,
			causeCheck:        "受本地跟踪",
		},
		{
			name:              "price_drift_exceeded",
			expectMatched:     false,
			expectMissingProt: true,
			expectStatus:      StatusDiff,
			causeCheck:        "止损触发价与本地记录不一致",
		},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			tmp := t.TempDir()
			dbPath := filepath.Join(tmp, "trading_log.db")
			createMockTradingDB(t, dbPath)
			d, err := sql.Open("sqlite", dbPath)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := d.Exec("INSERT INTO shadow_state VALUES ('sl_cloid_NBIS','0xabc123'),('sl_px_NBIS','240')"); err != nil {
				t.Fatal(err)
			}
			pos := hyperliquid.OnchainPosition{Symbol: "NBIS", DEX: "xyz", Size: 1.27, EntryPx: 247.70}
			order := hyperliquid.TriggerOrder{
				Symbol:           "NBIS",
				DEX:              "xyz",
				Side:             "SELL",
				Size:             1.27,
				OID:              8888,
				Cloid:            "0xabc123",
				TriggerCondition: "Price below 240",
				TriggerPx:        240,
				LimitPx:          238,
				IsReduceOnly:     true,
			}
			orders := []hyperliquid.TriggerOrder{order}

			switch tc.name {
			case "empty_condition":
				orders[0].TriggerCondition = ""
			case "missing_remote_cloid":
				orders[0].Cloid = ""
			case "price_only_tracking":
				if _, err := d.Exec("DELETE FROM shadow_state WHERE key='sl_cloid_NBIS'"); err != nil {
					t.Fatal(err)
				}
			case "tiny_unprotected":
				pos.Size = 0.00005
				orders = nil
				if _, err := d.Exec("UPDATE position_snapshots SET size=?", pos.Size); err != nil {
					t.Fatal(err)
				}
			case "tiny_undercovered":
				pos.Size = 0.0002
				orders[0].Size = 0.00011 // 55% 覆盖率
				if _, err := d.Exec("UPDATE position_snapshots SET size=?", pos.Size); err != nil {
					t.Fatal(err)
				}
			case "rounded_stop_price":
				orders[0].TriggerPx = 240.1 // 漂移 0.0417% <= 0.1% 容差
				orders[0].TriggerCondition = "Price below 240.1"
			case "price_drift_exceeded":
				orders[0].TriggerPx = 240.5 // 漂移 0.208% > 0.1% 容差
				orders[0].TriggerCondition = "Price below 240.5"
			}
			if err := d.Close(); err != nil {
				t.Fatal(err)
			}

			var out, diag bytes.Buffer
			printer := output.NewPrinter(&out, &diag, output.FormatJSON, true, false, false)
			cfg := &config.Config{TradingDBPath: dbPath, AccountAddress: "0xABC"}
			source := fixedAccountSummary{value: &hyperliquid.AccountSummary{
				AccountValue: 789.64,
				Positions:    []hyperliquid.OnchainPosition{pos},
				OpenOrders:   orders,
				IsComplete:   true,
			}}
			report, err := runReconcile(context.Background(), cfg, printer, source)
			if err != nil {
				t.Fatalf("runReconcile 失败: %v", err)
			}

			if report.IsMatched != tc.expectMatched {
				t.Errorf("%s: 期望 IsMatched=%v, 实际=%v", tc.name, tc.expectMatched, report.IsMatched)
			}
			if report.HasMissingProtection() != tc.expectMissingProt {
				t.Errorf("%s: 期望 HasMissingProtection=%v, 实际=%v", tc.name, tc.expectMissingProt, report.HasMissingProtection())
			}

			var found *ReconcileItem
			for idx := range report.Items {
				it := &report.Items[idx]
				if it.Category == "ORDER" && it.Symbol == "NBIS" {
					found = it
					break
				}
			}
			if found == nil {
				t.Fatalf("%s: 未找到 NBIS ORDER 条目", tc.name)
			}
			if found.Status != tc.expectStatus {
				t.Errorf("%s: 期望 ORDER Status=%s, 实际=%s", tc.name, tc.expectStatus, found.Status)
			}
			if !strings.Contains(found.LikelyCause, tc.causeCheck) {
				t.Errorf("%s: 期望原因包含 %q, 实际=%q", tc.name, tc.causeCheck, found.LikelyCause)
			}
			if !tc.expectMatched && tc.expectStatus != StatusMatch && strings.Contains(found.LikelyCause, "受本地跟踪") {
				t.Errorf("%s: 未确认匹配时严禁断言为受本地跟踪", tc.name)
			}
		})
	}
}

// TestRunReconcile_STOP02_MultiPriceScales 验证多价格尺度 (高价 BTC / 低价 DOGE) 相对 0.1% 容差正确性
func TestRunReconcile_STOP02_MultiPriceScales(t *testing.T) {
	cases := []struct {
		name          string
		symbol        string
		posSize       float64
		localSlPx     float64
		orderTrigger  float64
		expectMatched bool
	}{
		// 高价标的 BTC: 期望 60000, 0.1% 容差为 60
		{"BTC_within_tolerance", "BTC", 0.1, 60000.0, 60050.0, true},   // +50 (0.0833% <= 0.1%)
		{"BTC_exceeds_tolerance", "BTC", 0.1, 60000.0, 60100.0, false}, // +100 (0.1667% > 0.1%)
		// 低价标的 DOGE: 期望 0.12, 0.1% 容差为 0.00012
		{"DOGE_within_tolerance", "MAIN:DOGE", 1000.0, 0.12, 0.1201, true},   // +0.0001 (0.0833% <= 0.1%)
		{"DOGE_exceeds_tolerance", "MAIN:DOGE", 1000.0, 0.12, 0.1203, false}, // +0.0003 (0.25% > 0.1%)
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			tmp := t.TempDir()
			dbPath := filepath.Join(tmp, "trading_log.db")
			createMockTradingDB(t, dbPath)
			d, err := sql.Open("sqlite", dbPath)
			if err != nil {
				t.Fatal(err)
			}
			cloidKey := fmt.Sprintf("sl_cloid_%s", tc.symbol)
			pxKey := fmt.Sprintf("sl_px_%s", tc.symbol)
			if _, err := d.Exec("INSERT INTO shadow_state VALUES (?, '0xabc123'), (?, ?)", cloidKey, pxKey, fmt.Sprintf("%.6f", tc.localSlPx)); err != nil {
				t.Fatal(err)
			}
			if _, err := d.Exec("DELETE FROM position_snapshots"); err != nil {
				t.Fatal(err)
			}
			if _, err := d.Exec("INSERT INTO position_snapshots VALUES (?, ?, ?, ?, '2026-09-24T17:00:00Z')", tc.symbol, tc.posSize, tc.localSlPx*1.05, tc.localSlPx*1.05); err != nil {
				t.Fatal(err)
			}
			if _, err := d.Exec("UPDATE equity SET equity=10000.0, capital=10000.0"); err != nil {
				t.Fatal(err)
			}
			if err := d.Close(); err != nil {
				t.Fatal(err)
			}

			pos := hyperliquid.OnchainPosition{Symbol: tc.symbol, Size: tc.posSize, EntryPx: tc.localSlPx * 1.05}
			order := hyperliquid.TriggerOrder{
				Symbol:           tc.symbol,
				Side:             "SELL",
				Size:             tc.posSize,
				OID:              9999,
				Cloid:            "0xabc123",
				TriggerCondition: fmt.Sprintf("Price below %.4f", tc.orderTrigger),
				TriggerPx:        tc.orderTrigger,
				IsReduceOnly:     true,
			}

			var out, diag bytes.Buffer
			printer := output.NewPrinter(&out, &diag, output.FormatJSON, true, false, false)
			cfg := &config.Config{TradingDBPath: dbPath, AccountAddress: "0xABC"}
			source := fixedAccountSummary{value: &hyperliquid.AccountSummary{
				AccountValue: 10000.0,
				Positions:    []hyperliquid.OnchainPosition{pos},
				OpenOrders:   []hyperliquid.TriggerOrder{order},
				IsComplete:   true,
			}}
			report, err := runReconcile(context.Background(), cfg, printer, source)
			if err != nil {
				t.Fatalf("runReconcile 失败: %v", err)
			}
			if report.IsMatched != tc.expectMatched {
				t.Errorf("%s: 期望 IsMatched=%v, 实际=%v", tc.name, tc.expectMatched, report.IsMatched)
			}
		})
	}
}

// TestRunReconcile_HTTPTest_ScopedDEXAndPositionValidation 验证真实 HTTP 调用链中 DEX 隔离、side 有效性与 szi 解析异常传播
func TestRunReconcile_HTTPTest_ScopedDEXAndPositionValidation(t *testing.T) {
	cases := []struct {
		name              string
		posSizeStr        string
		posSizeVal        float64
		orderSide         string
		orderTriggerCond  string
		orderTriggerPx    float64
		dbIsFlat          bool
		dbSlPx            float64
		expectErr         bool
		expectMatched     bool
		expectMissingProt bool
	}{
		{
			name:              "valid_side_match",
			posSizeStr:        "1.27",
			posSizeVal:        1.27,
			orderSide:         "A", // 合法 SELL / Ask
			orderTriggerCond:  "Price below 240",
			orderTriggerPx:    240.0,
			dbIsFlat:          false,
			dbSlPx:            240.0,
			expectErr:         false,
			expectMatched:     true,
			expectMissingProt: false,
		},
		{
			name:              "invalid_side_rejected",
			posSizeStr:        "1.27",
			posSizeVal:        1.27,
			orderSide:         "NOT_A_SIDE", // 无效 side
			orderTriggerCond:  "Price below 240",
			orderTriggerPx:    240.0,
			dbIsFlat:          false,
			dbSlPx:            240.0,
			expectErr:         false,
			expectMatched:     false,
			expectMissingProt: true,
		},
		{
			name:       "bad_position_size_nan",
			posSizeStr: "not-a-number",
			orderSide:  "",
			dbIsFlat:   true,
			expectErr:  true,
		},
		{
			name:       "bad_position_size_empty",
			posSizeStr: "",
			orderSide:  "",
			dbIsFlat:   true,
			expectErr:  true,
		},
		{
			name:       "bad_position_size_inf",
			posSizeStr: "Infinity",
			orderSide:  "",
			dbIsFlat:   true,
			expectErr:  true,
		},
		{
			name:              "valid_zero_size_filtered_to_flat",
			posSizeStr:        "0",
			orderSide:         "",
			dbIsFlat:          true,
			expectErr:         false,
			expectMatched:     true,
			expectMissingProt: false,
		},
		{
			name:              "valid_short_position_match",
			posSizeStr:        "-1.27",
			posSizeVal:        -1.27,
			orderSide:         "B", // 合法 BUY / Bid
			orderTriggerCond:  "Price above 250",
			orderTriggerPx:    250.0,
			dbIsFlat:          false,
			dbSlPx:            250.0,
			expectErr:         false,
			expectMatched:     true,
			expectMissingProt: false,
		},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			tmpDir := t.TempDir()
			dbPath := filepath.Join(tmpDir, "trading_log.db")
			createMockTradingDB(t, dbPath)
			d, err := sql.Open("sqlite", dbPath)
			if err != nil {
				t.Fatal(err)
			}
			if tc.dbIsFlat {
				if _, err := d.Exec("DELETE FROM position_snapshots"); err != nil {
					t.Fatal(err)
				}
				if _, err := d.Exec("INSERT INTO position_snapshots VALUES ('__FLAT__',0,0,0,'2026-09-24T17:00:00Z')"); err != nil {
					t.Fatal(err)
				}
				if _, err := d.Exec("DELETE FROM shadow_state WHERE key LIKE 'sl_%'"); err != nil {
					t.Fatal(err)
				}
				if _, err := d.Exec("UPDATE equity SET positions=0"); err != nil {
					t.Fatal(err)
				}
			} else {
				if _, err := d.Exec("DELETE FROM position_snapshots"); err != nil {
					t.Fatal(err)
				}
				if _, err := d.Exec("INSERT INTO position_snapshots VALUES ('NBIS', ?, 247.70, 248.00, '2026-09-24T17:00:00Z')", tc.posSizeVal); err != nil {
					t.Fatal(err)
				}
				if _, err := d.Exec("INSERT INTO shadow_state VALUES ('sl_cloid_NBIS','0xabc123'),('sl_px_NBIS', ?)", fmt.Sprintf("%.4f", tc.dbSlPx)); err != nil {
					t.Fatal(err)
				}
			}
			_ = d.Close()

			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				var req struct {
					Type string `json:"type"`
					DEX  string `json:"dex"`
				}
				if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
					t.Error(err)
					return
				}
				switch req.Type {
				case "clearinghouseState":
					positions := []any{}
					// 仅目标 xyz DEX 返回 NBIS，其余所有 Builder DEX 返回空切片
					if req.DEX == "xyz" {
						positions = append(positions, map[string]any{
							"position": map[string]any{
								"coin":          "NBIS",
								"szi":           tc.posSizeStr,
								"entryPx":       "247.70",
								"unrealizedPnl": "0.0",
								"liquidationPx": "180.0",
							},
						})
					}
					_ = json.NewEncoder(w).Encode(map[string]any{
						"marginSummary": map[string]string{
							"accountValue":    "789.64",
							"totalMarginUsed": "0.0",
						},
						"withdrawable":   "789.64",
						"assetPositions": positions,
					})
				case "frontendOpenOrders":
					orders := []any{}
					// 仅目标 xyz DEX 在有挂单测试时返回挂单，其余所有 Builder DEX 返回空切片
					if req.DEX == "xyz" && tc.orderSide != "" {
						orders = append(orders, map[string]any{
							"coin":             "NBIS",
							"oid":              8888,
							"cloid":            "0xabc123",
							"side":             tc.orderSide,
							"sz":               "1.27",
							"triggerCondition": tc.orderTriggerCond,
							"triggerPx":        fmt.Sprintf("%.4f", tc.orderTriggerPx),
							"limitPx":          "238.0",
							"reduceOnly":       true,
							"orderType":        "Stop Market",
						})
					}
					_ = json.NewEncoder(w).Encode(orders)
				default:
					_ = json.NewEncoder(w).Encode(map[string]any{"balances": []any{}})
				}
			}))
			defer server.Close()

			cfg := &config.Config{
				ProjectRoot:    tmpDir,
				DataDir:        tmpDir,
				TradingDBPath:  dbPath,
				AccountAddress: "0x48DD016824F6977211e894ca89AAbFfEB529dD46",
			}

			client := hyperliquid.NewClientWithBaseURL(server.Client(), server.URL)
			var stdout, stderr bytes.Buffer
			p := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)

			report, errReconcile := runReconcile(context.Background(), cfg, p, client)
			if tc.expectErr {
				if errReconcile == nil {
					t.Fatalf("%s: 期望报错阻断，但得到成功 report", tc.name)
				}
				if stdout.Len() != 0 {
					t.Errorf("%s: 发生异常时 stdout 严禁输出成功对账单", tc.name)
				}
				return
			}

			if errReconcile != nil {
				t.Fatalf("%s: 期望 runReconcile 成功，实际报错: %v", tc.name, errReconcile)
			}
			if report.IsMatched != tc.expectMatched {
				t.Errorf("%s: 期望 IsMatched=%v, 实际=%v", tc.name, tc.expectMatched, report.IsMatched)
			}
			if report.HasMissingProtection() != tc.expectMissingProt {
				t.Errorf("%s: 期望 HasMissingProtection=%v, 实际=%v", tc.name, tc.expectMissingProt, report.HasMissingProtection())
			}
		})
	}
}
