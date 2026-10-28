package hyperliquid

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestNormalizeCoin(t *testing.T) {
	cases := []struct {
		input    string
		expected string
	}{
		{"BTC", "BTC"},
		{"xyz:SMSN", "SAMSUNG"},
		{"flx:NVDA", "FLX:NVDA"},
		{"ETH", "ETH"},
	}
	for _, c := range cases {
		got := normalizeCoin(c.input)
		if got != c.expected {
			t.Errorf("normalizeCoin(%s) = %s, expected %s", c.input, got, c.expected)
		}
	}
}

func TestFetchAllPositions(t *testing.T) {
	ts := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req map[string]interface{}
		_ = json.NewDecoder(r.Body).Decode(&req)

		// 永续清算所持仓响应
		if req["type"] == "clearinghouseState" {
			dex, _ := req["dex"].(string)
			resp := map[string]interface{}{}
			if dex == "" {
				// 主 DEX 有 1 个持仓，1 个 0 仓位
				resp["assetPositions"] = []map[string]interface{}{
					{
						"position": map[string]interface{}{
							"coin":          "BTC",
							"szi":           "0.5",
							"entryPx":       "60000.0",
							"unrealizedPnl": "250.0",
						},
					},
					{
						"position": map[string]interface{}{
							"coin":          "ETH",
							"szi":           "0.0",
							"entryPx":       "3000.0",
							"unrealizedPnl": "0.0",
						},
					},
				}
			} else if dex == "xyz" {
				// Builder DEX xyz 有 1 个持仓
				resp["assetPositions"] = []map[string]interface{}{
					{
						"position": map[string]interface{}{
							"coin":          "xyz:SMSN",
							"szi":           "-2.0",
							"entryPx":       "850.0",
							"unrealizedPnl": "12.5",
						},
					},
				}
			} else {
				resp["assetPositions"] = []map[string]interface{}{}
			}
			_ = json.NewEncoder(w).Encode(resp)
			return
		}
		http.Error(w, "bad request", http.StatusBadRequest)
	}))
	defer ts.Close()

	client := &Client{
		httpClient: ts.Client(),
		baseURL:    ts.URL,
	}

	// 1. 空地址测试
	_, err := client.FetchAllPositions(context.Background(), "")
	if err == nil {
		t.Error("空地址应返回错误")
	}

	// 2. 正常查询测试
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
	defer cancel()

	positions, err := client.FetchAllPositions(ctx, "0x123")
	if err != nil {
		t.Fatalf("FetchAllPositions 失败: %v", err)
	}

	if len(positions) != 2 {
		t.Fatalf("期望得到 2 个非零持仓 (BTC, SMSN)，实际得到 %d", len(positions))
	}

	foundBTC := false
	foundSMSN := false
	for _, p := range positions {
		if p.Symbol == "BTC" && p.DEX == "" && p.Size == 0.5 && p.EntryPx == 60000.0 && p.Unrealized == 250.0 {
			foundBTC = true
		}
		if p.Symbol == "SAMSUNG" && p.DEX == "xyz" && p.Size == -2.0 && p.EntryPx == 850.0 && p.Unrealized == 12.5 {
			foundSMSN = true
		}
	}
	if !foundBTC || !foundSMSN {
		t.Errorf("持仓解析不符合预期: %+v", positions)
	}
}

func TestFetchAllOpenTriggerOrders(t *testing.T) {
	ts := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req map[string]interface{}
		_ = json.NewDecoder(r.Body).Decode(&req)

		if req["type"] == "frontendOpenOrders" {
			cloidVal := "cloid_123"
			orders := []map[string]interface{}{
				{
					// 符合条件的触发止损单
					"coin":             "BTC",
					"oid":              1001,
					"cloid":            cloidVal,
					"triggerCondition": "Stop Loss Price <= 58000",
					"triggerPx":        "58000.0",
					"reduceOnly":       true,
					"orderType":        "Stop Market",
				},
				{
					// 不是 reduceOnly，应被过滤
					"coin":             "ETH",
					"oid":              1002,
					"triggerCondition": "Take Profit Price >= 3500",
					"triggerPx":        "3500.0",
					"reduceOnly":       false,
					"orderType":        "Limit",
				},
				{
					// 不是触发类型，应被过滤
					"coin":             "SOL",
					"oid":              1003,
					"triggerCondition": "",
					"triggerPx":        "0",
					"reduceOnly":       true,
					"orderType":        "Limit",
				},
			}
			_ = json.NewEncoder(w).Encode(orders)
			return
		}
		http.Error(w, "bad request", http.StatusBadRequest)
	}))
	defer ts.Close()

	client := &Client{
		httpClient: ts.Client(),
		baseURL:    ts.URL,
	}

	orders, err := client.FetchAllOpenTriggerOrders(context.Background(), "0x123")
	if err != nil {
		t.Fatalf("FetchAllOpenTriggerOrders 失败: %v", err)
	}

	// 11 个 DEX 都会返回包含该 BTC 单子的响应（因为 mock 返回相同结构）
	if len(orders) == 0 {
		t.Fatal("期望匹配到符合条件的触发止损单，但得到 0 条")
	}
	for _, o := range orders {
		expected := "BTC"
		if o.DEX != "" {
			expected = strings.ToUpper(o.DEX) + ":BTC"
		}
		if o.Symbol != expected || o.OID != 1001 || !o.IsReduceOnly || o.TriggerPx != 58000.0 || o.Cloid != "cloid_123" {
			t.Errorf("订单字段解析异常: %+v", o)
		}
	}
}

func TestFetchAccountSummary_PerpAndUnifiedFallback(t *testing.T) {
	isUnifiedMode := false
	ts := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req map[string]interface{}
		_ = json.NewDecoder(r.Body).Decode(&req)

		reqType, _ := req["type"].(string)
		switch reqType {
		case "clearinghouseState":
			if isUnifiedMode {
				// 统一账户模式：永续资金显示为 0
				_ = json.NewEncoder(w).Encode(map[string]interface{}{
					"marginSummary": map[string]interface{}{
						"accountValue":    "0.0",
						"totalMarginUsed": "0.0",
					},
					"withdrawable":   "0.0",
					"assetPositions": []interface{}{},
				})
			} else {
				// 正常永续模式
				_ = json.NewEncoder(w).Encode(map[string]interface{}{
					"marginSummary": map[string]interface{}{
						"accountValue":    "1250.50",
						"totalMarginUsed": "150.0",
					},
					"withdrawable":   "1100.50",
					"assetPositions": []interface{}{},
				})
			}
		case "spotClearinghouseState":
			// 统一账户的现货 USDC 余额
			_ = json.NewEncoder(w).Encode(map[string]interface{}{
				"balances": []map[string]interface{}{
					{
						"coin":  "USDC",
						"total": "799.09",
						"hold":  "0.0",
					},
					{
						"coin":  "PURR",
						"total": "100.0",
						"hold":  "0.0",
					},
				},
			})
		case "frontendOpenOrders":
			_ = json.NewEncoder(w).Encode([]interface{}{})
		default:
			http.Error(w, "unknown type", http.StatusBadRequest)
		}
	}))
	defer ts.Close()

	client := &Client{
		httpClient: ts.Client(),
		baseURL:    ts.URL,
	}

	// 1. 正常永续模式测试
	isUnifiedMode = false
	summary, err := client.FetchAccountSummary(context.Background(), "0xABC")
	if err != nil {
		t.Fatalf("FetchAccountSummary 正常模式失败: %v", err)
	}
	if summary.AccountValue != 1250.50 || summary.TotalMarginUsed != 150.0 || summary.Withdrawable != 1100.50 {
		t.Errorf("永续资金解析异常: %+v", summary)
	}
	if summary.BalanceSource != "Perp Clearinghouse" {
		t.Errorf("BalanceSource 异常: %s", summary.BalanceSource)
	}

	// 2. 统一账户 (T-25 契约) 现货兜底测试
	isUnifiedMode = true
	summaryUnified, err := client.FetchAccountSummary(context.Background(), "0xABC")
	if err != nil {
		t.Fatalf("FetchAccountSummary 统一账户兜底失败: %v", err)
	}
	if summaryUnified.AccountValue != 799.09 || summaryUnified.Withdrawable != 799.09 {
		t.Errorf("现货 USDC 统一账户兜底异常: %+v", summaryUnified)
	}
	if summaryUnified.BalanceSource != "Spot USDC (Unified Account)" {
		t.Errorf("BalanceSource 异常: %s", summaryUnified.BalanceSource)
	}
}

func TestGetL2Book(t *testing.T) {
	ts := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req map[string]interface{}
		_ = json.NewDecoder(r.Body).Decode(&req)

		if req["type"] == "l2Book" {
			coin, _ := req["coin"].(string)
			if coin == "ERROR" || coin == "xyz:ERROR" {
				http.Error(w, "internal server error", http.StatusInternalServerError)
				return
			}
			resp := map[string]interface{}{
				"coin": coin,
				"time": 1700000000000,
				"levels": [][]map[string]interface{}{
					// bids
					{
						{"px": "100.0", "sz": "10.0", "n": 1},
						{"px": "99.0", "sz": "20.0", "n": 2},
					},
					// asks
					{
						{"px": "100.2", "sz": "15.0", "n": 1},
						{"px": "101.0", "sz": "25.0", "n": 2},
					},
				},
			}
			_ = json.NewEncoder(w).Encode(resp)
			return
		}
		http.Error(w, "bad request", http.StatusBadRequest)
	}))
	defer ts.Close()

	client := &Client{
		httpClient: ts.Client(),
		baseURL:    ts.URL,
	}

	book, err := client.GetL2Book(context.Background(), "ARM")
	if err != nil {
		t.Fatalf("GetL2Book 失败: %v", err)
	}

	if book.Coin != "ARM" {
		t.Errorf("Coin = %s, expected ARM", book.Coin)
	}
	if book.BestBid != 100.0 || book.BestAsk != 100.2 {
		t.Errorf("BestBid/Ask 解析异常: bid=%f, ask=%f", book.BestBid, book.BestAsk)
	}
	// mid = (100.0 + 100.2) / 2 = 100.1
	// spread = (0.2 / 100.1) * 10000 ≈ 19.98 bps
	if book.SpreadBps < 19.9 || book.SpreadBps > 20.0 {
		t.Errorf("SpreadBps 计算异常: %f", book.SpreadBps)
	}
	if len(book.Bids) != 2 || len(book.Asks) != 2 {
		t.Errorf("档位数异常: bids=%d, asks=%d", len(book.Bids), len(book.Asks))
	}

	// 错误测试
	_, errErr := client.GetL2Book(context.Background(), "ERROR")
	if errErr == nil || !strings.Contains(errErr.Error(), "500") {
		t.Errorf("期望 500 报错，得到: %v", errErr)
	}
}

func TestDetectProxyAndClient(t *testing.T) {
	// 1. 测试显式代理传入
	c1 := NewClientWithProxy("socks5://127.0.0.1:10808")
	if c1 == nil || c1.httpClient == nil {
		t.Fatal("NewClientWithProxy 创建失败")
	}

	// 2. 测试空代理 (走环境变量兜底)
	c2 := NewClientWithProxy("")
	if c2 == nil || c2.httpClient == nil {
		t.Fatal("NewClientWithProxy(\"\") 创建失败")
	}

	// 3. 测试默认客户端 (自动探测)
	c3 := NewClient()
	if c3 == nil || c3.httpClient == nil {
		t.Fatal("NewClient 创建失败")
	}
}

func TestFetchUserFills(t *testing.T) {
	ts := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req map[string]interface{}
		_ = json.NewDecoder(r.Body).Decode(&req)
		if req["type"] == "userFills" {
			resp := []map[string]interface{}{
				{
					"coin":      "NBIS",
					"px":        "247.70",
					"sz":        "1.27",
					"side":      "B",
					"time":      1727221447000,
					"fee":       "0.012",
					"closedPnl": "0.0",
					"oid":       555533786176,
					"hash":      "0xabc123",
				},
			}
			_ = json.NewEncoder(w).Encode(resp)
			return
		}
		http.Error(w, "bad request", http.StatusBadRequest)
	}))
	defer ts.Close()

	client := &Client{
		httpClient: ts.Client(),
		baseURL:    ts.URL,
	}

	fills, err := client.FetchUserFills(context.Background(), "0xTEST")
	if err != nil {
		t.Fatalf("FetchUserFills 失败: %v", err)
	}
	if len(fills) != 1 {
		t.Fatalf("期望 1 条 fill，得到 %d", len(fills))
	}
	f := fills[0]
	if f.Symbol != "NBIS" || f.Side != "BUY" || f.Price != 247.70 || f.Size != 1.27 {
		t.Errorf("fill 解析字段异常: %+v", f)
	}
}
