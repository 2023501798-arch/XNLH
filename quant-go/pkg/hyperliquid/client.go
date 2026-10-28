package hyperliquid

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"net"
	"net/http"
	"net/url"
	"os"
	"strconv"
	"strings"
	"sync"
	"time"
)

const (
	APIBaseURL = "https://api.hyperliquid.xyz/info"
)

// KnownDEXs 已知活跃的 Builder DEX 列表
var KnownDEXs = []string{"", "xyz", "flx", "vntl", "hyna", "km", "abcd", "cash", "para", "mkts", "io"}

var (
	diagnosticMu     sync.Mutex
	DiagnosticWriter io.Writer = os.Stderr
)

// SetDiagnosticWriter 安全设置只读客户端的诊断输出目标 (防并发写竞态)
func SetDiagnosticWriter(w io.Writer) {
	diagnosticMu.Lock()
	defer diagnosticMu.Unlock()
	DiagnosticWriter = w
}

func logDiagnosticWarning(format string, a ...interface{}) {
	diagnosticMu.Lock()
	defer diagnosticMu.Unlock()
	if DiagnosticWriter != nil {
		fmt.Fprintf(DiagnosticWriter, format, a...)
	}
}

// Client 封装只读 Hyperliquid API 请求 (零私钥)
type Client struct {
	httpClient *http.Client
	baseURL    string
}

// DetectProxy 探测可用的代理设置（环境变量优先，其次快速探测本地 10808 / 7897 端口）
func DetectProxy() string {
	for _, env := range []string{"HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy"} {
		if val := strings.TrimSpace(os.Getenv(env)); val != "" {
			return val
		}
	}

	cands := []struct {
		url  string
		host string
	}{
		{"socks5://127.0.0.1:10808", "127.0.0.1:10808"},
		{"http://127.0.0.1:7897", "127.0.0.1:7897"},
		{"http://127.0.0.1:10808", "127.0.0.1:10808"},
	}

	for _, cand := range cands {
		conn, err := net.DialTimeout("tcp", cand.host, 50*time.Millisecond)
		if err == nil {
			_ = conn.Close()
			return cand.url
		}
	}
	return ""
}

// NewClient 创建只读客户端 (自适应代理探测, 6秒超时)
func NewClient() *Client {
	return NewClientWithProxy(DetectProxy())
}

// NewClientWithProxy 创建指定代理的只读客户端
func NewClientWithProxy(proxyStr string) *Client {
	transport := &http.Transport{
		MaxIdleConns:        20,
		MaxIdleConnsPerHost: 10,
		IdleConnTimeout:     30 * time.Second,
	}

	if proxyStr != "" {
		if u, err := url.Parse(proxyStr); err == nil {
			transport.Proxy = http.ProxyURL(u)
		} else {
			transport.Proxy = http.ProxyFromEnvironment
		}
	} else {
		transport.Proxy = http.ProxyFromEnvironment
	}

	return &Client{
		httpClient: &http.Client{
			Transport: transport,
			Timeout:   6 * time.Second,
		},
		baseURL: APIBaseURL,
	}
}

// NewClientWithBaseURL 创建指定 httpClient 与 baseURL 的客户端 (用于离线/集成单测与 httptest)
func NewClientWithBaseURL(httpClient *http.Client, baseURL string) *Client {
	if httpClient == nil {
		httpClient = &http.Client{Timeout: 6 * time.Second}
	}
	return &Client{
		httpClient: httpClient,
		baseURL:    baseURL,
	}
}

// OnchainPosition 表示链上实际持仓
type OnchainPosition struct {
	Symbol        string  `json:"symbol"`
	DEX           string  `json:"dex"`
	Side          string  `json:"side"` // "LONG" | "SHORT"
	Size          float64 `json:"size"`
	EntryPx       float64 `json:"entry_price"`
	MarkPx        float64 `json:"mark_price"`
	Unrealized    float64 `json:"unrealized_pnl"`
	LiquidationPx float64 `json:"liquidation_px"`
	Leverage      float64 `json:"leverage"`
}

// TriggerOrder 表示链上触发止损挂单
type TriggerOrder struct {
	Symbol           string  `json:"symbol"`
	DEX              string  `json:"dex"`
	Side             string  `json:"side"`
	Size             float64 `json:"size"`
	OID              uint64  `json:"oid"`
	Cloid            string  `json:"cloid"`
	TriggerCondition string  `json:"trigger_condition"`
	TriggerPx        float64 `json:"trigger_px"`
	LimitPx          float64 `json:"limit_px"`
	IsReduceOnly     bool    `json:"is_reduce_only"`
}

// UserFill 链上成交回报
type UserFill struct {
	Symbol    string    `json:"symbol"`
	DEX       string    `json:"dex"`
	Side      string    `json:"side"` // "BUY" | "SELL"
	Price     float64   `json:"price"`
	Size      float64   `json:"size"`
	Fee       float64   `json:"fee"`
	ClosedPnL float64   `json:"closed_pnl"`
	Time      time.Time `json:"time"`
	OID       uint64    `json:"oid"`
	Hash      string    `json:"hash"`
}

// AccountSummary 表示账户概览
type AccountSummary struct {
	AccountValue       float64           `json:"account_value"`
	TotalMarginUsed    float64           `json:"total_margin_used"`
	Withdrawable       float64           `json:"withdrawable"`
	BalanceSource      string            `json:"balance_source"`
	Positions          []OnchainPosition `json:"positions"`
	OpenOrders         []TriggerOrder    `json:"open_orders"`
	LatencyMs          int64             `json:"latency_ms"`
	QueryTime          time.Time         `json:"query_time"`
	FailedPositionDEXs []string          `json:"failed_position_dexs,omitempty"`
	FailedOrderDEXs    []string          `json:"failed_order_dexs,omitempty"`
	IsComplete         bool              `json:"is_complete"`
}

// FetchAllPositions 并发扫描全 11 个 DEX，获取所有链上活跃持仓
func (c *Client) FetchAllPositions(ctx context.Context, userAddress string) ([]OnchainPosition, error) {
	pos, _, err := c.fetchAllPositions(ctx, userAddress)
	return pos, err
}

func (c *Client) fetchAllPositions(ctx context.Context, userAddress string) ([]OnchainPosition, []string, error) {
	if userAddress == "" {
		return nil, nil, fmt.Errorf("userAddress 不能为空")
	}

	type result struct {
		dex       string
		positions []OnchainPosition
		err       error
	}

	resCh := make(chan result, len(KnownDEXs))
	var wg sync.WaitGroup

	for _, dex := range KnownDEXs {
		wg.Add(1)
		go func(d string) {
			defer wg.Done()
			pos, err := c.fetchPositionsForDEX(ctx, userAddress, d)
			resCh <- result{dex: d, positions: pos, err: err}
		}(dex)
	}

	wg.Wait()
	close(resCh)

	var allPos []OnchainPosition
	var failedDEXs []string
	for r := range resCh {
		if r.err != nil {
			failedDEXs = append(failedDEXs, r.dex)
			continue
		}
		allPos = append(allPos, r.positions...)
	}
	if len(failedDEXs) == len(KnownDEXs) {
		return nil, failedDEXs, fmt.Errorf("所有 DEX 扫描均失败: %s", strings.Join(failedDEXs, ", "))
	}
	if len(failedDEXs) > 0 {
		logDiagnosticWarning("  [WARN] 部分 DEX 持仓扫描失败 (可能遗漏仓位): %s\n", strings.Join(failedDEXs, ", "))
	}
	return allPos, failedDEXs, nil
}

func (c *Client) fetchPositionsForDEX(ctx context.Context, userAddress, dex string) ([]OnchainPosition, error) {
	reqBody := map[string]interface{}{
		"type": "clearinghouseState",
		"user": userAddress,
	}
	if dex != "" {
		reqBody["dex"] = dex
	}

	respBytes, err := c.post(ctx, reqBody)
	if err != nil {
		return nil, err
	}

	var parsed struct {
		AssetPositions []struct {
			Position struct {
				Coin          string `json:"coin"`
				Szi           string `json:"szi"`
				EntryPx       string `json:"entryPx"`
				UnrealizedPnl string `json:"unrealizedPnl"`
				LiquidationPx string `json:"liquidationPx"`
				Leverage      struct {
					Type  string  `json:"type"`
					Value float64 `json:"value"`
				} `json:"leverage"`
			} `json:"position"`
		} `json:"assetPositions"`
	}

	if err := json.Unmarshal(respBytes, &parsed); err != nil {
		return nil, err
	}

	var list []OnchainPosition
	for _, ap := range parsed.AssetPositions {
		p := ap.Position
		sziStr := strings.TrimSpace(p.Szi)
		if sziStr == "" {
			return nil, fmt.Errorf("DEX %q 标的 %s 持仓数量 szi 缺失", dex, p.Coin)
		}
		sz, err := strconv.ParseFloat(sziStr, 64)
		if err != nil {
			return nil, fmt.Errorf("DEX %q 标的 %s 持仓数量 szi 解析失败 (%q): %w", dex, p.Coin, p.Szi, err)
		}
		if math.IsNaN(sz) || math.IsInf(sz, 0) {
			return nil, fmt.Errorf("DEX %q 标的 %s 持仓数量 szi 为非有限数值 (%v)", dex, p.Coin, sz)
		}
		if sz == 0 {
			continue
		}
		entryPx, _ := strconv.ParseFloat(p.EntryPx, 64)
		pnl, _ := strconv.ParseFloat(p.UnrealizedPnl, 64)
		liqPx, _ := strconv.ParseFloat(p.LiquidationPx, 64)
		identity, identityErr := resolveWireInstrument(p.Coin, dex)
		if identityErr != nil {
			return nil, fmt.Errorf("invalid DEX instrument: %w", identityErr)
		}
		sym := identity.Symbol()
		side := "LONG"
		if sz < 0 {
			side = "SHORT"
		}
		list = append(list, OnchainPosition{
			Symbol:        sym,
			DEX:           dex,
			Side:          side,
			Size:          sz,
			EntryPx:       entryPx,
			Unrealized:    pnl,
			LiquidationPx: liqPx,
			Leverage:      p.Leverage.Value,
		})
	}
	return list, nil
}

// FetchAllOpenTriggerOrders 并发扫描全 DEX 的未成交触发止损单
func (c *Client) FetchAllOpenTriggerOrders(ctx context.Context, userAddress string) ([]TriggerOrder, error) {
	ords, _, err := c.fetchAllOpenTriggerOrders(ctx, userAddress)
	return ords, err
}

func (c *Client) fetchAllOpenTriggerOrders(ctx context.Context, userAddress string) ([]TriggerOrder, []string, error) {
	if userAddress == "" {
		return nil, nil, fmt.Errorf("userAddress 不能为空")
	}

	type result struct {
		dex    string
		orders []TriggerOrder
		err    error
	}

	resCh := make(chan result, len(KnownDEXs))
	var wg sync.WaitGroup

	for _, dex := range KnownDEXs {
		wg.Add(1)
		go func(d string) {
			defer wg.Done()
			ords, err := c.fetchOrdersForDEX(ctx, userAddress, d)
			resCh <- result{dex: d, orders: ords, err: err}
		}(dex)
	}

	wg.Wait()
	close(resCh)

	var allOrders []TriggerOrder
	var failedOrderDEXs []string
	for r := range resCh {
		if r.err != nil {
			failedOrderDEXs = append(failedOrderDEXs, r.dex)
			continue
		}
		allOrders = append(allOrders, r.orders...)
	}
	if len(failedOrderDEXs) == len(KnownDEXs) {
		return nil, failedOrderDEXs, fmt.Errorf("所有 DEX 止损单扫描均失败: %s", strings.Join(failedOrderDEXs, ", "))
	}
	if len(failedOrderDEXs) > 0 {
		logDiagnosticWarning("  [WARN] 部分 DEX 止损单扫描失败: %s\n", strings.Join(failedOrderDEXs, ", "))
	}
	return allOrders, failedOrderDEXs, nil
}

func (c *Client) fetchOrdersForDEX(ctx context.Context, userAddress, dex string) ([]TriggerOrder, error) {
	reqBody := map[string]interface{}{
		"type": "frontendOpenOrders",
		"user": userAddress,
	}
	if dex != "" {
		reqBody["dex"] = dex
	}

	respBytes, err := c.post(ctx, reqBody)
	if err != nil {
		return nil, err
	}

	var rawOrders []struct {
		Coin             string  `json:"coin"`
		Oid              uint64  `json:"oid"`
		Cloid            *string `json:"cloid"`
		TriggerCondition string  `json:"triggerCondition"`
		TriggerPx        string  `json:"triggerPx"`
		LimitPx          string  `json:"limitPx"`
		Sz               string  `json:"sz"`
		Side             string  `json:"side"`
		ReduceOnly       bool    `json:"reduceOnly"`
		OrderType        string  `json:"orderType"`
	}

	if err := json.Unmarshal(respBytes, &rawOrders); err != nil {
		return nil, err
	}

	var list []TriggerOrder
	for _, o := range rawOrders {
		isTrigger := strings.Contains(o.TriggerCondition, "Price") || strings.Contains(strings.ToLower(o.OrderType), "stop")
		if !isTrigger || !o.ReduceOnly {
			continue
		}
		cloid := ""
		if o.Cloid != nil {
			cloid = *o.Cloid
		}
		trigPx, _ := strconv.ParseFloat(o.TriggerPx, 64)
		limPx, _ := strconv.ParseFloat(o.LimitPx, 64)
		sz, _ := strconv.ParseFloat(o.Sz, 64)
		identity, identityErr := resolveWireInstrument(o.Coin, dex)
		if identityErr != nil {
			return nil, fmt.Errorf("invalid DEX instrument: %w", identityErr)
		}
		sym := identity.Symbol()
		rawSide := strings.ToUpper(strings.TrimSpace(o.Side))
		side := rawSide
		if rawSide == "B" || rawSide == "BUY" {
			side = "BUY"
		} else if rawSide == "A" || rawSide == "S" || rawSide == "SELL" {
			side = "SELL"
		}
		list = append(list, TriggerOrder{
			Symbol:           sym,
			DEX:              dex,
			Side:             side,
			Size:             sz,
			OID:              o.Oid,
			Cloid:            cloid,
			TriggerCondition: o.TriggerCondition,
			TriggerPx:        trigPx,
			LimitPx:          limPx,
			IsReduceOnly:     o.ReduceOnly,
		})
	}
	return list, nil
}

// FetchAccountSummary 获取账户资产概览与持仓/挂单全貌
func (c *Client) FetchAccountSummary(ctx context.Context, userAddress string) (*AccountSummary, error) {
	if userAddress == "" {
		return nil, fmt.Errorf("userAddress 不能为空")
	}

	start := time.Now()

	type posRes struct {
		pos        []OnchainPosition
		failedDEXs []string
		err        error
	}
	type ordRes struct {
		ords       []TriggerOrder
		failedDEXs []string
		err        error
	}

	posCh := make(chan posRes, 1)
	ordCh := make(chan ordRes, 1)

	go func() {
		p, failed, err := c.fetchAllPositions(ctx, userAddress)
		posCh <- posRes{pos: p, failedDEXs: failed, err: err}
	}()

	go func() {
		o, failed, err := c.fetchAllOpenTriggerOrders(ctx, userAddress)
		ordCh <- ordRes{ords: o, failedDEXs: failed, err: err}
	}()

	// 主 DEX clearinghouseState 获取权益数字
	reqBody := map[string]interface{}{
		"type": "clearinghouseState",
		"user": userAddress,
	}
	respBytes, err := c.post(ctx, reqBody)
	if err != nil {
		return nil, fmt.Errorf("查询主 DEX clearinghouseState 失败: %w", err)
	}

	var state struct {
		MarginSummary struct {
			AccountValue    string `json:"accountValue"`
			TotalMarginUsed string `json:"totalMarginUsed"`
		} `json:"marginSummary"`
		Withdrawable string `json:"withdrawable"`
	}
	if err := json.Unmarshal(respBytes, &state); err != nil {
		return nil, fmt.Errorf("解析 clearinghouseState 失败: %w", err)
	}

	pr := <-posCh
	if pr.err != nil {
		return nil, fmt.Errorf("获取全 DEX 持仓失败: %w", pr.err)
	}

	or := <-ordCh
	if or.err != nil {
		return nil, fmt.Errorf("获取全 DEX 订单失败: %w", or.err)
	}

	accVal, _ := strconv.ParseFloat(state.MarginSummary.AccountValue, 64)
	marginUsed, _ := strconv.ParseFloat(state.MarginSummary.TotalMarginUsed, 64)
	withdr, _ := strconv.ParseFloat(state.Withdrawable, 64)
	source := "Perp Clearinghouse"

	// T-25 契约: 针对 Unified Account (统一账户 / Portfolio Margin) 的现货清算所自动兜底
	if accVal <= 0.0 {
		spotReq := map[string]interface{}{
			"type": "spotClearinghouseState",
			"user": userAddress,
		}
		spotBytes, errSpot := c.post(ctx, spotReq)
		if errSpot == nil {
			var spotState struct {
				Balances []struct {
					Coin  string `json:"coin"`
					Total string `json:"total"`
					Hold  string `json:"hold"`
				} `json:"balances"`
			}
			if errUnmarshal := json.Unmarshal(spotBytes, &spotState); errUnmarshal == nil {
				for _, b := range spotState.Balances {
					if b.Coin == "USDC" {
						tot, _ := strconv.ParseFloat(b.Total, 64)
						hold, _ := strconv.ParseFloat(b.Hold, 64)
						if tot > 0 {
							accVal = tot
							withdr = tot - hold
							if withdr < 0 {
								withdr = 0
							}
							source = "Spot USDC (Unified Account)"
						}
						break
					}
				}
			}
		}
	}

	return &AccountSummary{
		AccountValue:       accVal,
		TotalMarginUsed:    marginUsed,
		Withdrawable:       withdr,
		BalanceSource:      source,
		Positions:          pr.pos,
		OpenOrders:         or.ords,
		LatencyMs:          time.Since(start).Milliseconds(),
		QueryTime:          time.Now().UTC(),
		FailedPositionDEXs: pr.failedDEXs,
		FailedOrderDEXs:    or.failedDEXs,
		IsComplete:         len(pr.failedDEXs) == 0 && len(or.failedDEXs) == 0,
	}, nil
}

// FetchUserFills 获取用户最近的成交历史 (官方只读 Info API: userFills)
func (c *Client) FetchUserFills(ctx context.Context, userAddress string) ([]UserFill, error) {
	if userAddress == "" {
		return nil, fmt.Errorf("userAddress 不能为空")
	}

	reqBody := map[string]interface{}{
		"type": "userFills",
		"user": userAddress,
	}

	respBytes, err := c.post(ctx, reqBody)
	if err != nil {
		return nil, err
	}

	var rawFills []struct {
		Coin      string `json:"coin"`
		Px        string `json:"px"`
		Sz        string `json:"sz"`
		Side      string `json:"side"`
		Time      int64  `json:"time"`
		Fee       string `json:"fee"`
		ClosedPnl string `json:"closedPnl"`
		Oid       uint64 `json:"oid"`
		Hash      string `json:"hash"`
	}

	if err := json.Unmarshal(respBytes, &rawFills); err != nil {
		return nil, err
	}

	var fills []UserFill
	for _, f := range rawFills {
		px, _ := strconv.ParseFloat(f.Px, 64)
		sz, _ := strconv.ParseFloat(f.Sz, 64)
		fee, _ := strconv.ParseFloat(f.Fee, 64)
		pnl, _ := strconv.ParseFloat(f.ClosedPnl, 64)
		side := "BUY"
		if strings.ToUpper(f.Side) == "A" || strings.ToUpper(f.Side) == "SELL" || strings.ToUpper(f.Side) == "S" {
			side = "SELL"
		}
		fills = append(fills, UserFill{
			Symbol:    normalizeCoin(f.Coin),
			Side:      side,
			Price:     px,
			Size:      sz,
			Fee:       fee,
			ClosedPnL: pnl,
			Time:      time.UnixMilli(f.Time).UTC(),
			OID:       f.Oid,
			Hash:      f.Hash,
		})
	}
	return fills, nil
}

func (c *Client) post(ctx context.Context, body interface{}) ([]byte, error) {
	data, err := json.Marshal(body)
	if err != nil {
		return nil, err
	}

	req, err := http.NewRequestWithContext(ctx, "POST", c.baseURL, bytes.NewReader(data))
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", "application/json")

	resp, err := c.httpClient.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		b, _ := io.ReadAll(resp.Body)
		return nil, fmt.Errorf("HL API HTTP %d: %s", resp.StatusCode, string(b))
	}

	return io.ReadAll(resp.Body)
}

func normalizeCoin(coin string) string {
	return NormalizeSymbol(coin)
}

// L2Level 单档订单簿挂单
type L2Level struct {
	Px float64 `json:"px"`
	Sz float64 `json:"sz"`
}

// L2Book L2 订单簿深度与价差
type L2Book struct {
	Coin      string    `json:"coin"`
	Time      int64     `json:"time"`
	BestBid   float64   `json:"best_bid"`
	BestAsk   float64   `json:"best_ask"`
	SpreadBps float64   `json:"spread_bps"`
	Bids      []L2Level `json:"bids"`
	Asks      []L2Level `json:"asks"`
}

// GetL2Book 获取标的当前 L2 订单簿 (自动解析别名与 DEX 前缀)
func (c *Client) GetL2Book(ctx context.Context, coin string) (*L2Book, error) {
	apiCoin := ToAPICoin(coin)
	reqBody := map[string]interface{}{
		"type": "l2Book",
		"coin": apiCoin,
	}

	respBytes, err := c.post(ctx, reqBody)
	if err != nil {
		return nil, fmt.Errorf("l2Book 请求失败 (%s): %w", coin, err)
	}

	var raw struct {
		Coin   string `json:"coin"`
		Time   int64  `json:"time"`
		Levels [][]struct {
			Px string `json:"px"`
			Sz string `json:"sz"`
			N  int    `json:"n"`
		} `json:"levels"`
	}

	if err := json.Unmarshal(respBytes, &raw); err != nil {
		return nil, fmt.Errorf("解析 l2Book 响应失败: %w", err)
	}

	normCoin := normalizeCoin(raw.Coin)
	if normCoin == "" {
		normCoin = NormalizeSymbol(coin)
	}

	book := &L2Book{
		Coin: normCoin,
		Time: raw.Time,
	}

	if len(raw.Levels) > 0 {
		for _, l := range raw.Levels[0] {
			px, _ := strconv.ParseFloat(l.Px, 64)
			sz, _ := strconv.ParseFloat(l.Sz, 64)
			book.Bids = append(book.Bids, L2Level{Px: px, Sz: sz})
		}
	}

	if len(raw.Levels) > 1 {
		for _, l := range raw.Levels[1] {
			px, _ := strconv.ParseFloat(l.Px, 64)
			sz, _ := strconv.ParseFloat(l.Sz, 64)
			book.Asks = append(book.Asks, L2Level{Px: px, Sz: sz})
		}
	}

	if len(book.Bids) > 0 {
		book.BestBid = book.Bids[0].Px
	}
	if len(book.Asks) > 0 {
		book.BestAsk = book.Asks[0].Px
	}

	if book.BestBid > 0 && book.BestAsk > 0 {
		mid := (book.BestBid + book.BestAsk) / 2.0
		if mid > 0 {
			book.SpreadBps = ((book.BestAsk - book.BestBid) / mid) * 10000.0
		}
	}

	return book, nil
}
