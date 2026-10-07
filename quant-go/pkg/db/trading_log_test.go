package db

import (
	"database/sql"
	"path/filepath"
	"testing"
	"time"

	_ "modernc.org/sqlite"
)

func createTestDB(t *testing.T) string {
	t.Helper()
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "test_trading_log.db")

	conn, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("创建测试数据库失败: %v", err)
	}
	defer conn.Close()

	schema := `
	CREATE TABLE position_snapshots (
		symbol TEXT,
		size REAL,
		entry_price REAL,
		mark_price REAL,
		ts TEXT
	);

	CREATE TABLE equity (
		ts TEXT,
		equity REAL,
		capital REAL,
		positions INTEGER
	);

	CREATE TABLE trades (
		ts TEXT,
		trade_id TEXT,
		symbol TEXT,
		direction TEXT,
		entry_price REAL,
		exit_price REAL,
		entry_time TEXT,
		exit_time TEXT,
		exit_type TEXT,
		pnl REAL,
		pnl_pct REAL,
		fee_total REAL
	);

	CREATE TABLE shadow_state (
		key TEXT PRIMARY KEY,
		value TEXT
	);

	CREATE TABLE pool_symbols (
		symbol TEXT PRIMARY KEY,
		config TEXT NOT NULL,
		updated_at TEXT DEFAULT CURRENT_TIMESTAMP
	);
	`
	if _, err := conn.Exec(schema); err != nil {
		t.Fatalf("初始化表结构失败: %v", err)
	}

	return dbPath
}

func TestOpenReadOnly(t *testing.T) {
	dbPath := createTestDB(t)

	db, err := OpenReadOnly(dbPath)
	if err != nil {
		t.Fatalf("OpenReadOnly 失败: %v", err)
	}
	defer db.Close()

	if db.Path() != dbPath {
		t.Errorf("Path() = %q, expected %q", db.Path(), dbPath)
	}

	// 只读模式下尝试写入应报错
	_, err = db.conn.Exec("INSERT INTO shadow_state (key, value) VALUES ('k', 'v')")
	if err == nil {
		t.Error("期望只读模式下写入失败，但执行成功了")
	}
}

func TestGetLatestPositions(t *testing.T) {
	dbPath := createTestDB(t)

	// 先测空表
	db, err := OpenReadOnly(dbPath)
	if err != nil {
		t.Fatalf("OpenReadOnly 失败: %v", err)
	}
	defer db.Close()

	positions, err := db.GetLatestPositions()
	if err != nil {
		t.Fatalf("空表 GetLatestPositions 异常: %v", err)
	}
	if len(positions) != 0 {
		t.Errorf("期望空表返回 0 条，得到 %d 条", len(positions))
	}

	// 插入数据
	writeConn, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("打开写连接失败: %v", err)
	}
	defer writeConn.Close()

	// 批次 1 (旧批次)
	_, _ = writeConn.Exec(`INSERT INTO position_snapshots VALUES ('BTC', 0.5, 60000, 60500, '2026-09-22 10:00:00')`)
	// 批次 2 (最新批次)
	_, _ = writeConn.Exec(`INSERT INTO position_snapshots VALUES ('KORU', -10.0, 15.5, 14.8, '2026-09-23 10:00:00')`)
	_, _ = writeConn.Exec(`INSERT INTO position_snapshots VALUES ('NBIS', 5.0, 100.0, 105.0, '2026-09-23 10:00:00')`)
	_, _ = writeConn.Exec(`INSERT INTO position_snapshots VALUES ('__FLAT__', 0.0, 0.0, 0.0, '2026-09-23 10:00:00')`)
	_, _ = writeConn.Exec(`INSERT INTO position_snapshots VALUES ('SOL', 0.0, 150.0, 150.0, '2026-09-23 10:00:00')`)

	positions, err = db.GetLatestPositions()
	if err != nil {
		t.Fatalf("GetLatestPositions 失败: %v", err)
	}

	if len(positions) != 2 {
		t.Fatalf("期望过滤后剩余 2 个持仓，实际得到 %d", len(positions))
	}

	foundKoru := false
	foundNbis := false
	for _, p := range positions {
		if p.Symbol == "KORU" {
			foundKoru = true
			if p.Side != "SHORT" || p.Size != -10.0 || p.EntryPrice != 15.5 {
				t.Errorf("KORU 持仓解析异常: %+v", p)
			}
		}
		if p.Symbol == "NBIS" {
			foundNbis = true
			if p.Side != "LONG" || p.Size != 5.0 || p.EntryPrice != 100.0 {
				t.Errorf("NBIS 持仓解析异常: %+v", p)
			}
		}
	}
	if !foundKoru || !foundNbis {
		t.Errorf("未能完整读取期望的持仓")
	}
}

func TestGetLatestEquity(t *testing.T) {
	dbPath := createTestDB(t)

	db, err := OpenReadOnly(dbPath)
	if err != nil {
		t.Fatalf("OpenReadOnly 失败: %v", err)
	}
	defer db.Close()

	// 1. 空表
	eq, err := db.GetLatestEquity()
	if err != nil {
		t.Fatalf("空表 GetLatestEquity 报错: %v", err)
	}
	if eq != nil {
		t.Errorf("期望空表返回 nil, 实际得到 %+v", eq)
	}

	// 2. 写入数据
	writeConn, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("写连接失败: %v", err)
	}
	defer writeConn.Close()

	_, _ = writeConn.Exec(`INSERT INTO equity VALUES ('2026-09-22 08:00:00', 500.0, 500.0, 1)`)
	_, _ = writeConn.Exec(`INSERT INTO equity VALUES ('2026-09-23 08:00:00', 608.5, 590.0, 2)`)

	eq, err = db.GetLatestEquity()
	if err != nil {
		t.Fatalf("GetLatestEquity 失败: %v", err)
	}
	if eq == nil {
		t.Fatal("期望返回最新记录，但得到 nil")
	}
	if eq.Timestamp != "2026-09-23 08:00:00" || eq.Equity != 608.5 || eq.Positions != 2 {
		t.Errorf("最新权益解析异常: %+v", eq)
	}
}

func TestGetRecentTrades(t *testing.T) {
	dbPath := createTestDB(t)

	db, err := OpenReadOnly(dbPath)
	if err != nil {
		t.Fatalf("OpenReadOnly 失败: %v", err)
	}
	defer db.Close()

	writeConn, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("写连接失败: %v", err)
	}
	defer writeConn.Close()

	// 插入 3 笔交易
	_, _ = writeConn.Exec(`INSERT INTO trades VALUES ('2026-09-21 10:00:00', 'T1', 'ARM', 'LONG', 120.0, 125.0, '2026-09-21 09:00:00', '2026-09-21 10:00:00', 'take_profit', 5.0, 0.0416, 0.1)`)
	_, _ = writeConn.Exec(`INSERT INTO trades VALUES ('2026-09-22 10:00:00', 'T2', 'NBIS', 'SHORT', 100.0, 95.0, '2026-09-22 09:00:00', '2026-09-22 10:00:00', 'take_profit', 5.0, 0.05, 0.1)`)
	_, _ = writeConn.Exec(`INSERT INTO trades VALUES ('2026-09-23 10:00:00', 'T3', 'KORU', 'SHORT', 15.0, 16.0, '2026-09-23 09:00:00', '2026-09-23 10:00:00', 'stop_loss', -1.0, -0.066, 0.05)`)

	trades, err := db.GetRecentTrades(2)
	if err != nil {
		t.Fatalf("GetRecentTrades 失败: %v", err)
	}
	if len(trades) != 2 {
		t.Fatalf("期望 limit 2 返回 2 条，实际得到 %d 条", len(trades))
	}
	// 验证按 ts DESC 排序，第一笔应为 T3
	if trades[0].TradeID != "T3" || trades[1].TradeID != "T2" {
		t.Errorf("交易记录排序不符预期: %+v", trades)
	}
}

func TestGetRecentClosedTrades(t *testing.T) {
	dbPath := createTestDB(t)

	db, err := OpenReadOnly(dbPath)
	if err != nil {
		t.Fatalf("OpenReadOnly 失败: %v", err)
	}
	defer db.Close()

	writeConn, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("写连接失败: %v", err)
	}
	defer writeConn.Close()

	// 插入：已平仓单与未平仓单 (exit_time 为 NULL 或 pnl 为 NULL)
	_, _ = writeConn.Exec(`INSERT INTO trades VALUES ('2026-09-21 10:00:00', 'T1', 'ARM', 'LONG', 120.0, 125.0, '2026-09-21 09:00:00', '2026-09-21 10:00:00', 'take_profit', 5.0, 0.0416, 0.1)`)
	_, _ = writeConn.Exec(`INSERT INTO trades VALUES ('2026-09-22 10:00:00', 'T_OPEN', 'OPEN_SYM', 'LONG', 50.0, NULL, '2026-09-22 09:00:00', NULL, NULL, NULL, NULL, 0.0)`)
	_, _ = writeConn.Exec(`INSERT INTO trades VALUES ('2026-09-23 10:00:00', 'T3', 'KORU', 'SHORT', 15.0, 16.0, '2026-09-23 09:00:00', '2026-09-23 10:00:00', 'stop_loss', -1.0, -0.066, 0.05)`)

	closed, err := db.GetRecentClosedTrades(10)
	if err != nil {
		t.Fatalf("GetRecentClosedTrades 失败: %v", err)
	}
	if len(closed) != 2 {
		t.Fatalf("期望过滤后剩余 2 笔平仓单，实际得到 %d 笔", len(closed))
	}
	if closed[0].TradeID != "T3" || closed[1].TradeID != "T1" {
		t.Errorf("平仓单排序/过滤不符预期: %+v", closed)
	}
}

func TestShadowStateAndBreaker(t *testing.T) {
	dbPath := createTestDB(t)

	db, err := OpenReadOnly(dbPath)
	if err != nil {
		t.Fatalf("OpenReadOnly 失败: %v", err)
	}
	defer db.Close()

	// 断路器未触发
	tripped, _ := db.IsBreakerTripped()
	if tripped {
		t.Error("空表不应判定断路器触发")
	}

	writeConn, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("写连接失败: %v", err)
	}
	defer writeConn.Close()

	// 1. 测试 kill_switch_stopped (生产主键)
	_, _ = writeConn.Exec(`INSERT INTO shadow_state VALUES ('kill_switch_stopped', '1')`)
	_, _ = writeConn.Exec(`INSERT INTO shadow_state VALUES ('kill_switch_reason', 'emergency_halt_kill_switch')`)
	_, _ = writeConn.Exec(`INSERT INTO shadow_state VALUES ('alloc_BTC', '0.25')`)
	_, _ = writeConn.Exec(`INSERT INTO shadow_state VALUES ('alloc_ETH', '0.15')`)

	tripped, reason := db.IsBreakerTripped()
	if !tripped || reason != "emergency_halt_kill_switch" {
		t.Errorf("kill_switch_stopped 断路器判定异常: tripped=%v, reason=%s", tripped, reason)
	}

	// 2. 测试 breaker_tripped (兼容键)
	_, _ = writeConn.Exec(`UPDATE shadow_state SET value = '0' WHERE key = 'kill_switch_stopped'`)
	_, _ = writeConn.Exec(`INSERT INTO shadow_state VALUES ('breaker_tripped', '1')`)
	_, _ = writeConn.Exec(`INSERT INTO shadow_state VALUES ('breaker_reason', 'emergency_halt_breaker')`)

	tripped, reason = db.IsBreakerTripped()
	if !tripped || reason != "emergency_halt_breaker" {
		t.Errorf("breaker_tripped 兼容断路器判定异常: tripped=%v, reason=%s", tripped, reason)
	}

	fVal, ok := db.GetShadowFloat("alloc_BTC")
	if !ok || fVal != 0.25 {
		t.Errorf("GetShadowFloat 异常: val=%f, ok=%v", fVal, ok)
	}

	// 不存在的 key
	_, ok = db.GetShadowFloat("alloc_NON_EXISTENT")
	if ok {
		t.Error("不存在的 key 应该返回 ok=false")
	}

	keys, err := db.GetAllShadowKeys("alloc_")
	if err != nil || len(keys) != 2 {
		t.Errorf("GetAllShadowKeys 异常: keys=%v, err=%v", keys, err)
	}
}

func TestTableStats(t *testing.T) {
	dbPath := createTestDB(t)

	db, err := OpenReadOnly(dbPath)
	if err != nil {
		t.Fatalf("OpenReadOnly 失败: %v", err)
	}
	defer db.Close()

	stats := db.TableStats()
	if stats["position_snapshots"] != 0 {
		t.Errorf("期望 position_snapshots 行数为 0, 得到 %d", stats["position_snapshots"])
	}
	if stats["trades"] != 0 {
		t.Errorf("期望 trades 行数为 0, 得到 %d", stats["trades"])
	}
	// 不存在的表应为 -1
	if _, ok := stats["non_existent_table"]; ok {
		t.Error("不应包含未查询的表")
	}
}

func TestParseDBTime(t *testing.T) {
	cases := []struct {
		input    string
		hasError bool
		expected time.Time
	}{
		{
			input:    "2026-09-23T10:15:30Z",
			hasError: false,
			expected: time.Date(2026, 9, 23, 10, 15, 30, 0, time.UTC),
		},
		{
			input:    "2026-09-23 10:15:30",
			hasError: false,
			expected: time.Date(2026, 9, 23, 10, 15, 30, 0, time.UTC),
		},
		{
			input:    "invalid-time-format",
			hasError: true,
		},
	}

	for _, c := range cases {
		got, err := ParseDBTime(c.input)
		if c.hasError && err == nil {
			t.Errorf("ParseDBTime(%q) 预期错误但解析成功: %v", c.input, got)
		}
		if !c.hasError && err != nil {
			t.Errorf("ParseDBTime(%q) 预期成功但报错: %v", c.input, err)
		}
		if !c.hasError && !c.expected.Equal(got) {
			t.Errorf("ParseDBTime(%q) = %v, expected %v", c.input, got, c.expected)
		}
	}
}

func TestRiskAndPoolQueries(t *testing.T) {
	dbPath := createTestDB(t)

	conn, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("打开写连接失败: %v", err)
	}
	defer conn.Close()

	_, err = conn.Exec(`
		INSERT INTO shadow_state (key, value) VALUES
			('consecutive_losses', '2'),
			('peak_equity', '805.65'),
			('sl_alert_ARM', '1'),
			('sl_alert_BTC', '0'),
			('sl_px_ARM', '140.5'),
			('sl_pct_ARM', '0.02'),
			('sl_cloid_ARM', '0xabc123');

		INSERT INTO pool_symbols (symbol, config) VALUES
			('ARM', '{}'),
			('NBIS', '{}'),
			('BTC', '{}');
	`)
	if err != nil {
		t.Fatalf("插入测试数据失败: %v", err)
	}

	database, err := OpenReadOnly(dbPath)
	if err != nil {
		t.Fatalf("OpenReadOnly 失败: %v", err)
	}
	defer database.Close()

	// 1. consecutive_losses
	losses, ok := database.GetConsecutiveLosses()
	if !ok || losses != 2 {
		t.Errorf("GetConsecutiveLosses() = (%v, %v), expected (2, true)", losses, ok)
	}

	// 2. peak_equity
	peak, ok := database.GetPeakEquity()
	if !ok || peak != 805.65 {
		t.Errorf("GetPeakEquity() = (%v, %v), expected (805.65, true)", peak, ok)
	}

	// 3. active sl alerts
	alerts, err := database.GetActiveSlAlerts()
	if err != nil {
		t.Fatalf("GetActiveSlAlerts 失败: %v", err)
	}
	if len(alerts) != 1 || alerts[0].Symbol != "ARM" {
		t.Errorf("GetActiveSlAlerts() = %v, expected [ARM]", alerts)
	}

	// 4. sl settings
	slPx, slPct, cloid, has := database.GetSlSettings("ARM")
	if !has || slPx != 140.5 || slPct != 0.02 || cloid != "0xabc123" {
		t.Errorf("GetSlSettings(ARM) = (%v, %v, %v, %v), expected (140.5, 0.02, 0xabc123, true)", slPx, slPct, cloid, has)
	}

	// 5. pool symbols
	syms, err := database.GetActivePoolSymbols()
	if err != nil {
		t.Fatalf("GetActivePoolSymbols 失败: %v", err)
	}
	if len(syms) != 3 {
		t.Errorf("GetActivePoolSymbols() len = %d, expected 3", len(syms))
	}
}

