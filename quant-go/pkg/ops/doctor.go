package ops

import (
	"context"
	"fmt"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/hyperliquid"
	"xnlh/ops/pkg/output"
)

// DoctorResult 诊断单项结果
type DoctorResult struct {
	Category string `json:"category"`
	Name     string `json:"name"`
	Status   string `json:"status"` // "PASS", "WARN", "FAIL"
	Latency  string `json:"latency,omitempty"`
	Detail   string `json:"detail"`
}

// DoctorReport 综合诊断报告
type DoctorReport struct {
	Scope                 string         `json:"scope"`
	RemoteDatabaseChecked bool           `json:"remote_database_checked"`
	FinancialSource       string         `json:"financial_source"`
	Timestamp             string         `json:"timestamp"`
	DurationMs            int64          `json:"duration_ms"`
	Overall               string         `json:"overall"` // "HEALTHY", "DEGRADED", "CRITICAL"
	Results               []DoctorResult `json:"results"`
	Summary               string         `json:"summary"`
	MostLikely            string         `json:"most_likely_issue,omitempty"`
	Recommendation        string         `json:"recommendation,omitempty"`
}

// RunDoctor 执行全系统自动化综合诊断 (第十一轮: 只读诊断，绝不自动修复)
func RunDoctor(ctx context.Context, cfg *config.Config, p *output.Printer) error {
	start := time.Now()
	var results []DoctorResult

	// 1. 本地目录与配置
	if cfg.ProjectRoot != "" {
		results = append(results, DoctorResult{
			Category: "LOCAL",
			Name:     "工作区目录",
			Status:   "PASS",
			Detail:   cfg.ProjectRoot,
		})
	} else {
		results = append(results, DoctorResult{
			Category: "LOCAL",
			Name:     "工作区目录",
			Status:   "FAIL",
			Detail:   "未能定位项目根目录",
		})
	}

	results = append(results, doctorDatabaseResults(cfg.TradingDBPath, time.Now().UTC())...)

	// 3. 网络代理探测
	proxy := hyperliquid.DetectProxy()
	if proxy != "" {
		results = append(results, DoctorResult{
			Category: "NETWORK",
			Name:     "本地网络代理",
			Status:   "PASS",
			Detail:   "已命中自愈代理: " + proxy,
		})
	} else {
		results = append(results, DoctorResult{
			Category: "NETWORK",
			Name:     "本地网络代理",
			Status:   "WARN",
			Detail:   "未检出本地代理，若直连外网受阻可能导致 API 访问超时",
		})
	}

	// 4. Hyperliquid 官方 Info API 连通性
	apiStart := time.Now()
	hlClient := hyperliquid.NewClient()
	book, errBook := hlClient.GetL2Book(ctx, "BTC")
	apiLatency := time.Since(apiStart)
	if errBook == nil && book.BestBid > 0 {
		status := "PASS"
		if apiLatency > 3*time.Second {
			status = "WARN"
		}
		results = append(results, DoctorResult{
			Category: "EXCHANGE",
			Name:     "Hyperliquid API 可达性",
			Status:   status,
			Latency:  output.FormatDuration(apiLatency),
			Detail:   fmt.Sprintf("BTC 盘口价: $%.1f (深度连通)", book.BestBid),
		})
	} else {
		results = append(results, DoctorResult{
			Category: "EXCHANGE",
			Name:     "Hyperliquid API 可达性",
			Status:   "FAIL",
			Latency:  output.FormatDuration(apiLatency),
			Detail:   fmt.Sprintf("无法连接官方 Info API (%v)", errBook),
		})
	}

	// 5. 链上账户审计连通
	if cfg.AccountAddress != "" {
		accStart := time.Now()
		summary, errAcc := hlClient.FetchAccountSummary(ctx, cfg.AccountAddress)
		accLatency := time.Since(accStart)
		if errAcc == nil && summary != nil {
			results = append(results, DoctorResult{
				Category: "ACCOUNT",
				Name:     "链上全 DEX 账户可达",
				Status:   "PASS",
				Latency:  output.FormatDuration(accLatency),
				Detail:   fmt.Sprintf("净值: $%.2f USDC | 活跃持仓: %d | 保护挂单: %d", summary.AccountValue, len(summary.Positions), len(summary.OpenOrders)),
			})
		} else {
			results = append(results, DoctorResult{
				Category: "ACCOUNT",
				Name:     "链上全 DEX 账户可达",
				Status:   "WARN",
				Latency:  output.FormatDuration(accLatency),
				Detail:   fmt.Sprintf("账户查询异常: %v", errAcc),
			})
		}
	}

	// 6. 云端生产机 SSH 与服务健康
	sshStart := time.Now()
	runner := NewSSHRunnerWithConfig(cfg)
	if runner.PickProxyContext(ctx) {
		checkOut, errSSH := runner.RunSSHContext(ctx, ServiceStatusScript)
		sshLatency := time.Since(sshStart)
		if errSSH == nil {
			results = append(results, DoctorResult{
				Category: "CLOUD",
				Name:     "云端 SSH 传输链路",
				Status:   "PASS",
				Latency:  output.FormatDuration(sshLatency),
				Detail:   fmt.Sprintf("连接目标: %s:%s", runner.Host, runner.Port),
			})

			results = append(results, doctorServiceResults(checkOut)...)

		} else {
			results = append(results, DoctorResult{
				Category: "CLOUD",
				Name:     "云端 SSH 传输链路",
				Status:   "FAIL",
				Latency:  output.FormatDuration(sshLatency),
				Detail:   "SSH 连接失败: " + errSSH.Error(),
			})
		}
	} else {
		detail := "SSH 代理探针失败或目标配置无效"
		if ctx.Err() != nil {
			detail = "SSH 代理探测中止: " + ctx.Err().Error()
		}
		results = append(results, DoctorResult{
			Category: "CLOUD",
			Name:     "云端 SSH 传输链路",
			Status:   "FAIL",
			Detail:   detail,
		})
	}

	duration := time.Since(start).Milliseconds()

	// 7. 汇总分析
	hasFail := false
	hasWarn := false
	var likelyIssue, recommendation string

	for _, r := range results {
		if r.Status == "FAIL" {
			hasFail = true
			if likelyIssue == "" {
				likelyIssue = fmt.Sprintf("[%s] %s 存在故障", r.Category, r.Name)
				recommendation = "检查 " + r.Detail
			}
		} else if r.Status == "WARN" {
			hasWarn = true
		}
	}

	overall := "HEALTHY"
	if hasFail {
		overall = "CRITICAL"
	} else if hasWarn {
		overall = "DEGRADED"
	}

	report := DoctorReport{
		Scope: "local_database_exchange_api_remote_services", RemoteDatabaseChecked: false, FinancialSource: cfg.TradingDBPath,
		Timestamp:      time.Now().UTC().Format(time.RFC3339),
		DurationMs:     duration,
		Overall:        overall,
		Results:        results,
		Summary:        fmt.Sprintf("总计 %d 项检查，评估状态: %s", len(results), overall),
		MostLikely:     likelyIssue,
		Recommendation: recommendation,
	}

	if p.Format() == output.FormatJSON {
		if err := p.PrintJSON(report); err != nil {
			return err
		}
	} else {
		printDoctorReport(report, p)
	}
	if hasFail {
		return fmt.Errorf("诊断存在失败项；详见上述结果")
	}
	return nil
}

func printDoctorReport(r DoctorReport, p *output.Printer) {
	p.PrintInfo("\n=== XNLH 系统全景自动诊断 (Doctor | 耗时: %d ms) ===\n", r.DurationMs)

	var statusTag string
	switch r.Overall {
	case "HEALTHY":
		statusTag = "\033[32m[HEALTHY - 综合健康]\033[0m"
	case "DEGRADED":
		statusTag = "\033[33m[DEGRADED - 存在亚健康]\033[0m"
	case "CRITICAL":
		statusTag = "\033[31m[CRITICAL - 存在致命故障]\033[0m"
	}
	p.PrintInfo("综合健康指数: %s\n\n", statusTag)

	p.PrintInfo("%-10s %-24s %-8s %-10s %s\n", "分类", "检查项", "状态", "耗时", "明细")
	p.PrintInfo(strings.Repeat("-", 85) + "\n")

	for _, res := range r.Results {
		tag := ""
		switch res.Status {
		case "PASS":
			tag = "\033[32m[PASS]\033[0m"
		case "WARN":
			tag = "\033[33m[WARN]\033[0m"
		case "FAIL":
			tag = "\033[31m[FAIL]\033[0m"
		}
		lat := res.Latency
		if lat == "" {
			lat = "-"
		}
		p.PrintInfo("%-10s %-24s %-16s %-10s %s\n", res.Category, res.Name, tag, lat, res.Detail)
	}

	p.PrintInfo(strings.Repeat("-", 85) + "\n")
	p.PrintInfo("诊断总结: %s\n", r.Summary)
	if r.MostLikely != "" {
		p.PrintInfo("主要风险: \033[31m%s\033[0m\n", r.MostLikely)
		p.PrintInfo("建议操作: %s\n", r.Recommendation)
	}
	p.PrintInfo("\n")
}
