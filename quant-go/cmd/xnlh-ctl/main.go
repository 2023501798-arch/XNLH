package main

import (
	"context"
	"flag"
	"fmt"
	"os"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/ops"
)

const Version = "v0.1.0-alpha"

func main() {
	if len(os.Args) < 2 {
		printUsage()
		os.Exit(1)
	}

	cmd := os.Args[1]
	args := os.Args[2:]

	switch cmd {
	case "check":
		runCheckCmd(args)
	case "account":
		runAccountCmd(args)
	case "probe":
		runProbeCmd(args)
	case "trades":
		runTradesCmd(args)
	case "version", "-v", "--version":
		fmt.Printf("xnlh-ctl %s (XNLH 外测机动运维工具集)\n", Version)
	case "help", "-h", "--help":
		printUsage()
	default:
		fmt.Fprintf(os.Stderr, "未知子命令: %s\n\n", cmd)
		printUsage()
		os.Exit(1)
	}
}

func printUsage() {
	fmt.Println(`XNLH 统一外测与极速交互运维工具 (xnlh-ctl)

使用方式:
  xnlh-ctl <子命令> [选项]

子命令:
  check               极速本地与状态体检 (替代 healthcheck.py, < 30ms)
    --strict          存在 CRIT 致命项时以退出码 1 退出
    --json            以 JSON 格式输出完整体检报告
  account             全 DEX 链上资产与持仓审计 (替代 audit_hl_account.py, 零私钥, < 200ms)
    --account <ADDR>  指定/覆盖 Master 钱包公钥地址 (0x...)
    --json            以 JSON 格式输出资产概览
  probe               单标的机动秒级穿透探针 (查本地键值 + 链上仓位/挂单, < 150ms)
    --symbol <SYM>    指定标的代码 (如: KORU, NBIS, BTC) (必选)
    --account <ADDR>  指定/覆盖 Master 钱包公钥地址 (0x...)
  trades              最近平仓成交与对账快照 (替代 compare_trades.py, < 15ms)
    --limit <N>       查询条数 (默认 15)
    --json            以 JSON 格式输出成交记录
  version             查看版本信息
  help                查看帮助信息`)
}

func runCheckCmd(args []string) {
	fs := flag.NewFlagSet("check", flag.ExitOnError)
	strict := fs.Bool("strict", false, "遇到致命异常时退出码非零")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	if err := fs.Parse(args); err != nil {
		fmt.Fprintf(os.Stderr, "参数解析失败: %v\n", err)
		os.Exit(1)
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(os.Stderr, "配置加载失败: %v\n", err)
		os.Exit(1)
	}

	exitCode, err := ops.RunCheck(cfg, *strict, *asJSON)
	if err != nil {
		fmt.Fprintf(os.Stderr, "体检执行异常: %v\n", err)
		os.Exit(1)
	}
	os.Exit(exitCode)
}

func runAccountCmd(args []string) {
	fs := flag.NewFlagSet("account", flag.ExitOnError)
	account := fs.String("account", "", "覆盖 HL 账户公钥地址 (0x...)")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	if err := fs.Parse(args); err != nil {
		fmt.Fprintf(os.Stderr, "参数解析失败: %v\n", err)
		os.Exit(1)
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(os.Stderr, "配置加载失败: %v\n", err)
		os.Exit(1)
	}
	if *account != "" {
		cfg.AccountAddress = *account
	}

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	if err := ops.RunAccount(ctx, cfg, *asJSON); err != nil {
		fmt.Fprintf(os.Stderr, "账户审计异常: %v\n", err)
		os.Exit(1)
	}
}

func runProbeCmd(args []string) {
	fs := flag.NewFlagSet("probe", flag.ExitOnError)
	symbol := fs.String("symbol", "", "目标标的代码 (必选)")
	account := fs.String("account", "", "覆盖 HL 账户公钥地址 (0x...)")
	if err := fs.Parse(args); err != nil {
		fmt.Fprintf(os.Stderr, "参数解析失败: %v\n", err)
		os.Exit(1)
	}

	if *symbol == "" {
		fmt.Fprintln(os.Stderr, "错误: 必须指定 --symbol <SYM>")
		os.Exit(1)
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(os.Stderr, "配置加载失败: %v\n", err)
		os.Exit(1)
	}
	if *account != "" {
		cfg.AccountAddress = *account
	}

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	if err := ops.RunProbe(ctx, cfg, *symbol); err != nil {
		fmt.Fprintf(os.Stderr, "探针执行异常: %v\n", err)
		os.Exit(1)
	}
}

func runTradesCmd(args []string) {
	fs := flag.NewFlagSet("trades", flag.ExitOnError)
	limit := fs.Int("limit", 15, "查询成交记录数量")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	if err := fs.Parse(args); err != nil {
		fmt.Fprintf(os.Stderr, "参数解析失败: %v\n", err)
		os.Exit(1)
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(os.Stderr, "配置加载失败: %v\n", err)
		os.Exit(1)
	}

	if err := ops.RunTrades(cfg, *limit, *asJSON); err != nil {
		fmt.Fprintf(os.Stderr, "对账查询异常: %v\n", err)
		os.Exit(1)
	}
}
