package ops

import (
	"context"
	"database/sql"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/hyperliquid"
)

// LiquidityOptions 流动性探针参数
type LiquidityOptions struct {
	Symbols        string  // 逗号分隔的标的代码 (为空自动取当前池或 TRADING 标的)
	MaxSpreadBps   float64 // 买卖价差上限 (bps，默认 20.0)
	MinDepthUSD    float64 // 前 N 档买/卖累计名义价值下限 (USD，默认 2000.0)
	TakerUSD       float64 // 滑点模拟买单规模 (USD，默认 1000.0)
	MaxSlippagePct float64 // 有效滑点上限 (%%，默认 0.15)
	DepthLevels    int     // 统计档位数 (默认 5)
	OutputJSON     string  // 白名单落地路径 (可选)
	AsJSON         bool    // 控制台输出 JSON 格式
}

// LiquidityResult 单标的流动性审计结果
type LiquidityResult struct {
	Symbol      string   `json:"symbol"`
	HLCoin      string   `json:"hl_coin"`
	MidPx       float64  `json:"mid_px"`
	SpreadBps   float64  `json:"spread_bps"`
	BidDepthUSD float64  `json:"bid_depth_usd"`
	AskDepthUSD float64  `json:"ask_depth_usd"`
	SlippagePct *float64 `json:"slippage_pct"`
	Status      string   `json:"status"` // PASS, FAIL, ERROR, SKIP
	Reason      string   `json:"reason"`
}

// RunLiquidity 执行 L2 订单簿深度与滑点穿透探针
func RunLiquidity(ctx context.Context, cfg *config.Config, opts LiquidityOptions) (int, error) {
	if opts.MaxSpreadBps <= 0 {
		opts.MaxSpreadBps = 20.0
	}
	if opts.MinDepthUSD <= 0 {
		opts.MinDepthUSD = 2000.0
	}
	if opts.TakerUSD <= 0 {
		opts.TakerUSD = 1000.0
	}
	if opts.MaxSlippagePct <= 0 {
		opts.MaxSlippagePct = 0.15
	}
	if opts.DepthLevels <= 0 {
		opts.DepthLevels = 5
	}

	root := cfg.ProjectRoot

	// 1. 获取待审计标的列表
	symbols := parseOrResolveSymbols(root, cfg.TradingDBPath, opts.Symbols)
	if len(symbols) == 0 {
		return 1, fmt.Errorf("未找到待审计标的 (请通过 --symbols 指定或确认数据库包含有效池标的)")
	}

	// 2. 加载符号映射器 (hl_meta.json)
	metaMap := loadMetaMap(filepath.Join(root, "quant", "data", "hl_meta.json"))

	client := hyperliquid.NewClient()

	var results []LiquidityResult
	hasFailure := false

	// 3. 逐个/微并发拉取并审计
	for i, sym := range symbols {
		if i > 0 {
			time.Sleep(100 * time.Millisecond) // 标的间节流保护
		}

		coin := resolveCoin(sym, metaMap)
		res := LiquidityResult{
			Symbol: sym,
			HLCoin: coin,
			Status: "SKIP",
		}

		book, err := client.GetL2Book(ctx, coin)
		if err != nil {
			res.Status = "ERROR"
			res.Reason = fmt.Sprintf("API 失败: %v", err)
			results = append(results, res)
			hasFailure = true
			continue
		}

		if len(book.Bids) == 0 || len(book.Asks) == 0 || book.BestBid <= 0 || book.BestAsk <= 0 {
			res.Status = "ERROR"
			res.Reason = "盘口为空或价格异常"
			results = append(results, res)
			hasFailure = true
			continue
		}

		res.MidPx = (book.BestBid + book.BestAsk) / 2.0
		res.SpreadBps = book.SpreadBps
		res.BidDepthUSD = topNotional(book.Bids, opts.DepthLevels)
		res.AskDepthUSD = topNotional(book.Asks, opts.DepthLevels)

		slip, slipOk := estimateSlippage(book.Asks, book.BestAsk, opts.TakerUSD)
		if slipOk {
			res.SlippagePct = &slip
		}

		var fails []string
		if res.SpreadBps > opts.MaxSpreadBps {
			fails = append(fails, fmt.Sprintf("spread %.1fbps > %.1fbps", res.SpreadBps, opts.MaxSpreadBps))
		}
		if res.BidDepthUSD < opts.MinDepthUSD {
			fails = append(fails, fmt.Sprintf("bid深度 $%.0f < $%.0f", res.BidDepthUSD, opts.MinDepthUSD))
		}
		if res.AskDepthUSD < opts.MinDepthUSD {
			fails = append(fails, fmt.Sprintf("ask深度 $%.0f < $%.0f", res.AskDepthUSD, opts.MinDepthUSD))
		}
		if !slipOk {
			fails = append(fails, fmt.Sprintf("卖单深度吃不满 $%.0f", opts.TakerUSD))
		} else if slip > opts.MaxSlippagePct {
			fails = append(fails, fmt.Sprintf("滑点 %.4f%% > %.2f%%", slip, opts.MaxSlippagePct))
		}

		if len(fails) == 0 {
			res.Status = "PASS"
		} else {
			res.Status = "FAIL"
			res.Reason = strings.Join(fails, "; ")
			hasFailure = true
		}

		results = append(results, res)
	}

	// 4. 输出展示
	if opts.AsJSON {
		b, _ := json.MarshalIndent(results, "", "  ")
		fmt.Println(string(b))
	} else {
		printLiquidityTable(results, opts)
	}

	// 5. 若指定落盘白名单
	if opts.OutputJSON != "" {
		if err := saveWhitelist(filepath.Join(root, opts.OutputJSON), results, opts); err != nil {
			fmt.Fprintf(os.Stderr, "!! 落地白名单失败: %v\n", err)
		} else {
			fmt.Printf("  [OK] PASS 标的白名单已保存至: %s\n", opts.OutputJSON)
		}
	}

	if hasFailure {
		return 1, nil
	}
	return 0, nil
}

func topNotional(levels []hyperliquid.L2Level, n int) float64 {
	var total float64
	for i, l := range levels {
		if i >= n {
			break
		}
		total += l.Px * l.Sz
	}
	return total
}

func estimateSlippage(asks []hyperliquid.L2Level, bestAsk float64, takerUSD float64) (float64, bool) {
	if len(asks) == 0 || bestAsk <= 0 || takerUSD <= 0 {
		return 0, false
	}

	remaining := takerUSD
	cost := 0.0
	qty := 0.0

	for _, l := range asks {
		if l.Px <= 0 || l.Sz <= 0 {
			continue
		}
		needSz := remaining / l.Px
		takeSz := l.Sz
		if needSz < takeSz {
			takeSz = needSz
		}

		cost += takeSz * l.Px
		qty += takeSz
		remaining -= takeSz * l.Px

		if remaining <= 1e-9 {
			break
		}
	}

	if remaining > 1e-9 || qty <= 0 {
		return 0, false // 卖单深度吃不满 takerUSD
	}

	vwap := cost / qty
	slipPct := ((vwap - bestAsk) / bestAsk) * 100.0
	return slipPct, true
}

func parseOrResolveSymbols(root, tradingDB string, raw string) []string {
	if raw != "" {
		parts := strings.Split(raw, ",")
		var out []string
		for _, p := range parts {
			p = strings.TrimSpace(strings.ToUpper(p))
			if p != "" {
				out = append(out, p)
			}
		}
		return out
	}

	// 优先从 trading_log.db 的 pool_symbols 读
	if tradingDB != "" {
		db, err := sql.Open("sqlite", fmt.Sprintf("file:%s?mode=ro", filepath.ToSlash(tradingDB)))
		if err == nil {
			rows, qErr := db.Query("SELECT symbol FROM pool_symbols ORDER BY symbol;")
			if qErr == nil {
				var syms []string
				for rows.Next() {
					var s string
					if err := rows.Scan(&s); err == nil && s != "" {
						syms = append(syms, strings.TrimSpace(strings.ToUpper(s)))
					}
				}
				rows.Close()
				db.Close()
				if len(syms) > 0 {
					return syms
				}
			} else {
				db.Close()
			}
		}
	}

	// 回落从 universe.db 读
	uDB := filepath.Join(root, "quant", "universe", "universe.db")
	db, err := sql.Open("sqlite", fmt.Sprintf("file:%s?mode=ro", filepath.ToSlash(uDB)))
	if err == nil {
		defer db.Close()
		rows, qErr := db.Query("SELECT symbol FROM symbols WHERE status='TRADING' ORDER BY symbol;")
		if qErr == nil {
			defer rows.Close()
			var syms []string
			for rows.Next() {
				var s string
				if err := rows.Scan(&s); err == nil && s != "" {
					syms = append(syms, strings.TrimSpace(strings.ToUpper(s)))
				}
			}
			return syms
		}
	}

	return []string{"BTC", "ETH", "ARM", "NBIS", "SAMSUNG"}
}

var crossAliases = map[string]string{
	"SAMSUNG":     "xyz:SMSN",
	"SAMSUNGUSDT": "xyz:SMSN",
	"SMSN":        "xyz:SMSN",
	"SKHYNIX":     "xyz:SKHX",
	"SKHYNIXUSDT": "xyz:SKHX",
	"SKHX":        "xyz:SKHX",
}

func loadMetaMap(metaPath string) map[string]string {
	res := make(map[string]string)
	data, err := os.ReadFile(metaPath)
	if err != nil {
		return res
	}

	var raw struct {
		Symbols map[string]struct {
			Name    string `json:"name"`
			APIName string `json:"api_name"`
			Dex     string `json:"dex"`
		} `json:"symbols"`
	}

	if err := json.Unmarshal(data, &raw); err != nil {
		return res
	}

	for _, s := range raw.Symbols {
		clean := strings.ToUpper(strings.TrimPrefix(s.Name, "XYZ-"))
		res[clean] = s.APIName
		res[strings.ToUpper(s.Name)] = s.APIName
	}
	return res
}

func resolveCoin(sym string, metaMap map[string]string) string {
	upper := strings.ToUpper(strings.TrimSpace(sym))
	if target, ok := crossAliases[upper]; ok {
		return target
	}
	if strings.Contains(sym, ":") {
		return sym
	}
	if target, ok := metaMap[upper]; ok && target != "" {
		return target
	}
	// 常见主流 Crypto
	if upper == "BTC" || upper == "ETH" || upper == "SOL" {
		return upper
	}
	// 默认假定股票走 HIP-2 前缀 xyz:
	return fmt.Sprintf("xyz:%s", upper)
}

func printLiquidityTable(results []LiquidityResult, opts LiquidityOptions) {
	fmt.Printf("\n=== Hyperliquid 标的流动性与深度审计 (共 %d 只标的) ===\n", len(results))
	fmt.Printf("门禁: spread<=%.1fbps | 前%d档深度>=$%.0f | $%.0f吃单滑点<=%.2f%%\n",
		opts.MaxSpreadBps, opts.DepthLevels, opts.MinDepthUSD, opts.TakerUSD, opts.MaxSlippagePct)
	fmt.Println("------------------------------------------------------------------------------------------------------")
	fmt.Printf("%-10s %-12s %10s %10s %12s %12s %10s  %-6s %s\n",
		"标的", "HL Coin", "现价", "价差bps", "买深$", "卖深$", "滑点%", "判定", "备注")
	fmt.Println("------------------------------------------------------------------------------------------------------")

	passCnt, failCnt, errCnt := 0, 0, 0
	for _, r := range results {
		slipStr := "--"
		if r.SlippagePct != nil {
			slipStr = fmt.Sprintf("%.4f%%", *r.SlippagePct)
		}
		midStr := "--"
		if r.MidPx > 0 {
			midStr = fmt.Sprintf("%.2f", r.MidPx)
		}
		spreadStr := "--"
		if r.SpreadBps > 0 {
			spreadStr = fmt.Sprintf("%.1f", r.SpreadBps)
		}

		statusColor := ""
		if r.Status == "PASS" {
			statusColor = colorGreen
			passCnt++
		} else if r.Status == "FAIL" {
			statusColor = colorRed
			failCnt++
		} else {
			statusColor = colorYellow
			errCnt++
		}

		fmt.Printf("%-10s %-12s %10s %10s %12.0f %12.0f %10s  %s%-6s%s %s\n",
			r.Symbol, r.HLCoin, midStr, spreadStr, r.BidDepthUSD, r.AskDepthUSD, slipStr,
			statusColor, r.Status, colorReset, r.Reason)
	}
	fmt.Println("------------------------------------------------------------------------------------------------------")
	fmt.Printf("汇总: PASS %d / FAIL %d / ERROR %d\n\n", passCnt, failCnt, errCnt)
}

func saveWhitelist(outPath string, results []LiquidityResult, opts LiquidityOptions) error {
	var passed []LiquidityResult
	for _, r := range results {
		if r.Status == "PASS" {
			passed = append(passed, r)
		}
	}

	payload := map[string]interface{}{
		"generated_utc": time.Now().UTC().Format(time.RFC3339),
		"source":        "xnlh-ctl liquidity (T-OPS-02)",
		"gates": map[string]interface{}{
			"max_spread_bps":   opts.MaxSpreadBps,
			"min_depth_usd":    opts.MinDepthUSD,
			"depth_levels":     opts.DepthLevels,
			"taker_usd":        opts.TakerUSD,
			"max_slippage_pct": opts.MaxSlippagePct,
		},
		"total_audited": len(results),
		"pass_count":    len(passed),
		"passed":        passed,
	}

	data, err := json.MarshalIndent(payload, "", "  ")
	if err != nil {
		return err
	}

	if err := os.MkdirAll(filepath.Dir(outPath), 0755); err != nil {
		return err
	}
	return os.WriteFile(outPath, data, 0644)
}
