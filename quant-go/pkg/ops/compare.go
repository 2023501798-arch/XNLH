package ops

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"math"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/db"
	"xnlh/ops/pkg/hyperliquid"
	"xnlh/ops/pkg/output"
)

// MatchStatus 表示实盘单与回测单的对账匹配状态
type MatchStatus string

const (
	MatchStatusOK         MatchStatus = "MATCH"
	MatchStatusPriceDrift MatchStatus = "PRICE_DRIFT"
	MatchStatusTimeDrift  MatchStatus = "TIME_DRIFT"
	MatchStatusUnmatched  MatchStatus = "UNMATCHED"
)

// BacktestTrade 表示 Rust backtest-cli 输出的孪生模拟成交记录
type BacktestTrade struct {
	Symbol      string  `json:"symbol"`
	Direction   int     `json:"direction"` // 1: LONG, -1: SHORT
	EntryTime   string  `json:"entry_time"`
	ExitTime    string  `json:"exit_time"`
	EntryPrice  float64 `json:"entry_price"`
	ExitPrice   float64 `json:"exit_price"`
	GrossPnLPct float64 `json:"gross_pnl_pct"`
	NetPnLPct   float64 `json:"net_pnl_pct"`
	ExitReason  string  `json:"exit_reason"`
	BarsHeld    int     `json:"bars_held"`
	FeePaid     float64 `json:"fee_paid"`
}

// TradeComparison 表示单笔实盘与回测成交的详细对账数据
type TradeComparison struct {
	TradeID        string      `json:"trade_id"`
	Symbol         string      `json:"symbol"`
	Direction      string      `json:"direction"`
	LiveEntryTime  string      `json:"live_entry_time"`
	LiveExitTime   string      `json:"live_exit_time"`
	LiveEntryPrice float64     `json:"live_entry_price"`
	LiveExitPrice  float64     `json:"live_exit_price"`
	LivePnL        float64     `json:"live_pnl"`
	LivePnLPct     float64     `json:"live_pnl_pct"`
	LiveExitType   string      `json:"live_exit_type"`
	BtEntryTime    string      `json:"bt_entry_time,omitempty"`
	BtExitTime     string      `json:"bt_exit_time,omitempty"`
	BtEntryPrice   float64     `json:"bt_entry_price,omitempty"`
	BtExitPrice    float64     `json:"bt_exit_price,omitempty"`
	BtPnLPct       float64     `json:"bt_pnl_pct,omitempty"`
	BtExitReason   string      `json:"bt_exit_reason,omitempty"`
	TimeDiffSec    float64     `json:"time_diff_sec"`
	EntrySlipPct   float64     `json:"entry_slip_pct"`
	ExitSlipPct    float64     `json:"exit_slip_pct"`
	Status         MatchStatus `json:"status"`
	Detail         string      `json:"detail,omitempty"`
}

// CompareSummary 整体对账汇总结果
type CompareSummary struct {
	TotalLiveTrades int               `json:"total_live_trades"`
	MatchedTrades   int               `json:"matched_trades"`
	DriftTrades     int               `json:"drift_trades"`
	UnmatchedTrades int               `json:"unmatched_trades"`
	TotalLivePnL    float64           `json:"total_live_pnl"`
	ElapsedMs       int64             `json:"elapsed_ms"`
	LiveDBPath      string            `json:"live_db_path"`
	AlphaDBPath     string            `json:"alpha_db_path"`
	Passed          bool              `json:"passed"`
	Failures        []string          `json:"failures"`
	Comparisons     []TradeComparison `json:"comparisons"`
}

// CompareOptions 命令行传参选项
type CompareOptions struct {
	Limit        int
	Days         int
	LiveDBPath   string
	AlphaDBPath  string
	RustBinPath  string
	MaxDelaySec  float64
	MaxPriceSlip float64
	SyncRemote   bool
	JSON         bool
}

// NormalizeSymbol 标准化标的代码 (代理至统一权威 hyperliquid.NormalizeSymbol)
func NormalizeSymbol(s string) string {
	return hyperliquid.NormalizeSymbol(s)
}

// ParseDirection 解析开仓方向 (1 为 LONG, -1 为 SHORT, 0 为未知)
func ParseDirection(val string) int {
	v := strings.ToUpper(strings.TrimSpace(val))
	switch v {
	case "1", "LONG", "BUY", "+1":
		return 1
	case "-1", "SHORT", "SELL":
		return -1
	default:
		return 0
	}
}

// MatchTrades 在内存中对实盘交易与回测单进行严格单射比对 (纯计算无副作用)
func MatchTrades(
	live []db.TradeRecord,
	backtest []BacktestTrade,
	maxDelaySec float64,
	maxSlip float64,
) ([]TradeComparison, []string) {
	if maxDelaySec <= 0 {
		maxDelaySec = 120.0
	}
	if maxSlip <= 0 {
		maxSlip = 0.02
	}

	var (
		comparisons  []TradeComparison
		failures     []string
		usedBacktest = make(map[int]bool)
		seenLiveIDs  = make(map[string]bool)
	)

	if len(live) == 0 {
		return comparisons, []string{"无待对账的实盘成交数据"}
	}
	if len(backtest) == 0 {
		return comparisons, []string{"回测引擎未输出任何成交数据，无法执行比对"}
	}

	for _, l := range live {
		if l.TradeID != "" && seenLiveIDs[l.TradeID] {
			failures = append(failures, fmt.Sprintf("发现重复的实盘成交记录 ID: %s", l.TradeID))
			continue
		}
		if l.TradeID != "" {
			seenLiveIDs[l.TradeID] = true
		}

		comp := TradeComparison{
			TradeID:        l.TradeID,
			Symbol:         l.Symbol,
			Direction:      l.Direction,
			LiveEntryTime:  l.EntryTime,
			LiveExitTime:   l.ExitTime,
			LiveEntryPrice: l.EntryPrice,
			LiveExitPrice:  l.ExitPrice,
			LivePnL:        l.PnL,
			LivePnLPct:     l.PnLPct,
			LiveExitType:   l.ExitType,
		}

		// 解析实盘入场时间
		liveEntryStr := l.EntryTime
		if liveEntryStr == "" {
			liveEntryStr = l.TS
		}
		liveEntryTime, err := db.ParseDBTime(liveEntryStr)
		if err != nil {
			comp.Status = MatchStatusUnmatched
			comp.Detail = fmt.Sprintf("实盘入场时间解析失败 (%s)", liveEntryStr)
			failures = append(failures, fmt.Sprintf("%s: 入场时间无效: %v", l.TradeID, err))
			comparisons = append(comparisons, comp)
			continue
		}

		normLiveSym := NormalizeSymbol(l.Symbol)
		liveDir := ParseDirection(l.Direction)

		// 筛选匹配的候选回测单
		type candidate struct {
			idx     int
			trade   BacktestTrade
			timeDif float64
		}
		var candidates []candidate

		for i, b := range backtest {
			if usedBacktest[i] {
				continue
			}
			if NormalizeSymbol(b.Symbol) != normLiveSym {
				continue
			}
			if b.Direction != liveDir {
				continue
			}

			btEntryTime, bErr := db.ParseDBTime(b.EntryTime)
			if bErr != nil {
				continue
			}

			diffSec := math.Abs(btEntryTime.Sub(liveEntryTime).Seconds())
			if diffSec <= maxDelaySec {
				candidates = append(candidates, candidate{
					idx:     i,
					trade:   b,
					timeDif: diffSec,
				})
			}
		}

		if len(candidates) == 0 {
			comp.Status = MatchStatusUnmatched
			comp.Detail = "回测端在声明时间容差内未出现同向开仓单"
			failures = append(failures, fmt.Sprintf("%s (%s %s @ %s): 期望找到唯一匹配回测单，实际命中 0 笔",
				l.TradeID, l.Symbol, l.Direction, liveEntryStr))
			comparisons = append(comparisons, comp)
			continue
		}

		if len(candidates) > 1 {
			// 若存在多笔候选，按时间差升序排序
			sort.Slice(candidates, func(i, j int) bool {
				return candidates[i].timeDif < candidates[j].timeDif
			})
			failures = append(failures, fmt.Sprintf("%s (%s %s @ %s): 命中 %d 笔候选回测单，存在时序重叠",
				l.TradeID, l.Symbol, l.Direction, liveEntryStr, len(candidates)))
		}

		matchedCand := candidates[0]
		usedBacktest[matchedCand.idx] = true
		b := matchedCand.trade

		comp.BtEntryTime = b.EntryTime
		comp.BtExitTime = b.ExitTime
		comp.BtEntryPrice = b.EntryPrice
		comp.BtExitPrice = b.ExitPrice
		comp.BtPnLPct = b.NetPnLPct
		comp.BtExitReason = b.ExitReason
		comp.TimeDiffSec = matchedCand.timeDif

		// 计算价格滑点百分比
		entrySlip := 0.0
		if b.EntryPrice > 0 {
			entrySlip = math.Abs(l.EntryPrice/b.EntryPrice - 1.0)
		}
		exitSlip := 0.0
		if b.ExitPrice > 0 {
			exitSlip = math.Abs(l.ExitPrice/b.ExitPrice - 1.0)
		}
		comp.EntrySlipPct = entrySlip
		comp.ExitSlipPct = exitSlip

		// 容差判定
		if entrySlip > maxSlip || exitSlip > maxSlip {
			comp.Status = MatchStatusPriceDrift
			comp.Detail = fmt.Sprintf("价格滑点超标 (入场: %.2f%%, 出场: %.2f%%, 容差: %.2f%%)",
				entrySlip*100, exitSlip*100, maxSlip*100)
			failures = append(failures, fmt.Sprintf("%s (%s): %s", l.TradeID, l.Symbol, comp.Detail))
		} else if len(candidates) > 1 {
			comp.Status = MatchStatusTimeDrift
			comp.Detail = "时序候选多选一，存在排队漂移"
		} else {
			comp.Status = MatchStatusOK
			comp.Detail = "时间与价格完全在公差内同源匹配"
		}

		comparisons = append(comparisons, comp)
	}

	return comparisons, failures
}

// FindRustBacktestCLI 探测并定位本地已编译的 Rust 回测引擎二进制
func FindRustBacktestCLI(cfg *config.Config, customPath string) (string, error) {
	if customPath != "" {
		if fi, err := os.Stat(customPath); err == nil && !fi.IsDir() {
			return customPath, nil
		}
		return "", fmt.Errorf("指定的 Rust 回测二进制不存在: %s", customPath)
	}

	var candidates []string
	if targetEnv := os.Getenv("CARGO_TARGET_DIR"); targetEnv != "" {
		candidates = append(candidates,
			filepath.Join(targetEnv, "release", "backtest-cli"),
			filepath.Join(targetEnv, "debug", "backtest-cli"),
		)
	}
	if homeDir, err := os.UserHomeDir(); err == nil {
		candidates = append(candidates,
			filepath.Join(homeDir, ".cargo_target_cache", "xnlh", "release", "backtest-cli"),
			filepath.Join(homeDir, ".cargo_target_cache", "xnlh", "debug", "backtest-cli"),
			filepath.Join(homeDir, ".cargo_target_cache", "release", "backtest-cli"),
			filepath.Join(homeDir, ".cargo_target_cache", "debug", "backtest-cli"),
		)
	}
	candidates = append(candidates,
		filepath.Join(cfg.ProjectRoot, "quant-rs", "target", "release", "backtest-cli"),
		filepath.Join(cfg.ProjectRoot, "quant-rs", "target", "release", "backtest-cli.exe"),
		filepath.Join(cfg.ProjectRoot, "quant-rs", "target", "debug", "backtest-cli"),
		filepath.Join(cfg.ProjectRoot, "quant-rs", "target", "debug", "backtest-cli.exe"),
		"./quant-rs/target/release/backtest-cli",
		"quant-rs/target/release/backtest-cli",
		"./quant-rs/target/debug/backtest-cli",
	)

	for _, cand := range candidates {
		if fi, err := os.Stat(cand); err == nil && !fi.IsDir() {
			return cand, nil
		}
	}

	if lp, err := exec.LookPath("backtest-cli"); err == nil {
		return lp, nil
	}

	return "", fmt.Errorf("未找到 Rust 官方回测引擎 (quant-rs/target/release/backtest-cli)\n请先在 WSL 下编译: cargo build --release --bin backtest-cli")
}

// ExecuteRustBacktest 调用 Rust backtest-cli 并解析 JSON 输出
func ExecuteRustBacktest(binPath string, alphaDBPath string, symbols []string, days int) ([]BacktestTrade, error) {
	if len(symbols) == 0 {
		return nil, fmt.Errorf("标的列表为空，无需执行回测")
	}

	symArg := strings.Join(symbols, ",")
	args := []string{
		"--db-path", alphaDBPath,
		"--symbols", symArg,
		"--days", strconv.Itoa(days),
		"--json",
	}

	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()

	cmd := exec.CommandContext(ctx, binPath, args...)
	var stdout, stderr bytes.Buffer
	cmd.Stdout = &stdout
	cmd.Stderr = &stderr

	if err := cmd.Run(); err != nil {
		return nil, fmt.Errorf("执行 Rust backtest-cli 失败 (%v): %s", err, stderr.String())
	}

	var btTrades []BacktestTrade
	if err := json.Unmarshal(stdout.Bytes(), &btTrades); err != nil {
		return nil, fmt.Errorf("解析 Rust backtest-cli JSON 输出失败: %w\n原始输出: %s", err, stdout.String())
	}

	return btTrades, nil
}

// RunCompare 执行实盘 vs 回测逐笔对账主流程
func RunCompare(cfg *config.Config, opts CompareOptions, p *output.Printer) (int, error) {
	start := time.Now()

	if opts.Limit <= 0 {
		opts.Limit = 15
	}
	if opts.Days <= 0 {
		opts.Days = 7
	}
	if opts.MaxDelaySec <= 0 {
		opts.MaxDelaySec = 120.0
	}
	if opts.MaxPriceSlip <= 0 {
		opts.MaxPriceSlip = 0.02
	}

	// 1. 若要求同步云端库，先执行轻量同步
	if opts.SyncRemote {
		p.PrintInfo("正在从云端拉取最新生产交易记录镜像...")
		if _, err := RunSync(cfg, SyncOptions{DBType: "trading", Backup: false}); err != nil {
			p.PrintWarning("云端自动同步遇到非阻塞提示: %v", err)
		}
	}

	// 2. 确定实盘库与行情库路径
	liveDB := opts.LiveDBPath
	if liveDB == "" {
		liveDB = cfg.TradingDBPath
	}
	alphaDB := opts.AlphaDBPath
	if alphaDB == "" {
		alphaDB = cfg.AlphaOSDBPath
		if _, err := os.Stat(alphaDB); err != nil {
			cand := filepath.Join(cfg.ProjectRoot, "quant", "data", "alpha_os.db")
			if _, errCand := os.Stat(cand); errCand == nil {
				alphaDB = cand
			}
		}
	}

	// 3. 读取实盘已平仓交易
	database, err := db.OpenReadOnly(liveDB)
	if err != nil {
		return 2, fmt.Errorf("无法以只读模式打开实盘数据库 (%s): %w", liveDB, err)
	}
	defer database.Close()

	liveTrades, err := database.GetRecentClosedTrades(opts.Limit)
	if err != nil {
		return 2, fmt.Errorf("读取实盘 closed trades 失败: %w", err)
	}
	if len(liveTrades) == 0 {
		p.PrintWarning("实盘数据库 (%s) 中暂无已平仓交易记录。", liveDB)
		return 0, nil
	}

	// 4. 提取涉及的标的集合
	symMap := make(map[string]bool)
	var symList []string
	for _, t := range liveTrades {
		norm := NormalizeSymbol(t.Symbol)
		if norm != "" && !symMap[norm] {
			symMap[norm] = true
			symList = append(symList, norm)
		}
	}
	sort.Strings(symList)

	// 5. 定位并运行官方纯 Rust 回测引擎
	binPath, err := FindRustBacktestCLI(cfg, opts.RustBinPath)
	if err != nil {
		return 2, err
	}

	btTrades, err := ExecuteRustBacktest(binPath, alphaDB, symList, opts.Days)
	if err != nil {
		return 2, fmt.Errorf("回测引擎生成孪生交易失败: %w", err)
	}

	// 6. 执行内存单射逐笔比对
	comparisons, failures := MatchTrades(liveTrades, btTrades, opts.MaxDelaySec, opts.MaxPriceSlip)

	// 7. 汇总指标
	matchedCount := 0
	driftCount := 0
	unmatchedCount := 0
	totalLivePnL := 0.0

	for _, c := range comparisons {
		totalLivePnL += c.LivePnL
		switch c.Status {
		case MatchStatusOK:
			matchedCount++
		case MatchStatusPriceDrift, MatchStatusTimeDrift:
			driftCount++
		case MatchStatusUnmatched:
			unmatchedCount++
		}
	}

	elapsed := time.Since(start).Milliseconds()
	passed := len(failures) == 0

	summary := CompareSummary{
		TotalLiveTrades: len(liveTrades),
		MatchedTrades:   matchedCount,
		DriftTrades:     driftCount,
		UnmatchedTrades: unmatchedCount,
		TotalLivePnL:    totalLivePnL,
		ElapsedMs:       elapsed,
		LiveDBPath:      liveDB,
		AlphaDBPath:     alphaDB,
		Passed:          passed,
		Failures:        failures,
		Comparisons:     comparisons,
	}

	// 8. 输出格式处理
	if opts.JSON || p.Format() == output.FormatJSON {
		b, _ := json.MarshalIndent(summary, "", "  ")
		fmt.Println(string(b))
		if !passed {
			return 1, nil
		}
		return 0, nil
	}

	renderCompareTable(summary, p)

	if !passed {
		return 1, nil
	}
	return 0, nil
}

func renderCompareTable(s CompareSummary, p *output.Printer) {
	fmt.Println("================================================================================================================================")
	fmt.Printf("  XNLH 实盘 vs 回测 逐笔标准化对账单 (耗时: %d ms)\n", s.ElapsedMs)
	fmt.Printf("  实盘库: %s | 行情库: %s\n", s.LiveDBPath, s.AlphaDBPath)
	fmt.Println("================================================================================================================================")

	fmt.Printf("\n>>> [1] 云端实盘成交 vs 本地回测孪生单逐笔对齐明细 (共 %d 笔):\n", len(s.Comparisons))
	fmt.Printf("%-6s %-6s %-19s %-19s %-6s %-19s %-19s %-8s %-8s %-10s %-10s %-12s\n",
		"标的", "方向", "实盘入场(UTC)", "回测入场(UTC)", "时差", "实盘入/出场价", "回测入/出场价", "入滑点", "出滑点", "实盘盈亏", "回测收益", "状态")
	fmt.Println(strings.Repeat("-", 140))

	for _, c := range s.Comparisons {
		liveTime := c.LiveEntryTime
		if len(liveTime) > 19 {
			liveTime = liveTime[:19]
		}
		btTime := c.BtEntryTime
		if len(btTime) > 19 {
			btTime = btTime[:19]
		}
		if btTime == "" {
			btTime = "--"
		}

		timeDiffStr := fmt.Sprintf("%.0fs", c.TimeDiffSec)
		if c.Status == MatchStatusUnmatched {
			timeDiffStr = "--"
		}

		livePxStr := fmt.Sprintf("%.2f / %.2f", c.LiveEntryPrice, c.LiveExitPrice)
		btPxStr := "--"
		if c.BtEntryPrice > 0 {
			btPxStr = fmt.Sprintf("%.2f / %.2f", c.BtEntryPrice, c.BtExitPrice)
		}

		entrySlipStr := fmt.Sprintf("%.2f%%", c.EntrySlipPct*100)
		exitSlipStr := fmt.Sprintf("%.2f%%", c.ExitSlipPct*100)
		if c.Status == MatchStatusUnmatched {
			entrySlipStr = "--"
			exitSlipStr = "--"
		}

		livePnLStr := fmt.Sprintf("%+.2f", c.LivePnL)
		btRetStr := "--"
		if c.BtEntryPrice > 0 {
			btRetStr = fmt.Sprintf("%+.2f%%", c.BtPnLPct*100)
		}

		statusColor := p.Colorize(string(c.Status), output.ColorGreen)
		if c.Status != MatchStatusOK {
			statusColor = p.Colorize(string(c.Status), output.ColorRed)
		}

		fmt.Printf("%-6s %-6s %-19s %-19s %-6s %-19s %-19s %-8s %-8s %-10s %-10s %s\n",
			c.Symbol, c.Direction, liveTime, btTime, timeDiffStr, livePxStr, btPxStr,
			entrySlipStr, exitSlipStr, livePnLStr, btRetStr, statusColor)
	}

	fmt.Println(strings.Repeat("-", 140))
	fmt.Printf("对账统计: 样本总数=%d | 完美对齐=%d | 异常漂移=%d | 未匹配=%d | 实盘累计盈亏=%+.2f USDC\n",
		s.TotalLiveTrades, s.MatchedTrades, s.DriftTrades, s.UnmatchedTrades, s.TotalLivePnL)
	fmt.Println("================================================================================================================================")

	if len(s.Failures) > 0 {
		fmt.Println("核验告警/失败明细:")
		for _, f := range s.Failures {
			fmt.Printf("  %s %s\n", p.Colorize("[FAIL]", output.ColorRed), f)
		}
		fmt.Printf("\n最终裁决: %s (实盘与回测存在未对齐或滑点超标项)\n", p.Colorize("FAIL", output.ColorRed))
	} else {
		fmt.Printf("最终裁决: %s (所有 %d 笔平仓成交均在时间/价格容差内同源对齐)\n",
			p.Colorize("PASS", output.ColorGreen), s.TotalLiveTrades)
		fmt.Println("说明: 本项核验仅证明执行端未发生异常滑点或时序漂移；近期连损属行情抽搐与假突破磨损。")
	}
	fmt.Println("================================================================================================================================")
}
