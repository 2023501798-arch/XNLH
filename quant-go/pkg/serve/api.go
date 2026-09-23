package serve

import (
	"database/sql"
	"encoding/json"
	"math"
	"net/http"
	"strconv"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/db"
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
		writeJSON(w, http.StatusOK, []interface{}{})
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
		writeJSON(w, http.StatusOK, []interface{}{})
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

func (h *APIHandler) HandlePositions(w http.ResponseWriter, r *http.Request) {
	database, err := h.openDB()
	if err != nil {
		writeJSON(w, http.StatusOK, []interface{}{})
		return
	}
	defer database.Close()

	positions, err := database.GetLatestPositions()
	if err != nil {
		writeJSON(w, http.StatusOK, []interface{}{})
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
		total, wins, losses int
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
	database, err := h.openDB()
	if err != nil {
		writeJSON(w, http.StatusOK, map[string]interface{}{"is_stopped": false})
		return
	}
	defer database.Close()

	stopped, reason := database.IsBreakerTripped()
	peakEquity, _ := database.GetShadowFloat("peak_equity")
	if peakEquity <= 0 {
		peakEquity = 1000.0
	}

	currEquity := peakEquity
	if eq, _ := database.GetLatestEquity(); eq != nil && eq.Equity > 0 {
		currEquity = eq.Equity
	}

	ddPct := 0.0
	if peakEquity > 0 && currEquity < peakEquity {
		ddPct = (peakEquity - currEquity) / peakEquity * 100.0
	}

	consecLosses := 0
	if val, ok := database.GetShadowStateKey("consecutive_losses"); ok {
		consecLosses, _ = strconv.Atoi(val)
	}

	writeJSON(w, http.StatusOK, map[string]interface{}{
		"is_stopped":             stopped,
		"stop_reason":            reason,
		"peak_equity":            round2(peakEquity),
		"current_equity":         round2(currEquity),
		"drawdown_pct":           round2(ddPct),
		"max_drawdown_pct":       10.0,
		"consecutive_losses":     consecLosses,
		"max_consecutive_losses": 6,
		"daily_loss_pct":         0.0,
		"max_daily_loss_pct":     5.0,
		"recent_cb_events":       []interface{}{},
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
			"trailing_sl":   0.02,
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
		"cpu":         status.CPUPercent,
		"mem":         status.MemPercent,
		"disk_pct":    status.DiskPercent,
		"us_market":   status.USMarket,
		"services":    status.Services,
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

func (h *APIHandler) HandlePositionMonitor(w http.ResponseWriter, r *http.Request) {
	database, err := h.openDB()
	if err != nil {
		writeJSON(w, http.StatusOK, []interface{}{})
		return
	}
	defer database.Close()

	positions, err := database.GetLatestPositions()
	if err != nil {
		writeJSON(w, http.StatusOK, []interface{}{})
		return
	}

	var res []map[string]interface{}
	for _, p := range positions {
		slPx := 0.0
		if val, ok := database.GetShadowFloat("sl_px_" + p.Symbol); ok {
			slPx = val
		}
		res = append(res, map[string]interface{}{
			"symbol":         p.Symbol,
			"side":           p.Side,
			"size":           p.Size,
			"entry_price":    p.EntryPrice,
			"mark_price":     p.MarkPrice,
			"stop_loss_px":   slPx,
			"timestamp":      p.Timestamp,
		})
	}
	writeJSON(w, http.StatusOK, res)
}

func (h *APIHandler) HandleFastPoll(w http.ResponseWriter, r *http.Request) {
	database, err := h.openDB()
	if err != nil {
		writeJSON(w, http.StatusOK, map[string]interface{}{})
		return
	}
	defer database.Close()

	positions, _ := database.GetLatestPositions()
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"position_monitor": positions,
		"signals":          []interface{}{},
		"factors":          []interface{}{},
		"market_radar":      []interface{}{},
		"timestamp":         time.Now().UTC().Format("2006-01-02 15:04 UTC"),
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
