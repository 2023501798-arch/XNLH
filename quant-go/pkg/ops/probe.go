package ops

import (
	"context"
	"fmt"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/db"
	"xnlh/ops/pkg/hyperliquid"
)

// RunProbe 针对单个标的进行机动秒级穿透核查
func RunProbe(ctx context.Context, cfg *config.Config, targetSymbol string) error {
	targetSymbol = strings.ToUpper(strings.TrimSpace(targetSymbol))
	if targetSymbol == "" {
		return fmt.Errorf("必须指定标的代码 (如: --symbol KORU)")
	}

	start := time.Now()
	fmt.Printf("\n=== XNLH 机动标的穿透探针 [%s] ===\n", targetSymbol)

	// 1. 本地 DB 状态
	database, err := db.OpenReadOnly(cfg.TradingDBPath)
	if err == nil {
		defer database.Close()
		fmt.Println("[本地引擎记录]")
		normSym := hyperliquid.NormalizeSymbol(targetSymbol)
		cands := []string{targetSymbol, normSym, "XYZ-" + normSym}

		var entryTime, cloid, slAlert string
		var slPx, peak, slPct float64
		var hasEntry, hasSl, hasCloid, hasPeak, hasSlPct, hasSlAlert bool

		for _, cand := range cands {
			if !hasEntry {
				entryTime, hasEntry = database.GetShadowStateKey("entry_time_" + cand)
			}
			if !hasSl {
				slPx, hasSl = database.GetShadowFloat("sl_px_" + cand)
			}
			if !hasCloid {
				cloid, hasCloid = database.GetShadowStateKey("sl_cloid_" + cand)
			}
			if !hasPeak {
				peak, hasPeak = database.GetShadowFloat("peak_" + cand)
			}
			if !hasSlPct {
				slPct, hasSlPct = database.GetShadowFloat("sl_pct_" + cand)
			}
			if !hasSlAlert {
				slAlert, hasSlAlert = database.GetShadowStateKey("sl_alert_" + cand)
			}
		}

		if hasEntry || hasSl || hasCloid || hasPeak || hasSlAlert {
			if hasEntry {
				fmt.Printf("  • 入场时间戳 (entry_time): %s\n", entryTime)
			}
			if hasSl {
				pctTag := ""
				if hasSlPct {
					pctTag = fmt.Sprintf(" (%.2f%%)", slPct*100.0)
				}
				fmt.Printf("  • 期望止损价 (sl_px):      %.4f%s\n", slPx, pctTag)
			}
			if hasCloid {
				fmt.Printf("  • 止损挂单 (sl_cloid):     %s\n", cloid)
			}
			if hasPeak {
				fmt.Printf("  • 极值高点 (peak):         %.4f\n", peak)
			}
			if hasSlAlert {
				fmt.Printf("  • 🚨 止损警报 (sl_alert):  %s (连续失败正在限频报警中!)\n", slAlert)
			}
		} else {
			fmt.Println("  • shadow_state 中无该标的活跃键值 (当前未跟踪)")
		}

		// 检查本地最新快照中是否存在该标的 (支持别名归一)
		latestSnaps, _ := database.GetLatestPositions()
		foundInSnap := false
		for _, s := range latestSnaps {
			if hyperliquid.IsSameAsset(s.Symbol, targetSymbol) {
				foundInSnap = true
				fmt.Printf("  • 本地最新快照: %s size=%.4f, entry=%.4f, mark=%.4f (时间: %s)\n",
					s.Symbol, s.Size, s.EntryPrice, s.MarkPrice, s.Timestamp)
			}
		}
		if !foundInSnap && len(latestSnaps) > 0 {
			fmt.Println("  • 本地最新持仓快照中无该标的 (本地无仓)")
		}
	} else {
		fmt.Printf("[本地记录] (打开本地 DB 失败: %v)\n", err)
	}

	// 2. 链上实况 (全 11 个 DEX 穿透)
	if cfg.AccountAddress != "" {
		hlClient := hyperliquid.NewClient()

		type posRes struct {
			pos []hyperliquid.OnchainPosition
			err error
		}
		type ordRes struct {
			ords []hyperliquid.TriggerOrder
			err  error
		}
		pCh := make(chan posRes, 1)
		oCh := make(chan ordRes, 1)

		go func() {
			p, pErr := hlClient.FetchAllPositions(ctx, cfg.AccountAddress)
			pCh <- posRes{pos: p, err: pErr}
		}()
		go func() {
			o, oErr := hlClient.FetchAllOpenTriggerOrders(ctx, cfg.AccountAddress)
			oCh <- ordRes{ords: o, err: oErr}
		}()

		pr := <-pCh
		or := <-oCh

		fmt.Println("\n[交易所链上实况]")
		if pr.err != nil {
			fmt.Printf("  • 查询链上持仓失败: %v\n", pr.err)
		} else {
			foundPos := false
			for _, p := range pr.pos {
				if hyperliquid.IsSameAsset(p.Symbol, targetSymbol) {
					foundPos = true
					dexStr := "main"
					if p.DEX != "" {
						dexStr = p.DEX
					}
					fmt.Printf("  • 活跃持仓: size=%.4f | entry=%.4f | 未结盈亏=%+.2f USDC (DEX: %s)\n",
						p.Size, p.EntryPx, p.Unrealized, dexStr)
				}
			}
			if !foundPos {
				fmt.Println("  • 链上全 11 个 DEX 无该标的持仓 (0 size)")
			}
		}

		fmt.Println("\n[交易所保护挂单]")
		if or.err != nil {
			fmt.Printf("  • 查询链上挂单失败: %v\n", or.err)
		} else {
			foundOrd := false
			for _, o := range or.ords {
				if hyperliquid.IsSameAsset(o.Symbol, targetSymbol) {
					foundOrd = true
					dexStr := "main"
					if o.DEX != "" {
						dexStr = o.DEX
					}
					cloidStr := ""
					if o.Cloid != "" {
						cloidStr = " CLOID=" + o.Cloid
					}
					fmt.Printf("  • 挂单 OID=%d | 触发价=%.4f | 条件=%s | DEX=%s%s\n",
						o.OID, o.TriggerPx, o.TriggerCondition, dexStr, cloidStr)
				}
			}
			if !foundOrd {
				fmt.Println("  • 链上无该标的的未成交保护挂单")
			}
		}
	} else {
		fmt.Println("\n[交易所链上实况] (未配置 HL_MASTER_ADDRESS，跳过链上查询)")
	}

	fmt.Printf("\n耗时: %d ms\n\n", time.Since(start).Milliseconds())
	return nil
}
