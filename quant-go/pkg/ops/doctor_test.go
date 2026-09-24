package ops

import (
	"bytes"
	"context"
	"database/sql"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/output"
)

func TestRunDoctor_LocalOnly(t *testing.T) {
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")

	// 创建带完整表结构的 mock db
	createMockTradingDB(t, dbPath)

	cfg := &config.Config{
		ProjectRoot:    tmpDir,
		DataDir:        tmpDir,
		TradingDBPath:  dbPath,
		CloudHost:      "127.0.0.1",
		SSHPort:        "9999", // 故意写不可达端口，验证 doctor 具备容错能力
		SSHKeyPath:     filepath.Join(tmpDir, "dummy_key"),
		AccountAddress: "0x48DD016824F6977211e894ca89AAbFfEB529dD46",
	}

	var stdout, stderr bytes.Buffer
	p := output.NewPrinter(&stdout, &stderr, output.FormatTable, true, false, false)

	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()

	err := RunDoctor(ctx, cfg, p)
	if err != nil {
		t.Fatalf("RunDoctor 应该容错完成全部检查，得到错误: %v", err)
	}

	outStr := stdout.String()
	if !strings.Contains(outStr, "XNLH 系统全景自动诊断") {
		t.Errorf("未包含诊断标题: %s", outStr)
	}
	if !strings.Contains(outStr, "本地 trading_log.db") {
		t.Errorf("未包含本地数据库检查项: %s", outStr)
	}
}

func createMockTradingDB(t *testing.T, dbPath string) {
	t.Helper()
	sqlStmt := `
		CREATE TABLE trades (ts TEXT, trade_id TEXT, symbol TEXT, direction TEXT, entry_price REAL, exit_price REAL, entry_time TEXT, exit_time TEXT, exit_type TEXT, pnl REAL, pnl_pct REAL, fee_total REAL);
		CREATE TABLE equity (ts TEXT, equity REAL, capital REAL, positions INTEGER);
		CREATE TABLE position_snapshots (symbol TEXT, size REAL, entry_price REAL, mark_price REAL, ts TEXT);
		CREATE TABLE signals (symbol TEXT, signal INTEGER, ts TEXT);
		CREATE TABLE event_log (ts TEXT, event_type TEXT, message TEXT);
		CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);
		INSERT INTO equity VALUES ('2026-09-24T17:00:00Z', 789.64, 789.64, 1);
		INSERT INTO position_snapshots VALUES ('NBIS', 1.27, 247.70, 248.00, '2026-09-24T17:00:00Z');
		INSERT INTO shadow_state VALUES ('breadth_gate_state', '{"asof":"2026-09-24 06:00:00","day":"2026-09-24","n_elig":70,"b_now":0.629,"b_ref_7d":0.814,"drop_pp":-18.5,"new_trigger":false,"state":"OFF","needs_human":false,"reason":null}');
	`
	f, err := os.Create(dbPath)
	if err != nil {
		t.Fatalf("创建 db 文件失败: %v", err)
	}
	_ = f.Close()

	d, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("连接 db 失败: %v", err)
	}
	defer d.Close()

	if _, err := d.Exec(sqlStmt); err != nil {
		t.Fatalf("初始化 mock db 失败: %v", err)
	}
}
