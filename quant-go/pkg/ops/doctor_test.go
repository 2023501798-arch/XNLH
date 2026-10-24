package ops

import (
	"bytes"
	"context"
	"database/sql"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/output"
)

// Run the real diagnostic in a private network namespace. Config overrides alone
// do not isolate its default SSH runner or its real HTTP client.
func TestRunDoctor_LocalOnly(t *testing.T) {
	if os.Getenv("XNLH_DOCTOR_OFFLINE_CHILD") != "1" {
		private := t.TempDir()
		parentNet, err := os.Readlink("/proc/self/ns/net")
		if err != nil {
			t.Fatal(err)
		}
		fakeSSH := filepath.Join(private, "ssh")
		if err := os.WriteFile(fakeSSH, []byte("#!/bin/sh\nprintf 'blocked\\n' >> \"$HOME/ssh-attempts\"\nexit 1\n"), 0700); err != nil {
			t.Fatal(err)
		}
		ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
		defer cancel()
		cmd := exec.CommandContext(ctx, "unshare", "-Urnm", "--", os.Args[0], "-test.run=^TestRunDoctor_LocalOnly$", "-test.v")
		cmd.Dir = private
		cmd.Env = []string{"PATH=" + private + ":/usr/bin:/bin", "HOME=" + private, "XNLH_DOCTOR_OFFLINE_CHILD=1", "XNLH_DOCTOR_PARENT_NET=" + parentNet}
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("offline doctor failed (no unsafe fallback): %v\n%s", err, out)
		}
		attempts, err := os.ReadFile(filepath.Join(private, "ssh-attempts"))
		if err != nil || !strings.Contains(string(attempts), "blocked") {
			t.Fatalf("SSH stub was not exercised: %s %v", attempts, err)
		}
		t.Log(string(out))
		return
	}
	parentNet := os.Getenv("XNLH_DOCTOR_PARENT_NET")
	childNet, err := os.Readlink("/proc/self/ns/net")
	if err != nil || parentNet == "" || parentNet == childNet {
		t.Fatalf("network namespace not isolated: %s %s %v", parentNet, childNet, err)
	}

	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")

	// 创建带完整表结构的 mock db
	createMockTradingDB(t, dbPath)

	cfg := &config.Config{
		ProjectRoot:    tmpDir,
		DataDir:        tmpDir,
		TradingDBPath:  dbPath,
		CloudHost:      "127.0.0.1",
		SSHPort:        "9999", // Namespace and SSH stub enforce isolation; config alone does not.
		SSHKeyPath:     filepath.Join(tmpDir, "dummy_key"),
		AccountAddress: "0x0000000000000000000000000000000000000001",
	}

	var stdout, stderr bytes.Buffer
	p := output.NewPrinter(&stdout, &stderr, output.FormatTable, true, false, false)

	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()

	err = RunDoctor(ctx, cfg, p)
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
