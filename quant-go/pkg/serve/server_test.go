package serve

import (
	"database/sql"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	_ "modernc.org/sqlite"
	"xnlh/ops/pkg/config"
)

func createTestDB(t *testing.T) string {
	t.Helper()
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")

	conn, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("创建测试数据库失败: %v", err)
	}
	defer conn.Close()

	schema := `
	CREATE TABLE equity (ts TEXT, equity REAL, capital REAL, positions INTEGER);
	CREATE TABLE trades (ts TEXT, trade_id TEXT, symbol TEXT, direction TEXT, entry_price REAL, exit_price REAL, entry_time TEXT, exit_time TEXT, exit_type TEXT, pnl REAL, pnl_pct REAL, fee_total REAL);
	CREATE TABLE position_snapshots (symbol TEXT, size REAL, entry_price REAL, mark_price REAL, ts TEXT);
	CREATE TABLE signals (ts TEXT, symbol TEXT, direction TEXT, strength REAL, status TEXT, reason TEXT, entry_price REAL, stop_loss_price REAL, alpha_name TEXT, score REAL, confidence REAL);
	CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);
	`
	if _, err := conn.Exec(schema); err != nil {
		t.Fatalf("建表失败: %v", err)
	}

	_, _ = conn.Exec("INSERT INTO equity VALUES ('2026-09-23 12:00:00', 800.0, 790.0, 1)")
	_, _ = conn.Exec("INSERT INTO trades VALUES ('2026-09-23 12:00:00', 'T1', 'ARM', 'LONG', 120.0, 125.0, '2026-09-23 11:00:00', '2026-09-23 12:00:00', 'take_profit', 5.0, 0.04, 0.1)")
	_, _ = conn.Exec("INSERT INTO position_snapshots VALUES ('NBIS', 5.0, 100.0, 105.0, '2026-09-23 12:00:00') VALUES ('__FLAT__', 0, 0, 0, '2026-09-23 12:00:00')")
	_, _ = conn.Exec("INSERT INTO shadow_state VALUES ('kill_switch_stopped', '0')")
	_, _ = conn.Exec("INSERT INTO shadow_state VALUES ('peak_equity', '810.0')")

	return dbPath
}

func TestServe_StaticAndIndex(t *testing.T) {
	dbPath := createTestDB(t)
	cfg := &config.Config{TradingDBPath: dbPath}
	handler := BuildHandler(cfg, ServerOptions{NoAuth: true})

	// 1. 测试根路径
	reqIndex := httptest.NewRequest("GET", "/", nil)
	recIndex := httptest.NewRecorder()
	handler.ServeHTTP(recIndex, reqIndex)

	if recIndex.Code != http.StatusOK {
		t.Errorf("GET / 期望 200, 得到 %d", recIndex.Code)
	}
	if !strings.Contains(recIndex.Body.String(), "XNLH") {
		t.Errorf("首页未包含 XNLH: %s", recIndex.Body.String()[:100])
	}

	// 2. 测试静态资源
	reqCSS := httptest.NewRequest("GET", "/static/css/panel.css", nil)
	recCSS := httptest.NewRecorder()
	handler.ServeHTTP(recCSS, reqCSS)
	if recCSS.Code != http.StatusOK {
		t.Errorf("GET /static/css/panel.css 期望 200, 得到 %d", recCSS.Code)
	}

	reqJS := httptest.NewRequest("GET", "/static/js/panel.js", nil)
	recJS := httptest.NewRecorder()
	handler.ServeHTTP(recJS, reqJS)
	if recJS.Code != http.StatusOK {
		t.Errorf("GET /static/js/panel.js 期望 200, 得到 %d", recJS.Code)
	}
}

func TestServe_APIs(t *testing.T) {
	dbPath := createTestDB(t)
	cfg := &config.Config{TradingDBPath: dbPath, AccountAddress: "0x123456"}
	handler := BuildHandler(cfg, ServerOptions{NoAuth: true})

	endpoints := []string{
		"/api/equity",
		"/api/trades",
		"/api/positions",
		"/api/signals",
		"/api/trade_stats",
		"/api/risk_status",
		"/api/engine_config",
		"/api/system_status",
		"/api/pool",
		"/api/position_monitor",
		"/api/fast_poll",
		"/api/decisions",
		"/api/orders",
		"/api/intents",
		"/api/data_status",
	}

	for _, ep := range endpoints {
		req := httptest.NewRequest("GET", ep, nil)
		rec := httptest.NewRecorder()
		handler.ServeHTTP(rec, req)

		if rec.Code != http.StatusOK {
			t.Errorf("GET %s 期望 200, 得到 %d", ep, rec.Code)
		}
		var parsed interface{}
		if err := json.Unmarshal(rec.Body.Bytes(), &parsed); err != nil {
			t.Errorf("GET %s 返回的不是有效 JSON: %v, raw: %s", ep, err, rec.Body.String())
		}
	}
}

func TestServe_BasicAuth(t *testing.T) {
	dbPath := createTestDB(t)
	cfg := &config.Config{TradingDBPath: dbPath}

	os.Setenv("DASHBOARD_USER", "admin")
	os.Setenv("DASHBOARD_PASS", "pass123")
	defer func() {
		os.Unsetenv("DASHBOARD_USER")
		os.Unsetenv("DASHBOARD_PASS")
	}()

	// 1. 启用 Auth 但未传凭证 -> 401
	handler := BuildHandler(cfg, ServerOptions{NoAuth: false})
	req := httptest.NewRequest("GET", "/api/risk_status", nil)
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, req)

	if rec.Code != http.StatusUnauthorized {
		t.Errorf("未授权请求期望 401, 得到 %d", rec.Code)
	}

	// 2. 传正确凭证 -> 200
	reqAuth := httptest.NewRequest("GET", "/api/risk_status", nil)
	reqAuth.SetBasicAuth("admin", "pass123")
	recAuth := httptest.NewRecorder()
	handler.ServeHTTP(recAuth, reqAuth)

	if recAuth.Code != http.StatusOK {
		t.Errorf("授权请求期望 200, 得到 %d", recAuth.Code)
	}

	// 3. NoAuth=true 覆盖 -> 200
	handlerNoAuth := BuildHandler(cfg, ServerOptions{NoAuth: true})
	reqNoAuth := httptest.NewRequest("GET", "/api/risk_status", nil)
	recNoAuth := httptest.NewRecorder()
	handlerNoAuth.ServeHTTP(recNoAuth, reqNoAuth)

	if recNoAuth.Code != http.StatusOK {
		t.Errorf("NoAuth 模式期望 200, 得到 %d", recNoAuth.Code)
	}
}

func TestServe_Gzip(t *testing.T) {
	dbPath := createTestDB(t)
	cfg := &config.Config{TradingDBPath: dbPath}
	handler := BuildHandler(cfg, ServerOptions{NoAuth: true})

	req := httptest.NewRequest("GET", "/static/js/panel.js", nil)
	req.Header.Set("Accept-Encoding", "gzip")
	rec := httptest.NewRecorder()
	handler.ServeHTTP(rec, req)

	if rec.Header().Get("Content-Encoding") != "gzip" {
		t.Errorf("期望 Content-Encoding: gzip, 得到: %s", rec.Header().Get("Content-Encoding"))
	}
}
