package ops

import (
	"context"
	"database/sql"
	"path/filepath"
	"testing"
	"time"

	_ "modernc.org/sqlite"
)

func createTestDiagDB(t *testing.T) string {
	t.Helper()
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")

	conn, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("创建测试数据库失败: %v", err)
	}
	defer conn.Close()

	schema := `
	CREATE TABLE equity (
		ts TEXT PRIMARY KEY,
		equity REAL,
		capital REAL,
		positions INTEGER
	);

	CREATE TABLE pool_symbols (
		symbol TEXT PRIMARY KEY,
		config TEXT NOT NULL,
		updated_at TEXT DEFAULT CURRENT_TIMESTAMP
	);

	CREATE TABLE event_log (
		id INTEGER PRIMARY KEY AUTOINCREMENT,
		timestamp TEXT NOT NULL,
		event_type TEXT NOT NULL,
		trade_id TEXT,
		symbol TEXT,
		data TEXT,
		created_at TEXT DEFAULT CURRENT_TIMESTAMP
	);
	`
	if _, err := conn.Exec(schema); err != nil {
		t.Fatalf("初始化表结构失败: %v", err)
	}

	return dbPath
}

func TestCheckEquityContinuity_NoGap(t *testing.T) {
	dbPath := createTestDiagDB(t)

	conn, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("打开连接失败: %v", err)
	}
	defer conn.Close()

	base := time.Date(2026, 10, 8, 0, 0, 0, 0, time.UTC)
	for i := 0; i < 10; i++ {
		ts := base.Add(time.Duration(i*30) * time.Second).Format("2006-01-02 15:04:05")
		_, err := conn.Exec("INSERT INTO equity (ts, equity, capital, positions) VALUES (?, 1000.0, 1000.0, 0)", ts)
		if err != nil {
			t.Fatalf("插入 equity 失败: %v", err)
		}
	}

	ctx := context.Background()
	report := CheckEquityContinuity(ctx, dbPath, 90*time.Second)

	if report.Status != "OK" {
		t.Errorf("期望 Status=OK, 得到 %s (detail: %s)", report.Status, report.Detail)
	}
	if report.PointsChecked != 10 {
		t.Errorf("期望 PointsChecked=10, 得到 %d", report.PointsChecked)
	}
	if report.GapsCount != 0 {
		t.Errorf("期望 GapsCount=0, 得到 %d", report.GapsCount)
	}
	if report.MaxGapSec != 30.0 {
		t.Errorf("期望 MaxGapSec=30.0, 得到 %.1f", report.MaxGapSec)
	}
}

func TestCheckEquityContinuity_WithGap(t *testing.T) {
	dbPath := createTestDiagDB(t)

	conn, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("打开连接失败: %v", err)
	}
	defer conn.Close()

	base := time.Date(2026, 10, 8, 0, 0, 0, 0, time.UTC)
	// 点 1: 00:00:00
	_, _ = conn.Exec("INSERT INTO equity (ts, equity, capital, positions) VALUES (?, 1000.0, 1000.0, 0)", base.Format("2006-01-02 15:04:05"))
	// 点 2: 00:00:30 (间隔 30s)
	_, _ = conn.Exec("INSERT INTO equity (ts, equity, capital, positions) VALUES (?, 1000.0, 1000.0, 0)", base.Add(30*time.Second).Format("2006-01-02 15:04:05"))
	// 点 3: 00:03:00 (间隔 150s > 90s, 应该检出丢点)
	_, _ = conn.Exec("INSERT INTO equity (ts, equity, capital, positions) VALUES (?, 1000.0, 1000.0, 0)", base.Add(180*time.Second).Format("2006-01-02 15:04:05"))

	ctx := context.Background()
	report := CheckEquityContinuity(ctx, dbPath, 90*time.Second)

	if report.Status != "GAP_DETECTED" {
		t.Errorf("期望 Status=GAP_DETECTED, 得到 %s", report.Status)
	}
	if report.GapsCount != 1 {
		t.Errorf("期望 GapsCount=1, 得到 %d", report.GapsCount)
	}
	if len(report.Gaps) != 1 || report.Gaps[0].GapSec != 150.0 {
		t.Errorf("期望检出 150.0s 丢点, 得到: %v", report.Gaps)
	}
}
