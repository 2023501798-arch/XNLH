package ops

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/hyperliquid"
)

// RunAccount 执行全 DEX 链上资产与持仓审计 (替代 audit_hl_account.py, 零私钥)
func RunAccount(ctx context.Context, cfg *config.Config, asJSON bool) error {
	if cfg.AccountAddress == "" {
		return fmt.Errorf("未配置账户地址。请在 .env 中设置 HL_MASTER_ADDRESS=0x... 或通过 --account 0x... 传入")
	}

	start := time.Now()
	hlClient := hyperliquid.NewClient()

	summary, err := hlClient.FetchAccountSummary(ctx, cfg.AccountAddress)
	if err != nil {
		return fmt.Errorf("链上账户查询失败: %w", err)
	}

	duration := time.Since(start).Milliseconds()

	if asJSON {
		b, _ := json.MarshalIndent(summary, "", "  ")
		fmt.Println(string(b))
		return nil
	}

	fmt.Printf("\n=== XNLH 链上全 DEX 账户审计 (耗时: %d ms, 零私钥) ===\n", duration)
	fmt.Printf("账户地址: %s\n\n", cfg.AccountAddress)

	fmt.Println("1. 资产总览")
	fmt.Printf("  • 账户总值 (Account Value):    $%.2f USDC [%s]\n", summary.AccountValue, summary.BalanceSource)
	fmt.Printf("  • 已用保证金 (Margin Used):     $%.2f USDC\n", summary.TotalMarginUsed)
	fmt.Printf("  • 可提取金额 (Withdrawable):    $%.2f USDC\n", summary.Withdrawable)

	fmt.Printf("\n2. 全 DEX 活跃持仓 (共 %d 笔)\n", len(summary.Positions))
	if len(summary.Positions) == 0 {
		fmt.Println("  [OK] 链上当前空仓 (0 活跃持仓)")
	} else {
		for _, p := range summary.Positions {
			dexStr := "main"
			if p.DEX != "" {
				dexStr = p.DEX
			}
			fmt.Printf("  • %-10s size=%-8.4f entry=%.4f  未结盈亏=%+.2f USDC  (DEX: %s)\n",
				p.Symbol, p.Size, p.EntryPx, p.Unrealized, dexStr)
		}
	}

	fmt.Printf("\n3. 全 DEX 未成交保护单 (共 %d 笔)\n", len(summary.OpenOrders))
	if len(summary.OpenOrders) == 0 {
		fmt.Println("  • 当前无活跃保护挂单")
	} else {
		for _, o := range summary.OpenOrders {
			dexStr := "main"
			if o.DEX != "" {
				dexStr = o.DEX
			}
			cloidStr := ""
			if o.Cloid != "" {
				cloidStr = " CLOID=" + o.Cloid
			}
			fmt.Printf("  • %-10s trigger=%.4f  OID=%-10d (条件: %s | DEX: %s%s)\n",
				o.Symbol, o.TriggerPx, o.OID, o.TriggerCondition, dexStr, cloidStr)
		}
	}

	fmt.Println("\n" + strings.Repeat("-", 60))
	fmt.Printf("审计完毕，全 11 个 DEX 扫描完成。\n\n")
	return nil
}
