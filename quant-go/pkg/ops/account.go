package ops

import (
	"context"
	"fmt"
	"os"
	"os/signal"
	"strings"
	"syscall"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/hyperliquid"
	"xnlh/ops/pkg/output"
)

// AccountOptions 包含账户审计选项
type AccountOptions struct {
	SubCommand    string // "summary", "positions", "orders", "fills"
	Watch         bool   // 持续流式刷新
	WatchInterval time.Duration
	Limit         int // fills 查询上限
}

// RunAccount 保持向下兼容调用
func RunAccount(ctx context.Context, cfg *config.Config, asJSON bool) error {
	fmtType := output.FormatTable
	if asJSON {
		fmtType = output.FormatJSON
	}
	p := output.NewPrinter(os.Stdout, os.Stderr, fmtType, false, false, false)
	return RunAccountWithOptions(ctx, cfg, p, AccountOptions{SubCommand: "summary"})
}

// RunAccountWithOptions 生产级只读全 DEX 账户事实审计器 (第五轮)
func RunAccountWithOptions(ctx context.Context, cfg *config.Config, p *output.Printer, opts AccountOptions) error {
	if cfg.AccountAddress == "" {
		return fmt.Errorf("未配置账户地址。请在 .env 中设置 HL_MASTER_ADDRESS=0x... 或通过 --account 0x... 传入")
	}

	if opts.SubCommand == "" {
		opts.SubCommand = "summary"
	}
	if opts.WatchInterval <= 0 {
		opts.WatchInterval = 3 * time.Second
	}
	if opts.Limit <= 0 {
		opts.Limit = 15
	}

	// 1. 单次查询模式
	if !opts.Watch {
		return executeAccountQuery(ctx, cfg, p, opts)
	}

	// 2. Watch 实时刷新模式 (终端只读驾驶舱)
	ticker := time.NewTicker(opts.WatchInterval)
	defer ticker.Stop()

	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, os.Interrupt, syscall.SIGTERM)
	defer signal.Stop(sigCh)

	// 首次立即执行
	_ = executeAccountQuery(ctx, cfg, p, opts)

	for {
		select {
		case <-sigCh:
			p.PrintInfo("\n[已退出 watch 模式]\n")
			return nil
		case <-ctx.Done():
			return ctx.Err()
		case <-ticker.C:
			// 清屏并光标归位 (仅在非 JSON 模式下清屏)
			if p.Format() != output.FormatJSON {
				fmt.Print("\033[H\033[2J")
			}
			if err := executeAccountQuery(ctx, cfg, p, opts); err != nil {
				p.PrintError("刷新失败: %v", err)
			}
		}
	}
}

func executeAccountQuery(ctx context.Context, cfg *config.Config, p *output.Printer, opts AccountOptions) error {
	start := time.Now()
	hlClient := hyperliquid.NewClient()

	switch strings.ToLower(opts.SubCommand) {
	case "positions":
		positions, err := hlClient.FetchAllPositions(ctx, cfg.AccountAddress)
		if err != nil {
			return fmt.Errorf("持仓查询失败: %w", err)
		}
		duration := time.Since(start).Milliseconds()
		if p.Format() == output.FormatJSON {
			return p.PrintJSON(map[string]interface{}{
				"account":    cfg.AccountAddress,
				"latency_ms": duration,
				"positions":  positions,
			})
		}
		printPositionsTable(cfg.AccountAddress, positions, duration, p)
		return nil

	case "orders":
		orders, err := hlClient.FetchAllOpenTriggerOrders(ctx, cfg.AccountAddress)
		if err != nil {
			return fmt.Errorf("挂单查询失败: %w", err)
		}
		duration := time.Since(start).Milliseconds()
		if p.Format() == output.FormatJSON {
			return p.PrintJSON(map[string]interface{}{
				"account":    cfg.AccountAddress,
				"latency_ms": duration,
				"orders":     orders,
			})
		}
		printOrdersTable(cfg.AccountAddress, orders, duration, p)
		return nil

	case "fills":
		fills, err := hlClient.FetchUserFills(ctx, cfg.AccountAddress)
		if err != nil {
			return fmt.Errorf("成交历史查询失败: %w", err)
		}
		if len(fills) > opts.Limit {
			fills = fills[:opts.Limit]
		}
		duration := time.Since(start).Milliseconds()
		if p.Format() == output.FormatJSON {
			return p.PrintJSON(map[string]interface{}{
				"account":    cfg.AccountAddress,
				"latency_ms": duration,
				"fills":      fills,
			})
		}
		printFillsTable(cfg.AccountAddress, fills, duration, p)
		return nil

	default: // "summary"
		summary, err := hlClient.FetchAccountSummary(ctx, cfg.AccountAddress)
		if err != nil {
			return fmt.Errorf("账户总览查询失败: %w", err)
		}
		if p.Format() == output.FormatJSON {
			return p.PrintJSON(summary)
		}
		printAccountSummary(cfg.AccountAddress, summary, p)
		return nil
	}
}

func printAccountSummary(account string, s *hyperliquid.AccountSummary, p *output.Printer) {
	p.PrintInfo("\n=== XNLH 链上全 DEX 账户审计 (耗时: %d ms, 零私钥) ===\n", s.LatencyMs)
	p.PrintInfo("账户地址: %s | 时间: %s UTC\n\n", account, s.QueryTime.Format("2006-01-02 15:04:05"))

	p.PrintInfo("1. 资产总览\n")
	p.PrintInfo("  • 账户总值 (Account Value):    $%.2f USDC [%s]\n", s.AccountValue, s.BalanceSource)
	p.PrintInfo("  • 已用保证金 (Margin Used):     $%.2f USDC\n", s.TotalMarginUsed)
	p.PrintInfo("  • 可提取金额 (Withdrawable):    $%.2f USDC\n", s.Withdrawable)

	p.PrintInfo("\n2. 全 DEX 活跃持仓 (共 %d 笔)\n", len(s.Positions))
	if len(s.Positions) == 0 {
		p.PrintInfo("  %s 链上当前空仓 (0 活跃持仓)\n", p.PrintStatusTag(output.StatusOK))
	} else {
		for _, pos := range s.Positions {
			dexStr := "main"
			if pos.DEX != "" {
				dexStr = pos.DEX
			}
			pnlTag := fmt.Sprintf("%+.2f USDC", pos.Unrealized)
			p.PrintInfo("  • %-10s %-5s size=%-8.4f entry=%.4f  未结盈亏=%-12s (DEX: %s)\n",
				pos.Symbol, pos.Side, pos.Size, pos.EntryPx, pnlTag, dexStr)
		}
	}

	p.PrintInfo("\n3. 全 DEX 未成交保护单 (共 %d 笔)\n", len(s.OpenOrders))
	if len(s.OpenOrders) == 0 {
		p.PrintInfo("  • 当前无活跃保护挂单\n")
	} else {
		for _, o := range s.OpenOrders {
			dexStr := "main"
			if o.DEX != "" {
				dexStr = o.DEX
			}
			cloidStr := ""
			if o.Cloid != "" {
				cloidStr = " CLOID=" + o.Cloid
			}
			p.PrintInfo("  • %-10s trigger=%.4f  OID=%-10d (条件: %s | DEX: %s%s)\n",
				o.Symbol, o.TriggerPx, o.OID, o.TriggerCondition, dexStr, cloidStr)
		}
	}

	p.PrintInfo("\n" + strings.Repeat("-", 65) + "\n")
	p.PrintInfo("审计完毕，全 11 个 DEX 扫描完成。\n\n")
}

func printPositionsTable(account string, positions []hyperliquid.OnchainPosition, duration int64, p *output.Printer) {
	p.PrintInfo("\n=== XNLH 全 DEX 活跃持仓清单 (共 %d 笔 | 耗时: %d ms) ===\n", len(positions), duration)
	p.PrintInfo("账户: %s\n\n", account)

	if len(positions) == 0 {
		p.PrintInfo("  %s 链上当前空仓 (0 活跃持仓)\n\n", p.PrintStatusTag(output.StatusOK))
		return
	}

	p.PrintInfo("%-10s %-6s %-6s %-12s %-12s %-14s %-10s\n",
		"标的", "DEX", "方向", "持仓量", "开仓均价", "未结盈亏", "杠杆")
	p.PrintInfo(strings.Repeat("-", 75) + "\n")

	for _, pos := range positions {
		dexStr := "main"
		if pos.DEX != "" {
			dexStr = pos.DEX
		}
		pnlStr := fmt.Sprintf("%+.2f USDC", pos.Unrealized)
		levStr := fmt.Sprintf("%.0fx", pos.Leverage)
		if pos.Leverage <= 0 {
			levStr = "cross"
		}
		p.PrintInfo("%-10s %-6s %-6s %-12.4f %-12.4f %-14s %-10s\n",
			pos.Symbol, dexStr, pos.Side, pos.Size, pos.EntryPx, pnlStr, levStr)
	}
	p.PrintInfo("\n")
}

func printOrdersTable(account string, orders []hyperliquid.TriggerOrder, duration int64, p *output.Printer) {
	p.PrintInfo("\n=== XNLH 全 DEX 未成交保护单 (共 %d 笔 | 耗时: %d ms) ===\n", len(orders), duration)
	p.PrintInfo("账户: %s\n\n", account)

	if len(orders) == 0 {
		p.PrintInfo("  • 当前无未成交挂单\n\n")
		return
	}

	p.PrintInfo("%-10s %-6s %-16s %-12s %-14s %-18s\n",
		"标的", "DEX", "触发条件", "触发价", "OID", "CLOID")
	p.PrintInfo(strings.Repeat("-", 80) + "\n")

	for _, o := range orders {
		dexStr := "main"
		if o.DEX != "" {
			dexStr = o.DEX
		}
		cloid := o.Cloid
		if len(cloid) > 16 {
			cloid = cloid[:14] + ".."
		}
		p.PrintInfo("%-10s %-6s %-16s %-12.4f %-14d %-18s\n",
			o.Symbol, dexStr, o.TriggerCondition, o.TriggerPx, o.OID, cloid)
	}
	p.PrintInfo("\n")
}

func printFillsTable(account string, fills []hyperliquid.UserFill, duration int64, p *output.Printer) {
	p.PrintInfo("\n=== XNLH 最近链上成交回报 (最新 %d 笔 | 耗时: %d ms) ===\n", len(fills), duration)
	p.PrintInfo("账户: %s\n\n", account)

	if len(fills) == 0 {
		p.PrintInfo("  • 无历史成交回报\n\n")
		return
	}

	p.PrintInfo("%-20s %-8s %-6s %-12s %-12s %-12s %-12s\n",
		"时间 (UTC)", "标的", "方向", "成交价", "成交量", "手续费", "平仓盈亏")
	p.PrintInfo(strings.Repeat("-", 88) + "\n")

	for _, f := range fills {
		tsStr := f.Time.Format("2006-01-02 15:04:05")
		feeStr := fmt.Sprintf("%.4f", f.Fee)
		pnlStr := fmt.Sprintf("%+.2f", f.ClosedPnL)
		p.PrintInfo("%-20s %-8s %-6s %-12.4f %-12.4f %-12s %-12s\n",
			tsStr, f.Symbol, f.Side, f.Price, f.Size, feeStr, pnlStr)
	}
	p.PrintInfo("\n")
}
