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

// HasMissingProtection 检查是否存在持仓保护缺失或挂单异常 (ORDER 类别状态为 MISSING_REMOTE 或 DIFF)
func (r *ReconcileReport) HasMissingProtection() bool {
	for _, it := range r.Items {
		if it.Category == "ORDER" && (it.Status == StatusMissingRemote || it.Status == StatusDiff) {
			return true
		}
	}
	return false
}

// AccountSummaryReader 统一账户概览只读接口
type AccountSummaryReader interface {
	FetchAccountSummary(context.Context, string) (*hyperliquid.AccountSummary, error)
}

// RunReconcile 运行纯只读对账审计器 (第十二轮: 绝对不发起任何交易或修复)
func RunReconcile(ctx context.Context, cfg *config.Config, p *output.Printer) (*ReconcileReport, error) {
	return RunReconcileWithReader(ctx, cfg, p, hyperliquid.NewClient())
}

// RunReconcileWithReader 使用指定 reader 运行纯只读对账审计器 (用于生产或离线离网单测)
func RunReconcileWithReader(ctx context.Context, cfg *config.Config, p *output.Printer, reader AccountSummaryReader) (*ReconcileReport, error) {
	if cfg.AccountAddress == "" {
		return nil, fmt.Errorf("未配置账户地址，无法比对链上事实")
	}
	return runReconcile(ctx, cfg, p, reader)
}

// Tests supply account facts here; the production entry keeps the normal read-only client.
func runReconcile(ctx context.Context, cfg *config.Config, p *output.Printer, reader AccountSummaryReader) (*ReconcileReport, error) {
	start := time.Now()
	var items []ReconcileItem

	// 1. 抓取链上事实 (零私钥只读)
	onchain, errOnchain := reader.FetchAccountSummary(ctx, cfg.AccountAddress)
	if errOnchain != nil {
		return nil, fmt.Errorf("拉取链上账户事实失败: %w", errOnchain)
	}
	if len(onchain.FailedPositionDEXs) > 0 || len(onchain.FailedOrderDEXs) > 0 {
		return nil, fmt.Errorf("拉取链上账户事实不完整: 部分 DEX 扫描失败 (持仓失败 DEX: [%s], 订单失败 DEX: [%s])",
			strings.Join(onchain.FailedPositionDEXs, ", "),
			strings.Join(onchain.FailedOrderDEXs, ", "))
	}
	for _, p := range onchain.Positions {
		if math.IsNaN(p.Size) || math.IsInf(p.Size, 0) {
			return nil, fmt.Errorf("链上持仓数量非法 (标的: %s, DEX: %q, size: %v)", p.Symbol, p.DEX, p.Size)
		}
	}

	// 2. 读取本地数据库快照
	localDB, errDB := db.OpenReadOnly(cfg.TradingDBPath)
	if errDB != nil {
		return nil, fmt.Errorf("打开本地数据库失败 (%s): %w", cfg.TradingDBPath, errDB)
	}
	defer localDB.Close()

	localEq, errEq := localDB.GetLatestEquity()
	if errEq != nil {
		return nil, fmt.Errorf("读取本地权益失败: %w", errEq)
	}
	localPositions, errPos := localDB.GetLatestPositions()
	if errPos != nil {
		return nil, fmt.Errorf("读取本地持仓失败: %w", errPos)
	}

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

	// 4. Compare positions by venue/DEX/native identity; labels are only for output.
	remotePosMap := make(map[hyperliquid.InstrumentID]hyperliquid.OnchainPosition)
	for _, p := range onchain.Positions {
		id, err := hyperliquid.ResolveInstrument(p.Symbol, &p.DEX)
		if err != nil {
			return nil, fmt.Errorf("remote position identity: %w", err)
		}
		if _, duplicate := remotePosMap[id]; duplicate {
			return nil, fmt.Errorf("duplicate remote instrument: %+v", id)
		}
		remotePosMap[id] = p
	}

	localPosMap := make(map[hyperliquid.InstrumentID]db.PositionSnapshot)
	for _, lp := range localPositions {
		id, err := hyperliquid.ResolveInstrument(lp.Symbol, nil)
		if err != nil {
			return nil, fmt.Errorf("local position identity: %w", err)
		}
		if _, duplicate := localPosMap[id]; duplicate {
			return nil, fmt.Errorf("duplicate local instrument: %+v", id)
		}
		localPosMap[id] = lp
	}

	// 扫描所有标的并集
	allSymbols := make(map[hyperliquid.InstrumentID]bool)
	for s := range remotePosMap {
		allSymbols[s] = true
	}
	for s := range localPosMap {
		allSymbols[s] = true
	}

	for identity := range allSymbols {
		sym := identity.Symbol()
		rem, hasRem := remotePosMap[identity]
		loc, hasLoc := localPosMap[identity]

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

	// 5. 反向持仓核对保护单 (从链上可信非零持仓反向核查交易所是否存在有效 SL)
	matchedOrderOIDs := make(map[uint64]bool)

	for _, p := range onchain.Positions {
		if math.Abs(p.Size) <= 1e-8 {
			continue
		}
		identity, err := hyperliquid.ResolveInstrument(p.Symbol, &p.DEX)
		if err != nil {
			return nil, fmt.Errorf("protection position identity: %w", err)
		}
		normSym := identity.Symbol()
		cands := identity.LedgerSymbols()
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

		// 在 onchain.OpenOrders 中寻找匹配当前持仓的有效止损单
		var bestOrd *hyperliquid.TriggerOrder
		for idx := range onchain.OpenOrders {
			candOrd := &onchain.OpenOrders[idx]
			if matchedOrderOIDs[candOrd.OID] {
				continue
			}
			ok, _ := isQualifyingStopLoss(p, *candOrd)
			if !ok {
				continue
			}
			// 优先匹配本地记录的 CLOID
			if dbCloid != "" && candOrd.Cloid != "" &&
				hyperliquid.NormalizeCloid(candOrd.Cloid) == hyperliquid.NormalizeCloid(dbCloid) {
				bestOrd = candOrd
				break
			}
			// 其次若价格相符且未选定，暂存候选
			if bestOrd == nil {
				bestOrd = candOrd
			}
		}

		if bestOrd != nil {
			matchedOrderOIDs[bestOrd.OID] = true
			status := StatusMatch
			cause := "止损单已在交易所排队并受本地跟踪"
			delta := "-"
			localVal := "(无挂单记录)"

			if dbCloid != "" || hasSlPx {
				localVal = fmt.Sprintf("trigger=%.4f", dbSlPx)
				if hasSlPx {
					delta = fmt.Sprintf("%.4f", math.Abs(bestOrd.TriggerPx-dbSlPx))
				}
			}

			normRemoteCloid := hyperliquid.NormalizeCloid(bestOrd.Cloid)
			normLocalCloid := hyperliquid.NormalizeCloid(dbCloid)

			priceMismatch := false
			if hasSlPx && dbSlPx > 0 {
				relDiff := math.Abs(bestOrd.TriggerPx-dbSlPx) / dbSlPx
				if relDiff > 0.001 {
					priceMismatch = true
				}
			}

			if dbCloid != "" && bestOrd.Cloid != "" && normRemoteCloid == normLocalCloid {
				if priceMismatch {
					status = StatusDiff
					cause = fmt.Sprintf("止损触发价与本地记录不一致 (偏离 > 0.1%%, remote=%.4f, local=%.4f)", bestOrd.TriggerPx, dbSlPx)
				} else {
					status = StatusMatch
					cause = "止损单已在交易所排队并受本地跟踪"
				}
			} else if dbCloid != "" && bestOrd.Cloid != "" && normRemoteCloid != normLocalCloid {
				status = StatusDiff
				cause = "CLOID 不匹配 (可能发生过止损单重新挂置更新)"
			} else if bestOrd.Cloid == "" {
				status = StatusMissingLocal
				cause = "链上存在有效保护单，但挂单缺少 CLOID 归属证据 (存在保护证据但归属未核实)"
			} else {
				status = StatusMissingLocal
				cause = "链上存在有效保护单，但本地 shadow_state 缺少 CLOID 归属证据 (存在保护证据但归属未核实)"
			}

			items = append(items, ReconcileItem{
				Category:    "ORDER",
				Symbol:      normSym,
				Status:      status,
				RemoteVal:   fmt.Sprintf("trigger=%.4f (OID=%d)", bestOrd.TriggerPx, bestOrd.OID),
				LocalVal:    localVal,
				Delta:       delta,
				LikelyCause: cause,
			})
		} else {
			status := StatusMissingRemote
			remoteVal := "(缺失有效止损)"
			cause := "链上持有非零仓位但未检出有效止损单保护"
			localVal := "(无挂单记录)"
			if dbCloid != "" || hasSlPx {
				localVal = fmt.Sprintf("trigger=%.4f", dbSlPx)
				cause = "本地记录了止损参数，但链上未检出有效止损单保护"
			}

			items = append(items, ReconcileItem{
				Category:    "ORDER",
				Symbol:      normSym,
				Status:      status,
				RemoteVal:   remoteVal,
				LocalVal:    localVal,
				Delta:       "-",
				LikelyCause: cause,
			})
		}
	}

	// 6. 核验剩余交易所挂单 (孤儿挂单、多余挂单或未通过保护判据的挂单)
	for _, o := range onchain.OpenOrders {
		if matchedOrderOIDs[o.OID] {
			continue
		}
		identity, err := hyperliquid.ResolveInstrument(o.Symbol, &o.DEX)
		if err != nil {
			return nil, fmt.Errorf("orphan order identity: %w", err)
		}
		normSym := identity.Symbol()
		var dbCloid string
		var dbSlPx float64
		var hasSlPx bool
		cands := identity.LedgerSymbols()
		for _, cand := range cands {
			if dbCloid == "" {
				dbCloid, _ = localDB.GetShadowStateKey("sl_cloid_" + cand)
			}
			if !hasSlPx {
				dbSlPx, hasSlPx = localDB.GetShadowFloat("sl_px_" + cand)
			}
		}

		status := StatusMissingLocal
		cause := "链上存在挂单，但本地 shadow_state 未记录该 CLOID"
		localVal := "(无挂单记录)"
		delta := "-"

		if dbCloid != "" || hasSlPx {
			localVal = fmt.Sprintf("trigger=%.4f", dbSlPx)
			if hasSlPx {
				delta = fmt.Sprintf("%.4f", math.Abs(o.TriggerPx-dbSlPx))
			}
			status = StatusDiff
			cause = "链上存在未有效保护持仓的挂单 (可能为孤儿挂单或参数不符)"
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

	// 7. 判定总体对账吻合度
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
		if err := p.PrintJSON(report); err != nil {
			return nil, err
		}
		return &report, nil
	}

	printReconcileReport(report, p)
	return &report, nil
}

// isQualifyingStopLoss 判断 trigger order 是否构成对持仓 pos 的有效止损保护
func isQualifyingStopLoss(pos hyperliquid.OnchainPosition, o hyperliquid.TriggerOrder) (bool, string) {
	// 1. 数值有效性: 触发价与挂单量必须正且有限
	if math.IsNaN(o.TriggerPx) || math.IsInf(o.TriggerPx, 0) || o.TriggerPx <= 0 {
		return false, "触发价无效或小于等于零"
	}
	if math.IsNaN(o.Size) || math.IsInf(o.Size, 0) || o.Size <= 0 {
		return false, "挂单数量无效或小于等于零"
	}
	if math.IsNaN(pos.Size) || math.IsInf(pos.Size, 0) || math.Abs(pos.Size) <= 1e-8 {
		return false, "持仓量为零或无效"
	}

	// 2. Reduce-Only 属性
	if !o.IsReduceOnly {
		return false, "非 reduce-only 挂单"
	}

	// 3. 市场边界 (DEX 与标的隔离)
	if !strings.EqualFold(strings.TrimSpace(pos.DEX), strings.TrimSpace(o.DEX)) {
		return false, "DEX 市场不一致"
	}
	posID, posErr := hyperliquid.ResolveInstrument(pos.Symbol, &pos.DEX)
	orderID, orderErr := hyperliquid.ResolveInstrument(o.Symbol, &o.DEX)
	if posErr != nil || orderErr != nil || posID != orderID {
		return false, "标的身份不一致"
	}

	// 4. 方向与触发条件判断 (必须正向证明有效平仓方向与触发条件，严禁将止盈单充当止损)
	cond := strings.ToLower(strings.TrimSpace(o.TriggerCondition))
	if pos.Size > 0 { // 多头持仓: 必须卖出平仓，且在价格跌落时触发 (<=, <, below)
		if !strings.EqualFold(o.Side, "SELL") && !strings.EqualFold(o.Side, "S") && !strings.EqualFold(o.Side, "A") {
			return false, "多头持仓需卖出平仓单"
		}
		hasDownward := strings.Contains(cond, "below") || strings.Contains(cond, "<=") || strings.Contains(cond, "<")
		hasUpward := strings.Contains(cond, "above") || strings.Contains(cond, ">=") || strings.Contains(cond, ">")
		isTP := strings.Contains(cond, "take profit") || cond == "tp" || strings.HasPrefix(cond, "tp ") || strings.HasSuffix(cond, " tp") || strings.Contains(cond, " tp ")
		if !hasDownward || hasUpward || isTP {
			return false, "触发条件未包含有效向下触发指示符 (below/<) 或包含矛盾/止盈指示符"
		}
	} else { // 空头持仓: 必须买入平仓，且在价格上涨时触发 (>=, >, above)
		if !strings.EqualFold(o.Side, "BUY") && !strings.EqualFold(o.Side, "B") {
			return false, "空头持仓需买入平仓单"
		}
		hasUpward := strings.Contains(cond, "above") || strings.Contains(cond, ">=") || strings.Contains(cond, ">")
		hasDownward := strings.Contains(cond, "below") || strings.Contains(cond, "<=") || strings.Contains(cond, "<")
		isTP := strings.Contains(cond, "take profit") || cond == "tp" || strings.HasPrefix(cond, "tp ") || strings.HasSuffix(cond, " tp") || strings.Contains(cond, " tp ")
		if !hasUpward || hasDownward || isTP {
			return false, "触发条件未包含有效向上触发指示符 (above/>) 或包含矛盾/止盈指示符"
		}
	}

	// 5. 充分覆盖语义: 允许减仓后挂单数量偏大，但数量不足判缺陷 (对齐 Rust 容差契约)
	eps := math.Max(math.Abs(pos.Size), 1.0) * 1e-8
	if o.Size+eps < math.Abs(pos.Size) {
		return false, "挂单数量不足以覆盖持仓"
	}

	return true, ""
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
