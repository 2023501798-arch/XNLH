package db

import (
	"database/sql"
	"fmt"
	"net/url"
	"path/filepath"
	"strconv"
	"strings"
	"time"

	_ "modernc.org/sqlite"
)

// PositionSnapshot 表示持仓快照表行
type PositionSnapshot struct {
	Symbol     string  `json:"symbol"`
	Side       string  `json:"side"` // 根据 size 正负推导: size > 0 为 LONG, size < 0 为 SHORT
	Size       float64 `json:"size"`
	EntryPrice float64 `json:"entry_price"`
	MarkPrice  float64 `json:"mark_price"`
	Timestamp  string  `json:"timestamp"`
}

// EquityRecord 表示最新权益记录
type EquityRecord struct {
	Timestamp string  `json:"timestamp"`
	Equity    float64 `json:"equity"`
	Capital   float64 `json:"capital"`
	Positions int     `json:"positions"`
}

// TradeRecord 表示已平仓交易记录
type TradeRecord struct {
	TS         string  `json:"ts"`
	TradeID    string  `json:"trade_id"`
	Symbol     string  `json:"symbol"`
	Direction  string  `json:"direction"`
	EntryPrice float64 `json:"entry_price"`
	ExitPrice  float64 `json:"exit_price"`
	EntryTime  string  `json:"entry_time"`
	ExitTime   string  `json:"exit_time"`
	ExitType   string  `json:"exit_type"`
	PnL        float64 `json:"pnl"`
	PnLPct     float64 `json:"pnl_pct"`
	FeeTotal   float64 `json:"fee_total"`
}

// DB 封装只读 SQLite 访问
type DB struct {
	conn *sql.DB
	path string
}

// OpenReadOnly 以只读模式安全打开数据库
func OpenReadOnly(dbPath string) (*DB, error) {
	if strings.TrimSpace(dbPath) == "" {
		return nil, fmt.Errorf("数据库路径为空")
	}
	absolute, err := filepath.Abs(dbPath)
	if err != nil {
		return nil, fmt.Errorf("解析数据库路径: %w", err)
	}
	uri := url.URL{Scheme: "file", Path: absolute, RawQuery: "mode=ro"}
	dsn := uri.String()
	conn, err := sql.Open("sqlite", dsn)
	if err != nil {
		return nil, fmt.Errorf("打开 SQLite 失败 (%s): %w", dbPath, err)
	}
	if err := conn.Ping(); err != nil {
		_ = conn.Close()
		return nil, fmt.Errorf("open read-only SQLite (%s): %w", dbPath, err)
	}
	conn.SetMaxOpenConns(5)
	conn.SetMaxIdleConns(2)
	return &DB{conn: conn, path: dbPath}, nil
}

// Close 关闭连接
func (d *DB) Close() error {
	if d.conn == nil {
		return nil
	}
	return d.conn.Close()
}

// Path 返回数据库路径
func (d *DB) Path() string {
	return d.path
}

// RawConn 返回底层的 *sql.DB (供只读自定义聚合查询使用)
func (d *DB) RawConn() *sql.DB {
	return d.conn
}

// GetLatestPositions 获取最新一次批次持仓快照 (过滤 __FLAT__ 空仓哨兵)
func (d *DB) GetLatestPositions() ([]PositionSnapshot, error) {
	row := d.conn.QueryRow("SELECT MAX(ts) FROM position_snapshots")
	var latestTS sql.NullString
	if err := row.Scan(&latestTS); err != nil {
		return nil, fmt.Errorf("查询 position_snapshots 最新时间戳失败: %w", err)
	}
	if !latestTS.Valid || latestTS.String == "" {
		return nil, nil
	}

	rows, err := d.conn.Query(
		"SELECT symbol, size, entry_price, mark_price, ts FROM position_snapshots WHERE ts = ?",
		latestTS.String,
	)
	if err != nil {
		return nil, fmt.Errorf("查询 position_snapshots 批次失败: %w", err)
	}
	defer rows.Close()

	var list []PositionSnapshot
	for rows.Next() {
		var (
			sym, ts             string
			size, entryPx, mark float64
		)
		if err := rows.Scan(&sym, &size, &entryPx, &mark, &ts); err != nil {
			return nil, fmt.Errorf("读取 position_snapshot 失败: %w", err)
		}
		if sym == "__FLAT__" || size == 0 {
			continue
		}
		side := "LONG"
		if size < 0 {
			side = "SHORT"
		}
		list = append(list, PositionSnapshot{
			Symbol:     sym,
			Side:       side,
			Size:       size,
			EntryPrice: entryPx,
			MarkPrice:  mark,
			Timestamp:  ts,
		})
	}
	return list, rows.Err()
}

// GetLatestEquity 获取最新一条 equity 记录
func (d *DB) GetLatestEquity() (*EquityRecord, error) {
	row := d.conn.QueryRow("SELECT ts, equity, capital, positions FROM equity ORDER BY ts DESC LIMIT 1")
	var (
		tsStr   string
		eq, cap float64
		pos     int
	)
	if err := row.Scan(&tsStr, &eq, &cap, &pos); err != nil {
		if err == sql.ErrNoRows {
			return nil, nil
		}
		return nil, fmt.Errorf("读取 latest equity 失败: %w", err)
	}
	return &EquityRecord{
		Timestamp: tsStr,
		Equity:    eq,
		Capital:   cap,
		Positions: pos,
	}, nil
}

// GetRecentTrades 获取最近 N 笔平仓成交
func (d *DB) GetRecentTrades(limit int) ([]TradeRecord, error) {
	if limit <= 0 {
		limit = 15
	}
	rows, err := d.conn.Query(`
		SELECT ts, trade_id, symbol, direction, entry_price, exit_price,
		       entry_time, exit_time, exit_type, pnl, pnl_pct, fee_total
		FROM trades
		ORDER BY ts DESC
		LIMIT ?`, limit)
	if err != nil {
		return nil, fmt.Errorf("查询 trades 失败: %w", err)
	}
	defer rows.Close()

	var trades []TradeRecord
	for rows.Next() {
		var r TradeRecord
		var (
			ts, tid, sym, dir, etime, xtime, xtype sql.NullString
			epx, xpx, pnl, pnlPct, fee             sql.NullFloat64
		)
		if err := rows.Scan(&ts, &tid, &sym, &dir, &epx, &xpx, &etime, &xtime, &xtype, &pnl, &pnlPct, &fee); err != nil {
			return nil, fmt.Errorf("读取 trade 行失败: %w", err)
		}
		r.TS = ts.String
		r.TradeID = tid.String
		r.Symbol = sym.String
		r.Direction = dir.String
		r.EntryPrice = epx.Float64
		r.ExitPrice = xpx.Float64
		r.EntryTime = etime.String
		r.ExitTime = xtime.String
		r.ExitType = xtype.String
		r.PnL = pnl.Float64
		r.PnLPct = pnlPct.Float64
		r.FeeTotal = fee.Float64
		trades = append(trades, r)
	}
	return trades, nil
}

// GetRecentClosedTrades 获取最近 N 笔已平仓成交 (过滤未平仓或零 PnL)
func (d *DB) GetRecentClosedTrades(limit int) ([]TradeRecord, error) {
	if limit <= 0 {
		limit = 15
	}
	rows, err := d.conn.Query(`
		SELECT ts, trade_id, symbol, direction, entry_price, exit_price,
		       entry_time, exit_time, exit_type, pnl, pnl_pct, fee_total
		FROM trades
		WHERE exit_time IS NOT NULL AND pnl IS NOT NULL
		ORDER BY ts DESC
		LIMIT ?`, limit)
	if err != nil {
		return nil, fmt.Errorf("查询 closed trades 失败: %w", err)
	}
	defer rows.Close()

	var trades []TradeRecord
	for rows.Next() {
		var r TradeRecord
		var (
			ts, tid, sym, dir, etime, xtime, xtype sql.NullString
			epx, xpx, pnl, pnlPct, fee             sql.NullFloat64
		)
		if err := rows.Scan(&ts, &tid, &sym, &dir, &epx, &xpx, &etime, &xtime, &xtype, &pnl, &pnlPct, &fee); err != nil {
			return nil, fmt.Errorf("读取 closed trade 行失败: %w", err)
		}
		r.TS = ts.String
		r.TradeID = tid.String
		r.Symbol = sym.String
		r.Direction = dir.String
		r.EntryPrice = epx.Float64
		r.ExitPrice = xpx.Float64
		r.EntryTime = etime.String
		r.ExitTime = xtime.String
		r.ExitType = xtype.String
		r.PnL = pnl.Float64
		r.PnLPct = pnlPct.Float64
		r.FeeTotal = fee.Float64
		trades = append(trades, r)
	}
	return trades, nil
}

// GetShadowStateKey 读取 shadow_state 键值
func (d *DB) GetShadowStateKey(key string) (string, bool) {
	row := d.conn.QueryRow("SELECT value FROM shadow_state WHERE key = ?", key)
	var val string
	if err := row.Scan(&val); err != nil {
		return "", false
	}
	return val, true
}

// GetShadowFloat 读取浮点值
func (d *DB) GetShadowFloat(key string) (float64, bool) {
	val, ok := d.GetShadowStateKey(key)
	if !ok {
		return 0, false
	}
	f, err := strconv.ParseFloat(val, 64)
	if err != nil {
		return 0, false
	}
	return f, true
}

// GetAllShadowKeys 返回前缀匹配的所有键名
func (d *DB) GetAllShadowKeys(prefix string) ([]string, error) {
	rows, err := d.conn.Query("SELECT key FROM shadow_state WHERE key LIKE ?", prefix+"%")
	if err != nil {
		return nil, fmt.Errorf("查询 shadow_state 前缀键失败: %w", err)
	}
	defer rows.Close()

	var keys []string
	for rows.Next() {
		var k string
		if err := rows.Scan(&k); err != nil {
			return nil, err
		}
		keys = append(keys, k)
	}
	return keys, rows.Err()
}

// IsBreakerTripped 检查断路器 (兼容 kill_switch_stopped 与 breaker_tripped 双键名)
func (d *DB) IsBreakerTripped() (bool, string) {
	if val, ok := d.GetShadowStateKey("kill_switch_stopped"); ok && val != "" && val != "0" && strings.ToLower(val) != "false" {
		reason, _ := d.GetShadowStateKey("kill_switch_reason")
		return true, reason
	}
	if val, ok := d.GetShadowStateKey("breaker_tripped"); ok && val != "" && val != "0" && strings.ToLower(val) != "false" {
		reason, _ := d.GetShadowStateKey("breaker_reason")
		return true, reason
	}
	return false, ""
}

// GetConsecutiveLosses 读取连亏计数 (连续亏损达到 6 次触发熔断)
func (d *DB) GetConsecutiveLosses() (int, bool) {
	val, ok := d.GetShadowStateKey("consecutive_losses")
	if !ok {
		return 0, false
	}
	n, err := strconv.Atoi(strings.TrimSpace(val))
	if err != nil {
		return 0, false
	}
	return n, true
}

// GetPeakEquity 读取历史最高权益 (用于回撤熔断基准)
func (d *DB) GetPeakEquity() (float64, bool) {
	return d.GetShadowFloat("peak_equity")
}

// SlAlertItem 表示硬止损挂设连续失败告警
type SlAlertItem struct {
	Symbol    string `json:"symbol"`
	AlertTime string `json:"alert_time"`
}

// GetActiveSlAlerts 查询当前处于挂设硬止损连续失败告警中的标的列表 (sl_alert_*)
func (d *DB) GetActiveSlAlerts() ([]SlAlertItem, error) {
	rows, err := d.conn.Query("SELECT key,value FROM shadow_state WHERE substr(key,1,9)='sl_alert_' ORDER BY key")
	if err != nil {
		return nil, fmt.Errorf("查询止损告警: %w", err)
	}
	defer rows.Close()
	var alerts []SlAlertItem
	for rows.Next() {
		var key, value string
		if err := rows.Scan(&key, &value); err != nil {
			return nil, fmt.Errorf("读取止损告警字段: %w", err)
		}
		if value != "" && value != "0" && strings.ToLower(value) != "false" {
			alerts = append(alerts, SlAlertItem{Symbol: strings.TrimPrefix(key, "sl_alert_"), AlertTime: value})
		}
	}
	return alerts, rows.Err()
}

// GetSlSettings 读取标的的硬止损配置信息 (sl_px_{sym}, sl_pct_{sym}, sl_cloid_{sym})
func (d *DB) GetSlSettings(sym string) (slPx float64, slPct float64, cloid string, has bool) {
	px, okPx := d.GetShadowFloat("sl_px_" + sym)
	pct, okPct := d.GetShadowFloat("sl_pct_" + sym)
	cid, okCid := d.GetShadowStateKey("sl_cloid_" + sym)
	if !okPx && !okPct && !okCid {
		return 0, 0, "", false
	}
	return px, pct, cid, true
}

// GetActivePoolSymbols 从 pool_symbols 表读取当前生效的活跃资产池标的
func (d *DB) GetActivePoolSymbols() ([]string, error) {
	rows, err := d.conn.Query("SELECT symbol FROM pool_symbols ORDER BY symbol")
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	var symbols []string
	for rows.Next() {
		var sym string
		if err := rows.Scan(&sym); err == nil && strings.TrimSpace(sym) != "" {
			symbols = append(symbols, strings.TrimSpace(sym))
		}
	}
	return symbols, nil
}

// TableStats 返回各核心表的记录条数
func (d *DB) TableStats() map[string]int64 {
	stats := make(map[string]int64)
	tables := []string{"trades", "equity", "position_snapshots", "signals", "event_log", "shadow_state"}
	for _, t := range tables {
		var cnt int64
		row := d.conn.QueryRow("SELECT count(*) FROM " + t)
		if err := row.Scan(&cnt); err == nil {
			stats[t] = cnt
		} else {
			stats[t] = -1 // 不存在或错误
		}
	}
	return stats
}

// ParseDBTime 解析数据库中的时间戳
func ParseDBTime(tsStr string) (time.Time, error) {
	layouts := []string{
		time.RFC3339,
		"2006-01-02 15:04:05",
		"2006-01-02 15:04:05.999999",
		"2006-01-02T15:04:05",
		"2006-01-02T15:04:05.999999",
		"2006-01-02",
	}
	for _, layout := range layouts {
		if t, err := time.Parse(layout, tsStr); err == nil {
			return t, nil
		}
	}
	return time.Time{}, fmt.Errorf("无法解析时间格式: %s", tsStr)
}

// ReadBreakerState preserves missing/query/invalid states instead of interpreting them as false.
func (d *DB) ReadBreakerState() (bool, string, error) {
	rows, err := d.conn.Query("SELECT key, value FROM shadow_state WHERE key IN ('kill_switch_stopped','kill_switch_reason','breaker_tripped','breaker_reason')")
	if err != nil {
		return false, "", fmt.Errorf("读取断路器状态: %w", err)
	}
	defer rows.Close()
	values := map[string]string{}
	for rows.Next() {
		var key, value string
		if err := rows.Scan(&key, &value); err != nil {
			return false, "", fmt.Errorf("读取断路器字段: %w", err)
		}
		if _, exists := values[key]; exists {
			return false, "", fmt.Errorf("断路器状态键重复: %s", key)
		}
		values[key] = value
	}
	if err := rows.Err(); err != nil {
		return false, "", err
	}
	found, tripped := false, false
	reason := ""
	for _, key := range []string{"kill_switch_stopped", "breaker_tripped"} {
		value, ok := values[key]
		if !ok {
			continue
		}
		found = true
		switch strings.ToLower(strings.TrimSpace(value)) {
		case "0", "false":
		case "1", "true":
			tripped = true
			reasonKey := "kill_switch_reason"
			if key == "breaker_tripped" {
				reasonKey = "breaker_reason"
			}
			if reason == "" {
				reason = values[reasonKey]
			}
		default:
			return false, "", fmt.Errorf("断路器字段 %s 非法: %q", key, value)
		}
	}
	if !found {
		return false, "", fmt.Errorf("缺少断路器状态键")
	}
	return tripped, reason, nil
}
