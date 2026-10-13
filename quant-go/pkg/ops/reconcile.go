package ops

import (
	"context"
	"fmt"
	"math"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/db"
	"xnlh/ops/pkg/hyperliquid"
	"xnlh/ops/pkg/output"
)

// ReconcileStatus 对账比对状态
type ReconcileStatus string

const (
	StatusMatch         ReconcileStatus = "MATCH"
	StatusDiff          ReconcileStatus = "DIFF"
	StatusMissingLocal  ReconcileStatus = "MISSING_LOCAL"
	StatusMissingRemote ReconcileStatus = "MISSING_REMOTE"
	StatusStaleLocal    ReconcileStatus = "STALE_LOCAL"
)

// ReconcileItem 逐项对账条目
type ReconcileItem struct {
	Category    string          `json:"category"` // "EQUITY", "POSITION", "ORDER"
	Symbol      string          `json:"symbol"`
	Status      ReconcileStatus `json:"status"`
	RemoteVal   string          `json:"remote_val"`
	LocalVal    string          `json:"local_val"`
	Delta       string          `json:"delta,omitempty"`
	LikelyCause string          `json:"likely_cause,omitempty"`
}

// ReconcileReport 链上与本地事实对账审计报告
type ReconcileReport struct {
	Timestamp  string          `json:"timestamp"`
	DurationMs int64           `json:"duration_ms"`
	IsMatched  bool            `json:"is_matched"`
	Items      []ReconcileItem `json:"items"`
}

type accountSummaryReader interface {
	FetchAccountSummary(context.Context, string) (*hyperliquid.AccountSummary, error)
}

// RunReconcile 运行纯只读对账审计器 (第十二轮: 绝对不发起任何交易或修复)
func RunReconcile(ctx context.Context, cfg *config.Config, p *output.Printer) error {
	if cfg.AccountAddress == "" {
		return fmt.Errorf("未配置账户地址，无法比对链上事实")
	}
	return runReconcile(ctx, cfg, p, hyperliquid.NewClient())
}

// Tests supply account facts here; the production entry keeps the normal read-only client.
func runReconcile(ctx context.Context, cfg *config.Config, p *output.Printer, reader accountSummaryReader) error {
	start := time.Now()
	var items []ReconcileItem

	// 1. 抓取链上事实 (零私钥只读)
	onchain, errOnchain := reader.FetchAccountSummary(ctx, cfg.AccountAddress)
	if errOnchain != nil {
		return fmt.Errorf("拉取链上账户事实失败: %w", errOnchain)
	}

	// 2. 读取本地数据库快照
	localDB, errDB := db.OpenReadOnly(cfg.TradingDBPath)
	if errDB != nil {
		return fmt.Errorf("打开本地数据库失败 (%s): %w", cfg.TradingDBPath, errDB)
	}
	defer localDB.Close()

	localEq, _ := localDB.GetLatestEquity()
	localPositions, _ := localDB.GetLatestPositions()

	// 3. 比对权益 (Equity)
	if localEq != nil {
		delta := onchain.AccountValue - localEq.Equity
		status := StatusMatch
		cause := "链上与本地账本记录高度吻合"
		if math.Abs(delta) > 0.5 {
			status = StatusDiff
			cause = "最新周期未结盈亏波动或尚未入账"
		}
		items = append(items, ReconcileItem{
			Category:    "EQUITY",
			Symbol:      "USDC",
			Status:      status,
			RemoteVal:   fmt.Sprintf("$%.2f", onchain.AccountValue),
			LocalVal:    fmt.Sprintf("$%.2f", localEq.Equity),
			Delta:       fmt.Sprintf("%+.2f", delta),
			LikelyCause: cause,
		})
	} else {
		items = append(items, ReconcileItem{
			Category:    "EQUITY",
			Symbol:      "USDC",
			Status:      StatusMissingLocal,
			RemoteVal:   fmt.Sprintf("$%.2f", onchain.AccountValue),
			LocalVal:    "(无记录)",
			LikelyCause: "本地数据库无权益快照",
		})
	}

	// 4. 比对持仓 (Positions, 使用 NormalizeSymbol 规范化对齐别名)
	remotePosMap := make(map[string]hyperliquid.OnchainPosition)
	for _, p := range onchain.Positions {
		norm := hyperliquid.NormalizeSymbol(p.Symbol)
		if norm != "" {
			remotePosMap[norm] = p
		}
	}

	localPosMap := make(map[string]db.PositionSnapshot)
	for _, lp := range localPositions {
		norm := hyperliquid.NormalizeSymbol(lp.Symbol)
		if norm != "" {
			localPosMap[norm] = lp
		}
	}

	// 扫描所有标的并集
	allSymbols := make(map[string]bool)
	for s := range remotePosMap {
		allSymbols[s] = true
	}
	for s := range localPosMap {
		allSymbols[s] = true
	}

	for sym := range allSymbols {
		rem, hasRem := remotePosMap[sym]
		loc, hasLoc := localPosMap[sym]

		if hasRem && hasLoc {
			deltaSz := rem.Size - loc.Size
			if math.Abs(deltaSz) < 0.0001 {
				items = append(items, ReconcileItem{
					Category:    "POSITION",
					Symbol:      sym,
					Status:      StatusMatch,
					RemoteVal:   fmt.Sprintf("size=%.4f (entry=%.4f)", rem.Size, rem.EntryPx),
					LocalVal:    fmt.Sprintf("size=%.4f (entry=%.4f)", loc.Size, loc.EntryPrice),
					Delta:       "0.0",
					LikelyCause: "持仓量与入场价完全同源",
				})
			} else {
				items = append(items, ReconcileItem{
					Category:    "POSITION",
					Symbol:      sym,
					Status:      StatusDiff,
					RemoteVal:   fmt.Sprintf("size=%.4f", rem.Size),
					LocalVal:    fmt.Sprintf("size=%.4f", loc.Size),
					Delta:       fmt.Sprintf("%+.4f", deltaSz),
					LikelyCause: "本地持仓快照尚未刷新或部分减仓",
				})
			}
		} else if hasRem && !hasLoc {
			items = append(items, ReconcileItem{
				Category:    "POSITION",
				Symbol:      sym,
				Status:      StatusMissingLocal,
				RemoteVal:   fmt.Sprintf("size=%.4f (entry=%.4f)", rem.Size, rem.EntryPx),
				LocalVal:    "(本地无仓)",
				Delta:       fmt.Sprintf("%+.4f", rem.Size),
				LikelyCause: "链上刚入场或本地快照未同步 (可执行: xnlh-ctl sync)",
			})
		} else if !hasRem && hasLoc {
			items = append(items, ReconcileItem{
				Category:    "POSITION",
				Symbol:      sym,
				Status:      StatusMissingRemote,
				RemoteVal:   "(链上空仓)",
				LocalVal:    fmt.Sprintf("size=%.4f", loc.Size),
				Delta:       fmt.Sprintf("%+.4f", -loc.Size),
				LikelyCause: "链上已触发平仓出场，本地快照处于落后状态",
			})
		}
	}

	// 5. 比对保护挂单 (Orders, 支持别名候选与 NormalizeCloid 归一)
	for _, o := range onchain.OpenOrders {
		normSym := hyperliquid.NormalizeSymbol(o.Symbol)
		cands := []string{normSym, o.Symbol, "XYZ-" + normSym}
		var dbCloid string
		var dbSlPx float64
		var hasSlPx bool

		for _, cand := range cands {
			if dbCloid == "" {
				dbCloid, _ = localDB.GetShadowStateKey("sl_cloid_" + cand)
			}
			if !hasSlPx {
				dbSlPx, hasSlPx = localDB.GetShadowFloat("sl_px_" + cand)
			}
		}

		status := StatusMatch
		cause := "止损单已在交易所排队并受本地跟踪"
		delta := "-"
		localVal := "(无挂单记录)"

		if dbCloid != "" || hasSlPx {
			localVal = fmt.Sprintf("trigger=%.4f", dbSlPx)
			if hasSlPx {
				delta = fmt.Sprintf("%.4f", math.Abs(o.TriggerPx-dbSlPx))
			}
			if o.Cloid != "" && dbCloid != "" && hyperliquid.NormalizeCloid(o.Cloid) != hyperliquid.NormalizeCloid(dbCloid) {
				status = StatusDiff
				cause = "CLOID 不匹配 (可能发生过止损单重新挂置更新)"
			}
		} else {
			status = StatusMissingLocal
			cause = "链上存在挂单，但本地 shadow_state 未记录该 CLOID"
		}

		items = append(items, ReconcileItem{
			Category:    "ORDER",
			Symbol:      normSym,
			Status:      status,
			RemoteVal:   fmt.Sprintf("trigger=%.4f (OID=%d)", o.TriggerPx, o.OID),
			LocalVal:    localVal,
			Delta:       delta,
			LikelyCause: cause,
		})
	}

	duration := time.Since(start).Milliseconds()

	// 6. 判定总体对账吻合度
	isMatched := true
	for _, it := range items {
		if it.Status != StatusMatch {
			isMatched = false
			break
		}
	}

	report := ReconcileReport{
		Timestamp:  time.Now().UTC().Format(time.RFC3339),
		DurationMs: duration,
		IsMatched:  isMatched,
		Items:      items,
	}

	if p.Format() == output.FormatJSON {
		return p.PrintJSON(report)
	}

	printReconcileReport(report, p)
	return nil
}

func printReconcileReport(r ReconcileReport, p *output.Printer) {
	p.PrintInfo("\n=== XNLH 链上事实 vs 本地记录 纯只读对账单 (耗时: %d ms) ===\n", r.DurationMs)

	statusTag := "\033[32m[MATCH - 100% 吻合]\033[0m"
	if !r.IsMatched {
		statusTag = "\033[33m[DIFF - 检出差异/落后]\033[0m"
	}
	p.PrintInfo("对账结论: %s (绝不发起自动交易，仅供审计)\n\n", statusTag)

	p.PrintInfo("%-10s %-8s %-16s %-22s %-22s %s\n",
		"类型", "标的", "对账状态", "链上事实 (Remote)", "本地记录 (Local)", "可能原因")
	p.PrintInfo(strings.Repeat("-", 100) + "\n")

	for _, it := range r.Items {
		tag := ""
		switch it.Status {
		case StatusMatch:
			tag = "\033[32m[MATCH]\033[0m"
		case StatusDiff:
			tag = "\033[33m[DIFF]\033[0m"
		case StatusMissingLocal:
			tag = "\033[35m[MISSING_LOCAL]\033[0m"
		case StatusMissingRemote:
			tag = "\033[31m[MISSING_REMOTE]\033[0m"
		case StatusStaleLocal:
			tag = "\033[33m[STALE_LOCAL]\033[0m"
		}
		p.PrintInfo("%-10s %-8s %-24s %-22s %-22s %s\n",
			it.Category, it.Symbol, tag, it.RemoteVal, it.LocalVal, it.LikelyCause)
	}
	p.PrintInfo(strings.Repeat("-", 100) + "\n\n")
}
