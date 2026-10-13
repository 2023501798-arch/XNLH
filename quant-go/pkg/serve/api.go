package serve

import (
	"database/sql"
	"encoding/json"
	"fmt"
	"math"
	"net/http"
	"os"
	"strconv"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/db"
	"xnlh/ops/pkg/hyperliquid"
)

// APIHandler 封装只读 API 处理器
type APIHandler struct {
	cfg *config.Config
}

// NewAPIHandler 创建 API 处理器
func NewAPIHandler(cfg *config.Config) *APIHandler {
	return &APIHandler{cfg: cfg}
}

func (h *APIHandler) openDB() (*db.DB, error) {
	return db.OpenReadOnly(h.cfg.TradingDBPath)
}

func openReadOnlyDB(dbPath string) (*sql.DB, error) {
	if dbPath == "" {
		return nil, fmt.Errorf("db path empty")
	}
	if _, err := os.Stat(dbPath); err != nil {
		return nil, err
	}
	dsn := fmt.Sprintf("file:%s?mode=ro", dbPath)
	conn, err := sql.Open("sqlite", dsn)
	if err != nil {
		return nil, err
	}
	conn.SetMaxOpenConns(3)
	conn.SetMaxIdleConns(1)
	return conn, nil
}

func (h *APIHandler) getPoolSymbols() []string {
	if database, err := h.openDB(); err == nil {
		defer database.Close()
		if syms, err := database.GetActivePoolSymbols(); err == nil && len(syms) > 0 {
			return syms
		}
	}
	return []string{"BTC", "ETH", "ARM", "NBIS", "SAMSUNG"}
}

func symbolQueryCandidates(sym string) []string {
	norm := hyperliquid.NormalizeSymbol(sym)
	candidates := []string{sym}
	if norm != sym {
		candidates = append(candidates, norm)
	}
	if !strings.HasPrefix(sym, "XYZ-") {
		candidates = append(candidates, "XYZ-"+sym)
		if norm != sym {
			candidates = append(candidates, "XYZ-"+norm)
		}
	} else {
		naked := strings.TrimPrefix(sym, "XYZ-")
		candidates = append(candidates, naked)
		normNaked := hyperliquid.NormalizeSymbol(naked)
		if normNaked != naked {
			candidates = append(candidates, normNaked)
		}
	}
	seen := make(map[string]bool)
	var list []string
	for _, c := range candidates {
		if !seen[c] {
			seen[c] = true
			list = append(list, c)
		}
	}
	return list
}

func (h *APIHandler) HandleIndex(w http.ResponseWriter, r *http.Request) {
	b, err := getTemplateBytes("terminal_v6.html")
	if err != nil {
		http.Error(w, "无法读取模板: "+err.Error(), http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	_, _ = w.Write(b)
}

func (h *APIHandler) HandleEquity(w http.ResponseWriter, r *http.Request) {
	database, err := h.openDB()
	if err != nil {
		writeJSON(w, http.StatusServiceUnavailable, map[string]interface{}{"valid": false, "error": "ledger unavailable"})
		return
	}
	defer database.Close()

	limitStr := r.URL.Query().Get("limit")
	limit := 2000
	if l, err := strconv.Atoi(limitStr); err == nil && l > 0 {
		if l > 2000 {
			l = 2000
		}
		limit = l
	}

	rows, err := database.RawConn().Query(
		"SELECT ts, equity, capital, positions FROM equity ORDER BY rowid DESC LIMIT ?",
		limit,
	)
	if err != nil {
		writeJSON(w, http.StatusServiceUnavailable, map[string]interface{}{"valid": false, "error": "ledger unavailable"})
		return
	}
	defer rows.Close()

	type eqPoint struct {
		Timestamp string  `json:"ts"`
		Equity    float64 `json:"equity"`
		Capital   float64 `json:"capital"`
		Positions int     `json:"positions"`
	}

	var list []eqPoint
	for rows.Next() {
		var p eqPoint
		if err := rows.Scan(&p.Timestamp, &p.Equity, &p.Capital, &p.Positions); err == nil {
			list = append(list, p)
		}
	}

	// 倒序翻转为升序 (左侧为最早时间点，符合 Chart 绘制需求)
	for i, j := 0, len(list)-1; i < j; i, j = i+1, j-1 {
		list[i], list[j] = list[j], list[i]
	}

	writeJSON(w, http.StatusOK, list)
}

func (h *APIHandler) HandleTrades(w http.ResponseWriter, r *http.Request) {
	database, err := h.openDB()
	if err != nil {
		writeJSON(w, http.StatusOK, []interface{}{})
		return
	}
	defer database.Close()

	trades, err := database.GetRecentTrades(100)
	if err != nil {
		writeJSON(w, http.StatusOK, []interface{}{})
		return
	}
	writeJSON(w, http.StatusOK, trades)
}

func validateSnapshot(database *db.DB) error {
	var latest sql.NullString
	if err := database.RawConn().QueryRow("SELECT MAX(ts) FROM position_snapshots").Scan(&latest); err != nil {
		return fmt.Errorf("position snapshot unavailable: %w", err)
	}
	ts, err := time.Parse("2006-01-02 15:04:05", latest.String)
	if !latest.Valid || err != nil || time.Since(ts) > 5*time.Minute || time.Until(ts) > 5*time.Second {
		return fmt.Errorf("position snapshot missing, stale or invalid")
	}
	return nil
}

func (h *APIHandler) HandlePositions(w http.ResponseWriter, r *http.Request) {
	database, err := h.openDB()
	if err != nil {
		writeJSON(w, http.StatusServiceUnavailable, map[string]interface{}{"valid": false, "error": "ledger unavailable"})
		return
	}
	defer database.Close()

	if err := validateSnapshot(database); err != nil {
		writeJSON(w, http.StatusServiceUnavailable, map[string]interface{}{"valid": false, "error": err.Error()})
		return
	}
	positions, err := database.GetLatestPositions()
	if err != nil {
		writeJSON(w, http.StatusServiceUnavailable, map[string]interface{}{"valid": false, "error": "ledger unavailable"})
		return
	}

	type posView struct {
		Symbol        string  `json:"symbol"`
		Side          string  `json:"side"`
		Size          float64 `json:"size"`
		Quantity      float64 `json:"quantity"`
		EntryPrice    float64 `json:"entry_price"`
		MarkPrice     float64 `json:"mark_price"`
		UnrealizedPnL float64 `json:"unrealized_pnl"`
		Timestamp     string  `json:"timestamp"`
	}

	var res []posView
	for _, p := range positions {
		unreal := 0.0
		if p.EntryPrice > 0 {
			if p.Side == "LONG" {
				unreal = (p.MarkPrice - p.EntryPrice) * p.Size
			} else {
				unreal = (p.EntryPrice - p.MarkPrice) * math.Abs(p.Size)
			}
		}
		res = append(res, posView{
			Symbol:        p.Symbol,
			Side:          p.Side,
			Size:          p.Size,
			Quantity:      math.Abs(p.Size),
			EntryPrice:    p.EntryPrice,
			MarkPrice:     p.MarkPrice,
			UnrealizedPnL: round2(unreal),
			Timestamp:     p.Timestamp,
		})
	}

	writeJSON(w, http.StatusOK, res)
}

func (h *APIHandler) HandleSignals(w http.ResponseWriter, r *http.Request) {
	database, err := h.openDB()
	if err != nil {
		writeJSON(w, http.StatusOK, []interface{}{})
		return
	}
	defer database.Close()

	rows, err := database.RawConn().Query(`
		SELECT ts, symbol, direction, strength, status, reason, entry_price, stop_loss_price
		FROM signals
		ORDER BY rowid DESC LIMIT 50`)
	if err != nil {
		writeJSON(w, http.StatusOK, []interface{}{})
		return
	}
	defer rows.Close()

	type sigView struct {
		TS        string          `json:"ts"`
		Symbol    string          `json:"symbol"`
		Direction string          `json:"direction"`
		Strength  sql.NullFloat64 `json:"strength"`
		Status    string          `json:"status"`
		Reason    string          `json:"reason"`
		EntryPx   sql.NullFloat64 `json:"entry_price"`
		StopLoss  sql.NullFloat64 `json:"stop_loss_price"`
	}

	var list []map[string]interface{}
	for rows.Next() {
		var s sigView
		if err := rows.Scan(&s.TS, &s.Symbol, &s.Direction, &s.Strength, &s.Status, &s.Reason, &s.EntryPx, &s.StopLoss); err == nil {
			item := map[string]interface{}{
				"ts":        s.TS,
				"symbol":    s.Symbol,
				"direction": s.Direction,
				"status":    s.Status,
				"reason":    s.Reason,
			}
			if s.Strength.Valid {
				item["strength"] = s.Strength.Float64
			}
			if s.EntryPx.Valid {
				item["entry_price"] = s.EntryPx.Float64
			}
			if s.StopLoss.Valid {
				item["stop_loss_price"] = s.StopLoss.Float64
			}
			list = append(list, item)
		}
	}

	writeJSON(w, http.StatusOK, list)
}

func (h *APIHandler) HandleTradeStats(w http.ResponseWriter, r *http.Request) {
	database, err := h.openDB()
	if err != nil {
		writeJSON(w, http.StatusOK, map[string]interface{}{
			"total_trades": 0, "wins": 0, "losses": 0, "realized_pnl": 0.0,
		})
		return
	}
	defer database.Close()

	var (
		total, wins, losses          int
		realizedPnL, avgWin, avgLoss float64
	)

	row := database.RawConn().QueryRow(`
		SELECT
			COUNT(*),
			SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END),
			SUM(CASE WHEN pnl <= 0 THEN 1 ELSE 0 END),
			COALESCE(SUM(pnl), 0),
			COALESCE(AVG(CASE WHEN pnl > 0 THEN pnl END), 0),
			COALESCE(AVG(CASE WHEN pnl <= 0 THEN pnl END), 0)
		FROM trades
		WHERE exit_price IS NOT NULL AND pnl IS NOT NULL
	`)
	_ = row.Scan(&total, &wins, &losses, &realizedPnL, &avgWin, &avgLoss)

	var todayPnL float64
	todayStr := time.Now().UTC().Format("2006-01-02")
	rowToday := database.RawConn().QueryRow(`
		SELECT COALESCE(SUM(pnl), 0)
		FROM trades
		WHERE exit_price IS NOT NULL AND pnl IS NOT NULL
		  AND (exit_time LIKE ? OR exit_time LIKE ?)
	`, todayStr+"T%", todayStr+" %")
	_ = rowToday.Scan(&todayPnL)

	writeJSON(w, http.StatusOK, map[string]interface{}{
		"total_trades": total,
		"wins":         wins,
		"losses":       losses,
		"realized_pnl": round2(realizedPnL),
		"today_pnl":    round2(todayPnL),
		"avg_win":      round2(avgWin),
		"avg_loss":     round2(avgLoss),
		"since_date":   "08-15",
	})
}

func (h *APIHandler) HandleRiskStatus(w http.ResponseWriter, r *http.Request) {
	unavailable := func(reason string) {
		writeJSON(w, http.StatusServiceUnavailable, map[string]interface{}{
			"valid": false, "status": "unavailable", "error": reason,
			"is_stopped": nil, "current_equity": nil, "peak_equity": nil,
		})
	}
	database, err := h.openDB()
	if err != nil {
		unavailable(err.Error())
		return
	}
	defer database.Close()
	eq, err := database.GetLatestEquity()
	if err != nil || eq == nil {
		unavailable("latest equity unavailable")
		return
	}
	ts, err := time.Parse("2006-01-02 15:04:05", eq.Timestamp)
	if err != nil || time.Since(ts) > 90*time.Second || time.Until(ts) > 5*time.Second ||
		math.IsNaN(eq.Equity) || math.IsInf(eq.Equity, 0) || eq.Equity < 0 {
		unavailable("latest equity stale or invalid")
		return
	}
	stopped, ok := database.GetShadowStateKey("kill_switch_stopped")
	if !ok || (stopped != "0" && stopped != "1") {
		unavailable("breaker stopped state missing or invalid")
		return
	}
	peak, ok := database.GetShadowFloat("peak_equity")
	if !ok || math.IsNaN(peak) || math.IsInf(peak, 0) || peak < 0 {
		unavailable("peak equity missing or invalid")
		return
	}
	rawLosses, ok := database.GetShadowStateKey("consecutive_losses")
	losses, err := strconv.Atoi(rawLosses)
	if !ok || err != nil || losses < 0 {
		unavailable("loss count missing or invalid")
		return
	}
	anchor, ok := database.GetShadowFloat("day_start_equity")
	day, hasDay := database.GetShadowStateKey("daily_anchor_day")
	if !ok || !hasDay || day != time.Now().UTC().Format("2006-01-02") ||
		math.IsNaN(anchor) || math.IsInf(anchor, 0) || anchor < 0 {
		unavailable("daily loss anchor missing, stale or invalid")
		return
	}
	reason, _ := database.GetShadowStateKey("kill_switch_reason")
	dd, daily := 0.0, 0.0
	if peak > 0 {
		dd = math.Max(0, (peak-eq.Equity)/peak*100)
	}
	if anchor > 0 {
		daily = math.Max(0, (anchor-eq.Equity)/anchor*100)
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"valid": true, "status": "available", "asof": eq.Timestamp,
		"is_stopped": stopped == "1", "stop_reason": reason,
		"peak_equity": peak, "current_equity": eq.Equity,
		"drawdown_pct": round2(dd), "max_drawdown_pct": 10.0,
		"consecutive_losses": losses, "max_consecutive_losses": 6,
		"daily_loss_pct": round2(daily), "max_daily_loss_pct": 5.0,
		"recent_cb_events": []interface{}{},
	})
}

func (h *APIHandler) HandleEngineConfig(w http.ResponseWriter, r *http.Request) {
	account := h.cfg.AccountAddress
	if account == "" {
		account = "0x0000000000000000000000000000000000000000"
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"version":         "BREAKOUT_V20",
		"factor":          "dual_mode_1h",
		"symbols":         []string{"BTC", "ETH", "ARM", "NBIS", "SAMSUNG"},
		"leverage":        2.0,
		"max_positions":   5,
		"exchange":        "Hyperliquid L1",
		"account_address": account,
		"factor_params": map[string]interface{}{
			"hold_hours":     3,
			"wick_threshold": 0.35,
			"body_threshold": 0.40,
			"enable_sweep":   true,
		},
		"risk_params": map[string]interface{}{
			"fixed_sl":      0.03,
			"trailing_sl":   0.015,
			"be_threshold":  0.015,
			"be_buffer":     0.002,
			"take_profit":   0.08,
			"max_positions": 5,
		},
	})
}

func (h *APIHandler) HandleSystemStatus(w http.ResponseWriter, r *http.Request) {
	status := CollectSystemStatus()
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"cpu":       status.CPUPercent,
		"mem":       status.MemPercent,
		"disk_pct":  status.DiskPercent,
		"us_market": status.USMarket,
		"services":  status.Services,
	})
}

func (h *APIHandler) HandlePool(w http.ResponseWriter, r *http.Request) {
	pool := []map[string]interface{}{
		{"symbol": "BTC", "weight": 0.20, "session": "US"},
		{"symbol": "ETH", "weight": 0.20, "session": "US"},
		{"symbol": "ARM", "weight": 0.20, "session": "US"},
		{"symbol": "NBIS", "weight": 0.20, "session": "US"},
		{"symbol": "SAMSUNG", "weight": 0.20, "session": "KR"},
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"timestamp": time.Now().UTC().Format("2006-01-02 15:04 UTC"),
		"pool":      pool,
		"rotation": map[string]interface{}{
			"interval_days": 14,
			"cron":          "周二 12:15 UTC 轮换调度",
		},
	})
}

func (h *APIHandler) getPositionMonitorData(database *db.DB) map[string]interface{} {
	unavailable := func(reason string) map[string]interface{} {
		return map[string]interface{}{"valid": false, "status": "unavailable", "error": reason,
			"equity": nil, "position_count": nil, "base_capital": nil}
	}
	if database == nil {
		return unavailable("database unavailable")
	}
	eq, err := database.GetLatestEquity()
	if err != nil || eq == nil {
		return unavailable("latest equity unavailable")
	}
	ts, err := time.Parse("2006-01-02 15:04:05", eq.Timestamp)
	if err != nil || time.Since(ts) > 90*time.Second || time.Until(ts) > 5*time.Second ||
		math.IsNaN(eq.Equity) || math.IsInf(eq.Equity, 0) || eq.Equity < 0 {
		return unavailable("latest equity stale or invalid")
	}
	if err := validateSnapshot(database); err != nil {
		return unavailable(err.Error())
	}
	positions, err := database.GetLatestPositions()
	if err != nil {
		return unavailable(err.Error())
	}
	baseCapital, currEquity := eq.Capital, eq.Equity
	details := make(map[string]map[string]interface{})
	var posViews []map[string]interface{}
	prices := make(map[string]map[string]interface{})
	totalVal := 0.0
	totalPnL := 0.0
	posCount := 0
	nowUTC := time.Now().UTC()

	for _, p := range positions {
		if p.Symbol == "" || p.Symbol == "__FLAT__" || p.Size == 0 {
			continue
		}
		posCount++
		qty := math.Abs(p.Size)
		side := strings.ToLower(p.Side)
		curPx := p.MarkPrice
		if curPx <= 0 {
			curPx = p.EntryPrice
		}
		entryVal := round2(p.EntryPrice * qty)
		curVal := round2(curPx * qty)

		pnl := 0.0
		pnlPct := 0.0
		if p.EntryPrice > 0 {
			if side == "long" {
				pnl = (curPx - p.EntryPrice) * qty
				pnlPct = (curPx/p.EntryPrice - 1.0) * 100.0
			} else {
				pnl = (p.EntryPrice - curPx) * qty
				pnlPct = (1.0 - curPx/p.EntryPrice) * 100.0
			}
		}

		holdStr := "--"
		if p.Timestamp != "" {
			if t, err := time.Parse("2006-01-02 15:04:05", p.Timestamp); err == nil {
				dur := nowUTC.Sub(t)
				if dur > 0 {
					hours := int(dur.Hours())
					mins := int(dur.Minutes()) % 60
					holdStr = fmt.Sprintf("%dh %dm", hours, mins)
				}
			}
		}

		slPx := 0.0
		if val, ok := database.GetShadowFloat("sl_px_" + p.Symbol); ok {
			slPx = val
		}
		tpPx := 0.0
		if val, ok := database.GetShadowFloat("tp_px_" + p.Symbol); ok {
			tpPx = val
		}

		det := map[string]interface{}{
			"side":          side,
			"quantity":      qty,
			"entry_price":   p.EntryPrice,
			"current_price": curPx,
			"entry_value":   entryVal,
			"current_value": curVal,
			"pnl":           round2(pnl),
			"pnl_pct":       round2(pnlPct),
			"entry_time":    p.Timestamp,
			"hold_str":      holdStr,
			"tp_price":      tpPx,
			"sl_price":      slPx,
		}
		details[p.Symbol] = det

		posViews = append(posViews, map[string]interface{}{
			"symbol":         p.Symbol,
			"side":           p.Side,
			"size":           p.Size,
			"quantity":       qty,
			"entry_price":    p.EntryPrice,
			"mark_price":     curPx,
			"stop_loss_px":   slPx,
			"take_profit_px": tpPx,
			"timestamp":      p.Timestamp,
			"unrealized_pnl": round2(pnl),
		})

		prices[p.Symbol] = map[string]interface{}{
			"last":       curPx,
			"change_24h": 0.0,
		}

		totalVal += curVal
		totalPnL += pnl
	}

	return map[string]interface{}{
		"valid":          true,
		"position_count": posCount,
		"base_capital":   baseCapital,
		"total_pnl":      round2(totalPnL),
		"total_value":    round2(totalVal),
		"equity":         round2(currEquity),
		"details":        details,
		"positions":      posViews,
		"prices":         prices,
	}
}

func (h *APIHandler) HandlePositionMonitor(w http.ResponseWriter, r *http.Request) {
	database, err := h.openDB()
	if err != nil {
		writeJSON(w, http.StatusServiceUnavailable, map[string]interface{}{"valid": false, "error": "ledger unavailable"})
		return
	}
	defer database.Close()

	pmData := h.getPositionMonitorData(database)
	if pmData["valid"] != true {
		writeJSON(w, http.StatusServiceUnavailable, pmData)
		return
	}
	writeJSON(w, http.StatusOK, pmData)
}

func (h *APIHandler) HandleFastPoll(w http.ResponseWriter, r *http.Request) {
	database, err := h.openDB()
	if err != nil {
		writeJSON(w, http.StatusServiceUnavailable, map[string]interface{}{"valid": false, "error": "ledger unavailable"})
		return
	}
	defer database.Close()

	pmData := h.getPositionMonitorData(database)
	if pmData["valid"] != true {
		writeJSON(w, http.StatusServiceUnavailable, pmData)
		return
	}

	sigRows, _ := database.RawConn().Query(`
		SELECT ts, symbol, direction, strength, status, reason, entry_price, stop_loss_price
		FROM signals
		ORDER BY rowid DESC LIMIT 20`)
	var sigList []map[string]interface{}
	if sigRows != nil {
		for sigRows.Next() {
			var ts, sym, dir, status, reason string
			var strength, entryPx, stopLoss sql.NullFloat64
			if err := sigRows.Scan(&ts, &sym, &dir, &strength, &status, &reason, &entryPx, &stopLoss); err == nil {
				item := map[string]interface{}{
					"ts":        ts,
					"symbol":    sym,
					"direction": dir,
					"status":    status,
					"reason":    reason,
				}
				if strength.Valid {
					item["strength"] = strength.Float64
				}
				if entryPx.Valid {
					item["entry_price"] = entryPx.Float64
				}
				if stopLoss.Valid {
					item["stop_loss_price"] = stopLoss.Float64
				}
				sigList = append(sigList, item)
			}
		}
		sigRows.Close()
	}
	if sigList == nil {
		sigList = []map[string]interface{}{}
	}

	factors := h.getFactorsData(database)
	radar := h.getMarketRadarData()

	writeJSON(w, http.StatusOK, map[string]interface{}{
		"position_monitor": pmData,
		"signals":          sigList,
		"factors":          factors,
		"market_radar":     radar,
		"timestamp":        time.Now().UTC().Format("2006-01-02 15:04 UTC"),
	})
}

func (h *APIHandler) HandleDecisions(w http.ResponseWriter, r *http.Request) {
	database, err := h.openDB()
	if err != nil {
		writeJSON(w, http.StatusOK, []interface{}{})
		return
	}
	defer database.Close()

	rows, err := database.RawConn().Query(`
		SELECT ts, alpha_name AS alpha, score, status AS regime, status AS risk, symbol AS portfolio, reason, confidence, direction AS mode
		FROM signals
		ORDER BY rowid DESC LIMIT 50`)
	if err != nil {
		writeJSON(w, http.StatusOK, []interface{}{})
		return
	}
	defer rows.Close()

	var list []map[string]interface{}
	for rows.Next() {
		var ts, alpha, regime, risk, port, reason, mode string
		var score, conf sql.NullFloat64
		if err := rows.Scan(&ts, &alpha, &score, &regime, &risk, &port, &reason, &conf, &mode); err == nil {
			list = append(list, map[string]interface{}{
				"ts":         ts,
				"alpha":      alpha,
				"score":      score.Float64,
				"regime":     regime,
				"risk":       risk,
				"portfolio":  port,
				"reason":     reason,
				"confidence": conf.Float64,
				"mode":       mode,
			})
		}
	}
	writeJSON(w, http.StatusOK, list)
}

func (h *APIHandler) HandleOrders(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, []interface{}{})
}

func (h *APIHandler) HandleIntents(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, []interface{}{})
}

func (h *APIHandler) HandleDataStatus(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"ohlcv_freshness": "OK",
		"status":          "HEALTHY",
	})
}

func writeJSON(w http.ResponseWriter, code int, data interface{}) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(data)
}

func (h *APIHandler) HandlePriceHistory(w http.ResponseWriter, r *http.Request) {
	symbols := h.getPoolSymbols()
	results := make(map[string][]float64)
	for _, sym := range symbols {
		results[sym] = []float64{}
	}

	conn, err := openReadOnlyDB(h.cfg.AlphaOSDBPath)
	if err != nil {
		writeJSON(w, http.StatusOK, results)
		return
	}
	defer conn.Close()

	for _, sym := range symbols {
		var closes []float64
		for _, cand := range symbolQueryCandidates(sym) {
			rows, err := conn.Query("SELECT close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 48", cand)
			if err != nil {
				continue
			}
			var cur []float64
			for rows.Next() {
				var c sql.NullFloat64
				if err := rows.Scan(&c); err == nil && c.Valid {
					cur = append(cur, c.Float64)
				}
			}
			rows.Close()
			if len(cur) > 0 {
				closes = cur
				break
			}
		}

		for i, j := 0, len(closes)-1; i < j; i, j = i+1, j-1 {
			closes[i], closes[j] = closes[j], closes[i]
		}
		results[sym] = closes
	}

	writeJSON(w, http.StatusOK, results)
}

type MarketRadarItem struct {
	Symbol      string  `json:"symbol"`
	Price       float64 `json:"price"`
	Ret1h       float64 `json:"ret_1h"`
	Ret24h      float64 `json:"ret_24h"`
	VolSurge    float64 `json:"vol_surge"`
	MarketState string  `json:"market_state"`
	Badge       string  `json:"badge"`
	LastUpdate  string  `json:"last_update"`
}

func (h *APIHandler) getMarketRadarData() []MarketRadarItem {
	symbols := h.getPoolSymbols()
	var radar []MarketRadarItem

	conn, err := openReadOnlyDB(h.cfg.AlphaOSDBPath)
	if err != nil {
		for _, sym := range symbols {
			radar = append(radar, MarketRadarItem{
				Symbol:      sym,
				Price:       0,
				Ret1h:       0,
				Ret24h:      0,
				VolSurge:    1.0,
				MarketState: "⚖️ 正常技术震荡",
				Badge:       "neutral",
				LastUpdate:  "--",
			})
		}
		return radar
	}
	defer conn.Close()

	nowUTC := time.Now().UTC()
	current1HStart := time.Date(nowUTC.Year(), nowUTC.Month(), nowUTC.Day(), nowUTC.Hour(), 0, 0, 0, time.UTC).Format("2006-01-02 15:04:05")

	for _, sym := range symbols {
		type bar struct {
			ts  string
			c   float64
			vol float64
		}
		var bars []bar

		for _, cand := range symbolQueryCandidates(sym) {
			rows, err := conn.Query("SELECT ts, close, volume FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 30", cand)
			if err != nil {
				continue
			}
			var curBars []bar
			for rows.Next() {
				var ts string
				var c, vol sql.NullFloat64
				if err := rows.Scan(&ts, &c, &vol); err == nil && c.Valid {
					if ts < current1HStart {
						curBars = append(curBars, bar{ts: ts, c: c.Float64, vol: vol.Float64})
					}
				}
			}
			rows.Close()
			if len(curBars) > 0 {
				bars = curBars
				break
			}
		}

		if len(bars) == 0 {
			radar = append(radar, MarketRadarItem{
				Symbol:      sym,
				Price:       0,
				Ret1h:       0,
				Ret24h:      0,
				VolSurge:    1.0,
				MarketState: "⚖️ 正常技术震荡",
				Badge:       "neutral",
				LastUpdate:  "--",
			})
			continue
		}

		for i, j := 0, len(bars)-1; i < j; i, j = i+1, j-1 {
			bars[i], bars[j] = bars[j], bars[i]
		}

		n := len(bars)
		currP := bars[n-1].c
		currVol := bars[n-1].vol

		ret1h := 0.0
		if n >= 2 && bars[n-2].c > 0 {
			ret1h = (currP/bars[n-2].c - 1.0) * 100.0
		}

		ret24h := 0.0
		if n >= 25 && bars[n-25].c > 0 {
			ret24h = (currP/bars[n-25].c - 1.0) * 100.0
		}

		volSum := 0.0
		volCount := 0
		startIdx := n - 24
		if startIdx < 0 {
			startIdx = 0
		}
		for i := startIdx; i < n; i++ {
			volSum += bars[i].vol
			volCount++
		}
		volMA24 := 0.0
		if volCount > 0 {
			volMA24 = volSum / float64(volCount)
		}

		volSurge := 1.0
		if volMA24 > 0 {
			volSurge = round2(currVol / volMA24)
		}

		ema20 := bars[0].c
		alpha := 2.0 / (20.0 + 1.0)
		for i := 1; i < n; i++ {
			ema20 = alpha*bars[i].c + (1.0-alpha)*ema20
		}

		state := "⚖️ 正常技术震荡"
		badge := "neutral"
		if currP > ema20 && volSurge >= 1.8 {
			state = "🚀 放量主升突破"
			badge = "bull"
		} else if currP < ema20 && volSurge >= 1.8 {
			state = "📉 放量破位下杀"
			badge = "bear"
		} else if volSurge < 0.8 {
			state = "💤 缩量窄幅横盘"
			badge = "chop"
		}

		radar = append(radar, MarketRadarItem{
			Symbol:      sym,
			Price:       currP,
			Ret1h:       round2(ret1h),
			Ret24h:      round2(ret24h),
			VolSurge:    volSurge,
			MarketState: state,
			Badge:       badge,
			LastUpdate:  bars[n-1].ts,
		})
	}

	return radar
}

func (h *APIHandler) HandleMarketRadar(w http.ResponseWriter, r *http.Request) {
	radar := h.getMarketRadarData()
	writeJSON(w, http.StatusOK, radar)
}

type TableInfo struct {
	Name string `json:"name"`
	Rows int    `json:"rows"`
}

type DBInfo struct {
	Name   string      `json:"name"`
	SizeMB float64     `json:"size_mb"`
	Tables []TableInfo `json:"tables"`
}

func (h *APIHandler) HandleDataCenter(w http.ResponseWriter, r *http.Request) {
	targets := []struct {
		name string
		path string
	}{
		{"trading_log", h.cfg.TradingDBPath},
		{"alpha_os", h.cfg.AlphaOSDBPath},
		{"universe", h.cfg.UniverseDBPath},
	}

	var dbs []DBInfo
	for _, t := range targets {
		if t.path == "" {
			continue
		}
		fi, err := os.Stat(t.path)
		if err != nil {
			continue
		}
		sizeMB := round2(float64(fi.Size()) / 1024.0 / 1024.0)
		tables := []TableInfo{}

		conn, err := openReadOnlyDB(t.path)
		if err == nil {
			rows, err := conn.Query("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
			if err == nil {
				var tableNames []string
				for rows.Next() {
					var tname string
					if err := rows.Scan(&tname); err == nil {
						tableNames = append(tableNames, tname)
					}
				}
				rows.Close()

				for _, tn := range tableNames {
					var count int
					_ = conn.QueryRow(fmt.Sprintf("SELECT COUNT(*) FROM \"%s\"", tn)).Scan(&count)
					tables = append(tables, TableInfo{Name: tn, Rows: count})
				}
			}
			conn.Close()
		}

		dbs = append(dbs, DBInfo{
			Name:   t.name,
			SizeMB: sizeMB,
			Tables: tables,
		})
	}

	writeJSON(w, http.StatusOK, dbs)
}

type FactorItem struct {
	Symbol  string  `json:"symbol"`
	Signal  string  `json:"signal"`
	SLPrice float64 `json:"sl_price"`
	Bar     string  `json:"bar"`
	Factor  string  `json:"factor"`
}

func (h *APIHandler) getFactorsData(database *db.DB) []FactorItem {
	symbols := h.getPoolSymbols()
	var factors []FactorItem

	signalMap := make(map[string]FactorItem)
	if database != nil {
		rows, err := database.RawConn().Query(`
			SELECT symbol, direction, stop_loss_price, ts
			FROM signals
			WHERE rowid IN (SELECT MAX(rowid) FROM signals GROUP BY symbol)
		`)
		if err == nil {
			defer rows.Close()
			for rows.Next() {
				var sym, dir, ts string
				var sl sql.NullFloat64
				if err := rows.Scan(&sym, &dir, &sl, &ts); err == nil {
					sig := "FLAT"
					if dir == "LONG" || dir == "1" {
						sig = "LONG"
					} else if dir == "SHORT" || dir == "-1" {
						sig = "SHORT"
					}
					slVal := 0.0
					if sl.Valid {
						slVal = round4(sl.Float64)
					}
					barStr := ts
					if len(barStr) > 16 {
						barStr = barStr[:16]
					}
					signalMap[sym] = FactorItem{
						Symbol:  sym,
						Signal:  sig,
						SLPrice: slVal,
						Bar:     barStr,
						Factor:  "dual_mode_1h",
					}
				}
			}
		}
	}

	for _, sym := range symbols {
		if item, ok := signalMap[sym]; ok {
			factors = append(factors, item)
		} else {
			factors = append(factors, FactorItem{
				Symbol:  sym,
				Signal:  "FLAT",
				SLPrice: 0.0,
				Bar:     "--",
				Factor:  "dual_mode_1h",
			})
		}
	}

	return factors
}

func (h *APIHandler) HandleFactors(w http.ResponseWriter, r *http.Request) {
	database, _ := h.openDB()
	if database != nil {
		defer database.Close()
	}
	factors := h.getFactorsData(database)
	writeJSON(w, http.StatusOK, factors)
}
