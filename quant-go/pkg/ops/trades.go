package ops

import (
	"encoding/json"
	"fmt"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/db"
)

// TradesSummary 交易汇总数据
type TradesSummary struct {
	Count       int              `json:"count"`
	TotalPnL    float64          `json:"total_pnl"`
	TotalFees   float64          `json:"total_fees"`
	WinCount    int              `json:"win_count"`
	LossCount   int              `json:"loss_count"`
	WinRate     float64          `json:"win_rate"`
	Trades      []db.TradeRecord `json:"trades"`
}

// RunTrades 获取最近平仓成交与对账快照 (替代 compare_trades.py)
func RunTrades(cfg *config.Config, limit int, asJSON bool) error {
	start := time.Now()

	database, err := db.OpenReadOnly(cfg.TradingDBPath)
	if err != nil {
		return fmt.Errorf("打开本地数据库失败 (%s): %w", cfg.TradingDBPath, err)
	}
	defer database.Close()

	trades, err := database.GetRecentTrades(limit)
	if err != nil {
		return fmt.Errorf("读取 trades 失败: %w", err)
	}

	var totalPnL, totalFees float64
	winCount := 0
	lossCount := 0

	for _, t := range trades {
		totalPnL += t.PnL
		totalFees += t.FeeTotal
		if t.PnL > 0 {
			winCount++
		} else if t.PnL < 0 {
			lossCount++
		}
	}

	winRate := 0.0
	if len(trades) > 0 {
		winRate = float64(winCount) / float64(len(trades)) * 100.0
	}

	summary := TradesSummary{
		Count:     len(trades),
		TotalPnL:  totalPnL,
		TotalFees: totalFees,
		WinCount:  winCount,
		LossCount: lossCount,
		WinRate:   winRate,
		Trades:    trades,
	}

	duration := time.Since(start).Milliseconds()

	if asJSON {
		b, _ := json.MarshalIndent(summary, "", "  ")
		fmt.Println(string(b))
		return nil
	}

	fmt.Printf("\n=== XNLH 最近平仓成交对账 (最新 %d 笔 | 耗时: %d ms) ===\n", len(trades), duration)
	fmt.Printf("数据库: %s\n\n", cfg.TradingDBPath)

	if len(trades) == 0 {
		fmt.Println("  [提示] 数据库中尚无已记录的平仓交易。")
		return nil
	}

	fmt.Printf("%-20s %-8s %-6s %-10s %-10s %-12s %-12s %-10s\n",
		"时间 (UTC)", "标的", "方向", "入场价", "出场价", "出场类型", "实现盈亏", "盈亏率")
	fmt.Println(strings.Repeat("-", 90))

	for _, t := range trades {
		tsDisplay := t.TS
		if len(tsDisplay) > 19 {
			tsDisplay = tsDisplay[:19]
		}
		pnlStr := fmt.Sprintf("%+.2f", t.PnL)
		pnlPctStr := fmt.Sprintf("%+.2f%%", t.PnLPct*100)
		fmt.Printf("%-20s %-8s %-6s %-10.4f %-10.4f %-12s %-12s %-10s\n",
			tsDisplay, t.Symbol, t.Direction, t.EntryPrice, t.ExitPrice, t.ExitType, pnlStr, pnlPctStr)
	}

	fmt.Println(strings.Repeat("-", 90))
	fmt.Printf("汇总指标: 样本数=%d | 胜率=%.1f%% (赢%d/亏%d) | 累计盈亏=%+.2f USDC | 累计手续费=%.4f USDC\n\n",
		len(trades), winRate, winCount, lossCount, totalPnL, totalFees)

	return nil
}
