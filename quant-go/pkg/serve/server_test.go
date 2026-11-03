package serve

import (
	"database/sql"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	_ "modernc.org/sqlite"
	"xnlh/ops/pkg/config"
)

func createTestDB(t *testing.T) (string, string, string) {
	t.Helper()
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")
	alphaPath := filepath.Join(tmpDir, "alpha_os.db")
	universePath := filepath.Join(tmpDir, "universe.db")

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
	CREATE TABLE pool_symbols (symbol TEXT PRIMARY KEY, config TEXT, updated_at TEXT);
	`
	if _, err := conn.Exec(schema); err != nil {
		t.Fatalf("建表失败: %v", err)
	}

	now := time.Now().UTC().Format("2006-01-02 15:04:05")
	_, _ = conn.Exec("INSERT INTO equity VALUES (?, 800.0, 790.0, 1)", now)
	if _, err := conn.Exec("INSERT INTO pool_symbols VALUES ('BTC', ?, ?)", `{"weight":1,"session":"US"}`, now); err != nil {
		t.Fatal(err)
	}
	_, _ = conn.Exec("INSERT INTO trades VALUES ('2026-09-23 12:00:00', 'T1', 'ARM', 'LONG', 120.0, 125.0, '2026-09-23 11:00:00', '2026-09-23 12:00:00', 'take_profit', 5.0, 0.04, 0.1)")
	_, _ = conn.Exec("INSERT INTO position_snapshots VALUES ('NBIS', 5.0, 100.0, 105.0, ?)", now)
	_, _ = conn.Exec("INSERT INTO signals VALUES ('2026-09-23 12:00:00', 'BTC', 'LONG', 1.0, 'ACTIVE', 'breakout', 60000.0, 58000.0, 'dual_mode_1h', 0.8, 0.9)")
	_, _ = conn.Exec("INSERT INTO shadow_state VALUES ('kill_switch_stopped', '0')")
	_, _ = conn.Exec("INSERT INTO shadow_state VALUES ('peak_equity', '810.0')")

	_, _ = conn.Exec("INSERT INTO shadow_state VALUES ('consecutive_losses', '0')")
	_, _ = conn.Exec("INSERT INTO shadow_state VALUES ('day_start_equity', '810')")
	_, _ = conn.Exec("INSERT INTO shadow_state VALUES ('daily_anchor_day', ?)", time.Now().UTC().Format("2006-01-02"))

	// alpha_os.db
	alphaConn, err := sql.Open("sqlite", alphaPath)
	if err == nil {
		defer alphaConn.Close()
		_, _ = alphaConn.Exec(`CREATE TABLE ohlcv_1h (ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL);`)
		for i := 1; i <= 35; i++ {
			ts := fmt.Sprintf("2026-09-20 %02d:00:00", i%24)
			_, _ = alphaConn.Exec("INSERT INTO ohlcv_1h VALUES (?, 'BTC', 60000.0, 60500.0, 59800.0, 60200.0, 150.0)", ts)
		}
	}

	// universe.db
	univConn, err := sql.Open("sqlite", universePath)
	if err == nil {
		defer univConn.Close()
		_, _ = univConn.Exec(`CREATE TABLE universe_scores (symbol TEXT, score REAL);`)
		_, _ = univConn.Exec("INSERT INTO universe_scores VALUES ('BTC', 95.0)")
	}

	return dbPath, alphaPath, universePath
}

func TestServe_StaticAndIndex(t *testing.T) {
	dbPath, alphaPath, univPath := createTestDB(t)
	cfg := &config.Config{TradingDBPath: dbPath, AlphaOSDBPath: alphaPath, UniverseDBPath: univPath}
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
	dbPath, alphaPath, univPath := createTestDB(t)
	cfg := &config.Config{
		TradingDBPath:  dbPath,
		AlphaOSDBPath:  alphaPath,
		UniverseDBPath: univPath,
		AccountAddress: "0x123456",
	}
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
		"/api/price_history",
		"/api/market_radar",
		"/api/data_center",
		"/api/factors",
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
	dbPath, _, _ := createTestDB(t)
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
	dbPath, _, _ := createTestDB(t)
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

func TestServe_NewEndpointsData(t *testing.T) {
	dbPath, alphaPath, univPath := createTestDB(t)
	cfg := &config.Config{
		TradingDBPath:  dbPath,
		AlphaOSDBPath:  alphaPath,
		UniverseDBPath: univPath,
	}
	handler := BuildHandler(cfg, ServerOptions{NoAuth: true})

	// 1. price_history
	reqPH := httptest.NewRequest("GET", "/api/price_history", nil)
	recPH := httptest.NewRecorder()
	handler.ServeHTTP(recPH, reqPH)
	if recPH.Code != http.StatusOK {
		t.Fatalf("price_history 期望 200, 得到 %d", recPH.Code)
	}
	var ph map[string][]float64
	if err := json.Unmarshal(recPH.Body.Bytes(), &ph); err != nil {
		t.Fatalf("解析 price_history JSON 失败: %v", err)
	}
	if btcCloses, ok := ph["BTC"]; !ok || len(btcCloses) == 0 {
		t.Errorf("期望包含 BTC 价格历史, 得到: %v", ph)
	}

	// 2. market_radar
	reqMR := httptest.NewRequest("GET", "/api/market_radar", nil)
	recMR := httptest.NewRecorder()
	handler.ServeHTTP(recMR, reqMR)
	if recMR.Code != http.StatusOK {
		t.Fatalf("market_radar 期望 200, 得到 %d", recMR.Code)
	}
	var mr []MarketRadarItem
	if err := json.Unmarshal(recMR.Body.Bytes(), &mr); err != nil {
		t.Fatalf("解析 market_radar JSON 失败: %v", err)
	}
	if len(mr) == 0 {
		t.Errorf("期望 market_radar 非空")
	}

	// 3. data_center
	reqDC := httptest.NewRequest("GET", "/api/data_center", nil)
	recDC := httptest.NewRecorder()
	handler.ServeHTTP(recDC, reqDC)
	if recDC.Code != http.StatusOK {
		t.Fatalf("data_center 期望 200, 得到 %d", recDC.Code)
	}
	var dc []DBInfo
	if err := json.Unmarshal(recDC.Body.Bytes(), &dc); err != nil {
		t.Fatalf("解析 data_center JSON 失败: %v", err)
	}
	if len(dc) < 3 {
		t.Errorf("期望至少 3 个库信息, 得到 %d", len(dc))
	}

	// 4. factors
	reqFac := httptest.NewRequest("GET", "/api/factors", nil)
	recFac := httptest.NewRecorder()
	handler.ServeHTTP(recFac, reqFac)
	if recFac.Code != http.StatusOK {
		t.Fatalf("factors 期望 200, 得到 %d", recFac.Code)
	}
	var fac []FactorItem
	if err := json.Unmarshal(recFac.Body.Bytes(), &fac); err != nil {
		t.Fatalf("解析 factors JSON 失败: %v", err)
	}
	if len(fac) == 0 {
		t.Errorf("期望 factors 非空")
	}
	btcFound := false
	for _, f := range fac {
		if f.Symbol == "BTC" {
			btcFound = true
			if f.Signal != "LONG" {
				t.Errorf("BTC 信号期望 LONG, 得到: %s", f.Signal)
			}
		}
	}
	if !btcFound {
		t.Errorf("未找到 BTC factor 信号")
	}

	// 5. fast_poll
	reqFP := httptest.NewRequest("GET", "/api/fast_poll", nil)
	recFP := httptest.NewRecorder()
	handler.ServeHTTP(recFP, reqFP)
	if recFP.Code != http.StatusOK {
		t.Fatalf("fast_poll 期望 200, 得到 %d", recFP.Code)
	}
	var fp map[string]interface{}
	if err := json.Unmarshal(recFP.Body.Bytes(), &fp); err != nil {
		t.Fatalf("解析 fast_poll JSON 失败: %v", err)
	}
	if _, ok := fp["position_monitor"]; !ok {
		t.Errorf("fast_poll 缺失 position_monitor")
	}
	if _, ok := fp["factors"]; !ok {
		t.Errorf("fast_poll 缺失 factors")
	}
	if _, ok := fp["market_radar"]; !ok {
		t.Errorf("fast_poll 缺失 market_radar")
	}
}

func TestServe_HostSecurityGuard(t *testing.T) {
	dbPath, _, _ := createTestDB(t)
	cfg := &config.Config{TradingDBPath: dbPath}

	os.Unsetenv("DASHBOARD_USER")
	os.Unsetenv("DASHBOARD_PASS")

	// 1. 公网/非回环地址且未配置密码 -> 必须安全拦截 (fail-closed)
	err := RunServer(cfg, ServerOptions{
		Host:   "0.0.0.0",
		Port:   18080,
		NoAuth: false,
	})
	if err == nil || !strings.Contains(err.Error(), "安全拦截") {
		t.Errorf("期望安全拦截公网无密监听, 得到 err=%v", err)
	}
}

func TestServe_DynamicPoolAndSymbolCandidates(t *testing.T) {
	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")
	alphaPath := filepath.Join(tmpDir, "alpha_os.db")

	conn, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("创建 db 失败: %v", err)
	}
	defer conn.Close()

	_, _ = conn.Exec(`
		CREATE TABLE pool_symbols (symbol TEXT PRIMARY KEY, config TEXT, updated_at TEXT);
		INSERT INTO pool_symbols VALUES ('SAMSUNG', '{}', '2026-10-08 00:00:00');
	`)

	alphaConn, err := sql.Open("sqlite", alphaPath)
	if err != nil {
		t.Fatalf("创建 alpha db 失败: %v", err)
	}
	defer alphaConn.Close()

	_, _ = alphaConn.Exec(`
		CREATE TABLE ohlcv_1h (ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL);
		INSERT INTO ohlcv_1h VALUES ('2026-10-08 00:00:00', 'XYZ-SAMSUNG', 100.0, 105.0, 95.0, 102.0, 500.0);
	`)

	cfg := &config.Config{
		TradingDBPath: dbPath,
		AlphaOSDBPath: alphaPath,
	}
	h := NewAPIHandler(cfg)

	req := httptest.NewRequest("GET", "/api/price_history", nil)
	// 1. 测试动态池
	members, err := h.readPool(req.Context())
	if err != nil {
		t.Fatal(err)
	}
	syms := poolSymbols(members)
	if len(syms) != 1 || syms[0] != "SAMSUNG" {
		t.Errorf("getPoolSymbols() = %v, expected [SAMSUNG]", syms)
	}

	// 2. 测试 HandlePriceHistory 跨 XYZ- 前缀获取行情
	rec := httptest.NewRecorder()
	h.HandlePriceHistory(rec, req)
	if rec.Code != http.StatusOK {
		t.Errorf("HandlePriceHistory status = %d", rec.Code)
	}
	var res map[string][]float64
	if err := json.Unmarshal(rec.Body.Bytes(), &res); err != nil {
		t.Fatalf("反序列化 price_history 失败: %v", err)
	}
	closes, ok := res["SAMSUNG"]
	if !ok || len(closes) != 1 || closes[0] != 102.0 {
		t.Errorf("res[SAMSUNG] = %v, expected [102.0]", closes)
	}
}

func TestRiskUnavailableNeverFabricatesNormalCapital(t *testing.T) {
	for _, kind := range []string{"missing", "corrupt", "schema", "stale", "invalid", "zero"} {
		t.Run(kind, func(t *testing.T) {
			path, _, _ := createTestDB(t)
			switch kind {
			case "missing":
				path = filepath.Join(t.TempDir(), "missing.db")
			case "corrupt":
				if err := os.WriteFile(path, []byte("not sqlite"), 0600); err != nil {
					t.Fatal(err)
				}
			default:
				conn, err := sql.Open("sqlite", path)
				if err != nil {
					t.Fatal(err)
				}
				switch kind {
				case "schema":
					_, err = conn.Exec("DROP TABLE shadow_state")
				case "stale":
					_, err = conn.Exec("UPDATE equity SET ts='2026-01-01 00:00:00'")
				case "invalid":
					_, err = conn.Exec("UPDATE shadow_state SET value='oops' WHERE key='consecutive_losses'")
				case "zero":
					_, err = conn.Exec("UPDATE equity SET equity=0")
				}
				_ = conn.Close()
				if err != nil {
					t.Fatal(err)
				}
			}
			recorder := httptest.NewRecorder()
			h := NewAPIHandler(&config.Config{TradingDBPath: path})
			h.HandleRiskStatus(recorder, httptest.NewRequest("GET", "/api/risk_status", nil))
			var result map[string]interface{}
			if err := json.Unmarshal(recorder.Body.Bytes(), &result); err != nil {
				t.Fatal(err)
			}
			if kind == "zero" {
				if recorder.Code != 200 || result["current_equity"] != float64(0) || result["valid"] != true {
					t.Fatalf("%s", recorder.Body.String())
				}
			} else if recorder.Code != 503 || result["valid"] != false || result["is_stopped"] != nil || result["current_equity"] != nil {
				t.Fatalf("unavailable shown as normal: %d %s", recorder.Code, recorder.Body.String())
			}
			if kind == "missing" {
				if _, err := os.Stat(path); !os.IsNotExist(err) {
					t.Fatal("read created database")
				}
			}
		})
	}
}

func TestDashboardCompactPollAndSnapshotPairing(t *testing.T) {
	dbPath, alphaPath, universePath := createTestDB(t)
	handler := BuildHandler(&config.Config{TradingDBPath: dbPath, AlphaOSDBPath: alphaPath, UniverseDBPath: universePath}, ServerOptions{NoAuth: true})
	url := "/api/fast_poll?account=1"
	recorder := httptest.NewRecorder()
	handler.ServeHTTP(recorder, httptest.NewRequest("GET", url, nil))
	var payload map[string]json.RawMessage
	if err := json.Unmarshal(recorder.Body.Bytes(), &payload); err != nil {
		t.Fatal(err)
	}
	if recorder.Code != http.StatusOK || payload["position_monitor"] == nil || len(payload) != 2 {
		t.Fatalf("unexpected account-only response: %d %s", recorder.Code, recorder.Body)
	}
	writer, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatal(err)
	}
	defer writer.Close()
	old := time.Now().UTC().Add(-4 * time.Minute).Format("2006-01-02 15:04:05")
	if _, err := writer.Exec("UPDATE position_snapshots SET ts=?", old); err != nil {
		t.Fatal(err)
	}
	for _, route := range []string{url, "/api/position_monitor"} {
		recorder = httptest.NewRecorder()
		handler.ServeHTTP(recorder, httptest.NewRequest("GET", route, nil))
		if recorder.Code != http.StatusServiceUnavailable {
			t.Fatalf("unpaired snapshot accepted at %s: %d %s", route, recorder.Code, recorder.Body)
		}
	}
}

func TestDashboardProfitFactorAndLedgerFailure(t *testing.T) {
	dbPath, alphaPath, universePath := createTestDB(t)
	handler := BuildHandler(&config.Config{TradingDBPath: dbPath, AlphaOSDBPath: alphaPath, UniverseDBPath: universePath}, ServerOptions{NoAuth: true})
	writer, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatal(err)
	}
	defer writer.Close()
	if _, err := writer.Exec("UPDATE trades SET pnl=1; INSERT INTO trades(symbol, exit_price, pnl) VALUES ('ARM', 1, -0.004)"); err != nil {
		t.Fatal(err)
	}
	req := httptest.NewRequest("GET", "/api/trade_stats", nil)
	recorder := httptest.NewRecorder()
	handler.ServeHTTP(recorder, req)
	var payload map[string]any
	if err := json.Unmarshal(recorder.Body.Bytes(), &payload); err != nil {
		t.Fatal(err)
	}
	if recorder.Code != http.StatusOK || payload["profit_factor"] != float64(250) || payload["profit_factor_status"] != "finite" {
		t.Fatalf("incorrect profit factor: %d %s", recorder.Code, recorder.Body)
	}
	if _, err := writer.Exec("DROP TABLE trades"); err != nil {
		t.Fatal(err)
	}
	recorder = httptest.NewRecorder()
	handler.ServeHTTP(recorder, req)
	if recorder.Code != http.StatusServiceUnavailable {
		t.Fatalf("ledger failure reported as a valid total: %d %s", recorder.Code, recorder.Body)
	}
}

func TestDashboardPoolRoutesShareLedger(t *testing.T) {
	dbPath, alphaPath, _ := createTestDB(t)
	handler := BuildHandler(&config.Config{TradingDBPath: dbPath, AlphaOSDBPath: alphaPath}, ServerOptions{NoAuth: true})
	writer, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatal(err)
	}
	defer writer.Close()
	for _, symbol := range []string{"BTC", "XYZ:ROTATED"} {
		if _, err := writer.Exec("UPDATE pool_symbols SET symbol=?", symbol); err != nil {
			t.Fatal(err)
		}
		for _, endpoint := range []string{"/api/pool?details=0", "/api/price_history", "/api/factors", "/api/market_radar"} {
			rec := httptest.NewRecorder()
			handler.ServeHTTP(rec, httptest.NewRequest("GET", endpoint, nil))
			if rec.Code != 200 || !strings.Contains(rec.Body.String(), `"`+symbol+`"`) {
				t.Fatalf("%s for %s returned %d %s", endpoint, symbol, rec.Code, rec.Body.String())
			}
			if rec.Header().Get("Cache-Control") != "no-store" || rec.Header().Get("X-Content-Type-Options") != "nosniff" {
				t.Fatal(rec.Header())
			}
		}
	}
	if _, err := writer.Exec("DROP TABLE pool_symbols"); err != nil {
		t.Fatal(err)
	}
	for _, endpoint := range []string{"/api/pool", "/api/price_history", "/api/factors", "/api/market_radar"} {
		rec := httptest.NewRecorder()
		handler.ServeHTTP(rec, httptest.NewRequest("GET", endpoint, nil))
		if rec.Code != 503 || strings.Contains(rec.Body.String(), "BTC") {
			t.Fatalf("%s returned %d %s", endpoint, rec.Code, rec.Body.String())
		}
	}

	aggregate := httptest.NewRecorder()
	handler.ServeHTTP(aggregate, httptest.NewRequest("GET", "/api/fast_poll", nil))
	var response map[string]interface{}
	if err := json.Unmarshal(aggregate.Body.Bytes(), &response); err != nil {
		t.Fatal(err)
	}
	if aggregate.Code != 200 || response["market_status"] != "unavailable" ||
		response["position_monitor"] == nil || response["factors"] != nil || response["market_radar"] != nil {
		t.Fatalf("aggregate lost account or invented market data: %d %v", aggregate.Code, response)
	}

	t.Setenv("DASHBOARD_USER", "fixture")
	t.Setenv("DASHBOARD_PASS", "fixture")
	rec := httptest.NewRecorder()
	BuildHandler(&config.Config{TradingDBPath: dbPath}, ServerOptions{}).ServeHTTP(rec, httptest.NewRequest("GET", "/api/pool", nil))
	if rec.Code != 401 || rec.Header().Get("Cache-Control") != "no-store" {
		t.Fatalf("unauthenticated response: %d %s", rec.Code, rec.Header())
	}
}
