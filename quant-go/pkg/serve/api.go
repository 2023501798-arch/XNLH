package serve

import (
	"context"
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

type poolMember struct {
	Symbol    string   `json:"symbol"`
	Weight    *float64 `json:"weight"`
	WeightPct *float64 `json:"weight_pct"`
	Session   string   `json:"session,omitempty"`
	BridgedAt string   `json:"bridged_at"`
}

func readPool(ctx context.Context, database *db.DB) ([]poolMember, error) {
	rows, err := database.RawConn().QueryContext(ctx, "SELECT symbol, config, updated_at FROM pool_symbols ORDER BY symbol")
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	members := []poolMember{}
	for rows.Next() {
		var member poolMember
		var raw string
		if err := rows.Scan(&member.Symbol, &raw, &member.BridgedAt); err != nil {
			return nil, err
		}
		var config struct {
			Weight  *float64 `json:"weight"`
			Session string   `json:"session"`
		}
		if member.Symbol == "" || strings.TrimSpace(member.Symbol) != member.Symbol || json.Unmarshal([]byte(raw), &config) != nil {
			return nil, fmt.Errorf("invalid pool member")
		}
		if config.Weight != nil && *config.Weight >= 0 && *config.Weight <= 1 {
			pct := math.RoundToEven(*config.Weight * 100)
			member.Weight, member.WeightPct = config.Weight, &pct
		}
		if config.Session == "US" || config.Session == "KR" {
			member.Session = config.Session
		}
		members = append(members, member)
	}
	return members, rows.Err()
}

func poolSymbols(members []poolMember) []string {
	symbols := make([]string, 0, len(members))
	for _, member := range members {
		symbols = append(symbols, member.Symbol)
	}
	return symbols
}

func (h *APIHandler) readPool(ctx context.Context) ([]poolMember, error) {
	database, err := h.openDB()
	if err != nil {
		return nil, err
	}
	defer database.Close()
	return readPool(ctx, database)
}

func writePoolUnavailable(w http.ResponseWriter) {
	writeJSON(w, http.StatusServiceUnavailable, map[string]interface{}{"valid": false, "error": "pool unavailable"})
}

func symbolQueryCandidates(sym string) []string {
	return hyperliquid.SymbolCandidates(sym)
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

type dashboardPositionReader interface {
	Query(string, ...any) (*sql.Rows, error)
}

func readDashboardPositions(reader dashboardPositionReader, expectedTS string) ([]db.PositionSnapshot, error) {
	rows, err := reader.Query("SELECT ts, symbol, size, entry_price, mark_price FROM position_snapshots WHERE ts = (SELECT MAX(ts) FROM position_snapshots)")
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	var positions []db.PositionSnapshot
	seen := map[string]bool{}
	for rows.Next() {
		var pos db.PositionSnapshot
		if err := rows.Scan(&pos.Timestamp, &pos.Symbol, &pos.Size, &pos.EntryPrice, &pos.MarkPrice); err != nil {
			return nil, err
		}
		ts, err := time.Parse("2006-01-02 15:04:05", pos.Timestamp)
		if err != nil || time.Since(ts) > 5*time.Minute || time.Until(ts) > 5*time.Second {
			return nil, fmt.Errorf("position snapshot stale or invalid")
		}
		if expectedTS != "" && pos.Timestamp != expectedTS {
			return nil, fmt.Errorf("equity and position snapshot timestamps differ")
		}
		if pos.Symbol == "" || seen[pos.Symbol] {
			return nil, fmt.Errorf("invalid or duplicate position identity")
		}
		seen[pos.Symbol] = true
		if !finiteNumber(pos.Size) || !finiteNumber(pos.EntryPrice) || !finiteNumber(pos.MarkPrice) {
			return nil, fmt.Errorf("position snapshot contains invalid numbers")
		}
		if pos.Symbol == "__FLAT__" && pos.Size != 0 {
			return nil, fmt.Errorf("flat sentinel contains a position")
		}
		if math.Abs(pos.Size) <= 1e-8 {
			continue
		}
		if pos.EntryPrice <= 0 || pos.MarkPrice <= 0 {
			return nil, fmt.Errorf("position snapshot contains invalid prices")
		}
		pos.Side = "LONG"
		if pos.Size < 0 {
			pos.Side = "SHORT"
		}
		positions = append(positions, pos)
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	if len(seen) == 0 || (seen["__FLAT__"] && len(seen) != 1) {
		return nil, fmt.Errorf("position snapshot unavailable or contradictory")
	}
	return positions, nil
}

func finiteNumber(n float64) bool {
	return !math.IsNaN(n) && !math.IsInf(n, 0)
}

func (h *APIHandler) HandlePositions(w http.ResponseWriter, r *http.Request) {
	database, err := h.openDB()
	if err != nil {
		writeJSON(w, http.StatusServiceUnavailable, map[string]interface{}{"valid": false, "error": "ledger unavailable"})
		return
	}
	defer database.Close()

	positions, err := readDashboardPositions(database.RawConn(), "")
	if err != nil {
		writeJSON(w, http.StatusServiceUnavailable, map[string]interface{}{"valid": false, "error": err.Error()})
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
	unavailable := func() {
		writeJSON(w, http.StatusServiceUnavailable, map[string]interface{}{"valid": false, "error": "trade statistics unavailable"})
	}
	database, err := h.openDB()
	if err != nil {
		unavailable()
		return
	}
	defer database.Close()

	var total, wins, losses int
	var realizedPnL, grossWin, grossLoss, todayPnL float64
	row := database.RawConn().QueryRow(`
        SELECT COUNT(*),
               COUNT(CASE WHEN pnl > 0 THEN 1 END),
               COUNT(CASE WHEN pnl <= 0 THEN 1 END),
               COALESCE(SUM(pnl), 0),
               COALESCE(SUM(CASE WHEN pnl > 0 THEN pnl END), 0),
               COALESCE(SUM(CASE WHEN pnl < 0 THEN -pnl END), 0),
               COALESCE(SUM(CASE WHEN DATE(exit_time) = DATE('now') THEN pnl END), 0)
        FROM trades
        WHERE exit_price IS NOT NULL AND pnl IS NOT NULL
    `)
	if err := row.Scan(&total, &wins, &losses, &realizedPnL, &grossWin, &grossLoss, &todayPnL); err != nil ||
		!finiteNumber(realizedPnL) || !finiteNumber(grossWin) || !finiteNumber(grossLoss) || !finiteNumber(todayPnL) {
		unavailable()
		return
	}

	var avgWin, avgLoss float64
	if wins > 0 {
		avgWin = grossWin / float64(wins)
	}
	if losses > 0 {
		avgLoss = -grossLoss / float64(losses)
	}
	var profitFactor any
	profitFactorStatus := "empty"
	if grossLoss > 0 {
		ratio := grossWin / grossLoss
		if !finiteNumber(ratio) {
			unavailable()
			return
		}
		profitFactor, profitFactorStatus = ratio, "finite"
	} else if grossWin > 0 {
		profitFactorStatus = "unbounded"
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"valid": true, "total_trades": total, "wins": wins, "losses": losses,
		"realized_pnl": round2(realizedPnL), "today_pnl": round2(todayPnL),
		"avg_win": round2(avgWin), "avg_loss": round2(avgLoss), "since_date": "08-15",
		"gross_win": grossWin, "gross_loss": grossLoss, "profit_factor": profitFactor,
		"profit_factor_status": profitFactorStatus,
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
		"drawdown_pct": round2(dd), "max_drawdown_pct": profileMaxDrawdownPct,
		"consecutive_losses": losses, "max_consecutive_losses": profileConsecutiveLosses,
		"daily_loss_pct": round2(daily), "max_daily_loss_pct": profileDailyLossPct,
		"recent_cb_events": []interface{}{},
	})
}

func (h *APIHandler) HandleEngineConfig(w http.ResponseWriter, r *http.Request) {
	account := strings.TrimSpace(h.cfg.AccountAddress)

	// 账户地址与运行参数可用性解耦：保留真实合法配置来源地址，无地址或非法全零地址返回空字符串，绝不伪造全零地址
	var accountAddress string
	if account != "" && account != "0x0000000000000000000000000000000000000000" {
		accountAddress = account
	}

	// Declaration availability is independent of live process verification.
	value, err := repositoryEngineConfig(accountAddress)
	if err != nil {
		writeJSON(w, http.StatusServiceUnavailable, map[string]interface{}{
			"schema_version": 1, "valid": false, "status": "unavailable",
			"configuration_source": "unknown", "runtime_verified": false,
			"definition": nil, "account_address": accountAddress,
			"error": "repository profile unavailable",
		})
		return
	}
	writeJSON(w, http.StatusOK, value)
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
	members, err := h.readPool(r.Context())
	if err != nil {
		writePoolUnavailable(w)
		return
	}
	source := "未知 / 未桥接"
	if len(members) > 0 {
		source = fmt.Sprintf("bridge v2 Top%d", len(members))
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"timestamp":      time.Now().UTC().Format("2006-01-02 15:04 UTC"),
		"pool":           members,
		"pool_source":    source,
		"details_loaded": false,
	})
}

func (h *APIHandler) getPositionMonitorData(ctx context.Context, database *db.DB) map[string]interface{} {
	unavailable := func(reason string) map[string]interface{} {
		return map[string]interface{}{"valid": false, "status": "unavailable", "error": reason,
			"equity": nil, "position_count": nil, "base_capital": nil}
	}
	if database == nil {
		return unavailable("database unavailable")
	}
	tx, err := database.RawConn().BeginTx(ctx, &sql.TxOptions{ReadOnly: true})
	if err != nil {
		return unavailable("ledger unavailable")
	}
	defer tx.Rollback()

	var eqTS string
	var currEquity, baseCapital float64
	err = tx.QueryRow("SELECT ts, equity, capital FROM equity ORDER BY ts DESC LIMIT 1").Scan(&eqTS, &currEquity, &baseCapital)
	if err != nil {
		return unavailable("latest equity unavailable")
	}
	ts, err := time.Parse("2006-01-02 15:04:05", eqTS)
	if err != nil || time.Since(ts) > 90*time.Second || time.Until(ts) > 5*time.Second ||
		!finiteNumber(currEquity) || currEquity < 0 || !finiteNumber(baseCapital) || baseCapital < 0 {
		return unavailable("latest equity stale or invalid")
	}
	positions, err := readDashboardPositions(tx, eqTS)
	if err != nil {
		return unavailable(err.Error())
	}
	shadow := func(key string) string {
		var value string
		_ = tx.QueryRow("SELECT value FROM shadow_state WHERE key = ?", key).Scan(&value)
		return value
	}
	shadowPrice := func(key string) float64 {
		value, err := strconv.ParseFloat(shadow(key), 64)
		if err == nil && finiteNumber(value) && value > 0 {
			return value
		}
		return 0
	}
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
		entryTime := shadow("entry_time_" + p.Symbol)
		entry, err := time.Parse("2006-01-02 15:04:05", entryTime)
		if err != nil {
			entry, err = time.Parse(time.RFC3339Nano, entryTime)
		}
		if err == nil {
			dur := nowUTC.Sub(entry)
			if dur >= 0 {
				holdStr = fmt.Sprintf("%dh %dm", int(dur.Hours()), int(dur.Minutes())%60)
			}
		}
		slPx := shadowPrice("sl_px_" + p.Symbol)
		tpPx := shadowPrice("tp_px_" + p.Symbol)

		det := map[string]interface{}{
			"side":          side,
			"quantity":      qty,
			"entry_price":   p.EntryPrice,
			"current_price": curPx,
			"entry_value":   entryVal,
			"current_value": curVal,
			"pnl":           round2(pnl),
			"pnl_pct":       round2(pnlPct),
			"entry_time":    entryTime,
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
		"asof":           eqTS,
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

	pmData := h.getPositionMonitorData(r.Context(), database)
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

	pmData := h.getPositionMonitorData(r.Context(), database)
	if pmData["valid"] != true {
		writeJSON(w, http.StatusServiceUnavailable, pmData)
		return
	}

	if r.URL.Query().Get("account") == "1" {
		writeJSON(w, http.StatusOK, map[string]interface{}{"position_monitor": pmData,
			"timestamp": time.Now().UTC().Format("2006-01-02 15:04 UTC")})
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

	payload := map[string]interface{}{
		"position_monitor": pmData,
		"signals":          sigList,
		"timestamp":        time.Now().UTC().Format("2006-01-02 15:04 UTC"),
	}
	members, err := readPool(r.Context(), database)
	if err != nil {
		payload["market_status"] = "unavailable"
		payload["factors"], payload["market_radar"] = nil, nil
	} else {
		symbols := poolSymbols(members)
		payload["factors"] = h.getFactorsData(database, symbols)
		payload["market_radar"] = h.getMarketRadarData(symbols)
	}
	writeJSON(w, http.StatusOK, payload)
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
	members, err := h.readPool(r.Context())
	if err != nil {
		writePoolUnavailable(w)
		return
	}
	symbols := poolSymbols(members)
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

func (h *APIHandler) getMarketRadarData(symbols []string) []MarketRadarItem {
	radar := make([]MarketRadarItem, 0, len(symbols))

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
	members, err := h.readPool(r.Context())
	if err != nil {
		writePoolUnavailable(w)
		return
	}
	writeJSON(w, http.StatusOK, h.getMarketRadarData(poolSymbols(members)))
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

func (h *APIHandler) getFactorsData(database *db.DB, symbols []string) []FactorItem {
	factors := make([]FactorItem, 0, len(symbols))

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
	database, err := h.openDB()
	if err != nil {
		writePoolUnavailable(w)
		return
	}
	defer database.Close()
	members, err := readPool(r.Context(), database)
	if err != nil {
		writePoolUnavailable(w)
		return
	}
	writeJSON(w, http.StatusOK, h.getFactorsData(database, poolSymbols(members)))
}
