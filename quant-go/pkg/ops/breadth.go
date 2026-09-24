package ops

import (
	"encoding/json"
	"fmt"
	"strings"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/db"
)

// BreadthGatePayload 对应 shadow_state 中 breadth_gate_state 键落库的结构体
type BreadthGatePayload struct {
	AsOf       string  `json:"asof"`
	Day        string  `json:"day"`
	NElig      int     `json:"n_elig"`
	BNow       float64 `json:"b_now"`
	BRef7d     float64 `json:"b_ref_7d"`
	DropPP     float64 `json:"drop_pp"`
	NewTrigger bool    `json:"new_trigger"`
	State      string  `json:"state"` // "ON" | "OFF"
	NeedsHuman bool    `json:"needs_human"`
	Reason     *string `json:"reason"`
}

// BreadthOptions 包含面包度查询选项
type BreadthOptions struct {
	Remote bool
	JSON   bool
}

// FormatBreadthDashboard 纯函数：格式化终端面包度看板
func FormatBreadthDashboard(p *BreadthGatePayload, sourceLabel string) string {
	var b strings.Builder

	b.WriteString("\n======================================================================\n")
	b.WriteString("  面包度见顶拐点门禁 (Breadth Gate Status)\n")
	b.WriteString("======================================================================\n")
	b.WriteString(fmt.Sprintf("  数据源:        %s\n", sourceLabel))
	b.WriteString(fmt.Sprintf("  数据截止:      %s | 检查日: %s | 合格标的: %d 只\n", p.AsOf, p.Day, p.NElig))
	b.WriteString("----------------------------------------------------------------------\n")

	bNowPct := p.BNow * 100.0
	bRefPct := p.BRef7d * 100.0
	dropPP := p.DropPP

	cond1 := p.BNow >= 0.45
	cond2 := dropPP <= -10.0
	cond3 := p.BNow <= 0.55

	symbol := func(ok bool) string {
		if ok {
			return "\033[32m✓\033[0m"
		}
		return "\033[31m✗\033[0m"
	}

	b.WriteString(fmt.Sprintf("  B_now         = %.1f%%  (7 日内高点 %.1f%%, 回撤 %+.1fpp)\n", bNowPct, bRefPct, dropPP))
	b.WriteString(fmt.Sprintf("  条件① B_now >= 45%%        : %s\n", symbol(cond1)))
	b.WriteString(fmt.Sprintf("  条件② 7日内回撤 <= -10pp  : %s\n", symbol(cond2)))
	b.WriteString(fmt.Sprintf("  条件③ B_now <= 55%% (急坠) : %s\n", symbol(cond3)))
	b.WriteString("----------------------------------------------------------------------\n")

	if strings.ToUpper(p.State) == "ON" {
		b.WriteString("  门禁状态:     \033[31m【ON】(高位急坠生效中，新开仓已闭锁拦截)\033[0m\n")
	} else {
		b.WriteString("  门禁状态:     \033[32m【OFF】(正常放行，允许开仓)\033[0m\n")
	}

	if p.Reason != nil && strings.TrimSpace(*p.Reason) != "" {
		b.WriteString(fmt.Sprintf("  附注说明:     %s\n", *p.Reason))
	}
	b.WriteString("======================================================================\n")

	return b.String()
}

// RunBreadth 执行面包度核验
func RunBreadth(cfg *config.Config, opts BreadthOptions) (int, error) {
	var rawJSON string
	var sourceLabel string

	if opts.Remote {
		sourceLabel = "云端生产机 (/opt/xnlh/data/trading_log.db)"
		runner := NewSSHRunner()
		if !runner.PickProxy() {
			return 2, fmt.Errorf("SSH 代理探测失败")
		}

		out, err := runner.RunSSH(`sqlite3 /opt/xnlh/data/trading_log.db "SELECT value FROM shadow_state WHERE key='breadth_gate_state';"` + " 2>/dev/null")
		if err != nil {
			return 1, fmt.Errorf("云端读取 breadth_gate_state 失败: %w", err)
		}
		rawJSON = strings.TrimSpace(out)
	} else {
		sourceLabel = fmt.Sprintf("本地快照 (%s)", cfg.TradingDBPath)
		database, err := db.OpenReadOnly(cfg.TradingDBPath)
		if err != nil {
			return 1, fmt.Errorf("打开本地数据库失败: %w", err)
		}
		defer database.Close()

		val, ok := database.GetShadowStateKey("breadth_gate_state")
		if !ok || strings.TrimSpace(val) == "" {
			return 1, fmt.Errorf("本地数据库未检出 'breadth_gate_state' (建议先执行: xnlh-ctl sync 或添加 --remote 查看云端)")
		}
		rawJSON = strings.TrimSpace(val)
	}

	if rawJSON == "" {
		return 1, fmt.Errorf("未检索到面包度落库数据 (breadth_gate_state 为空)")
	}

	if opts.JSON {
		fmt.Println(rawJSON)
		return 0, nil
	}

	var payload BreadthGatePayload
	if err := json.Unmarshal([]byte(rawJSON), &payload); err != nil {
		return 1, fmt.Errorf("解析 breadth_gate_state JSON 失败 (原始数据: %s): %w", rawJSON, err)
	}

	fmt.Print(FormatBreadthDashboard(&payload, sourceLabel))
	return 0, nil
}
