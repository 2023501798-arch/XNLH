package main

import (
	"context"
	"flag"
	"fmt"
	"io"
	"os"
	"strconv"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/ops"
	"xnlh/ops/pkg/serve"
)

const Version = "v0.1.0-alpha"

func main() {
	os.Exit(runApp(os.Args[1:], os.Stdout, os.Stderr))
}

func runApp(args []string, stdout, stderr io.Writer) int {
	if len(args) < 1 {
		printUsage(stdout)
		return 1
	}

	cmd := args[0]
	cmdArgs := args[1:]

	switch cmd {
	case "check":
		return runCheckCmd(cmdArgs, stdout, stderr)
	case "account":
		return runAccountCmd(cmdArgs, stdout, stderr)
	case "probe":
		return runProbeCmd(cmdArgs, stdout, stderr)
	case "trades":
		return runTradesCmd(cmdArgs, stdout, stderr)
	case "deploy":
		return runDeployCmd(cmdArgs, stdout, stderr)
	case "sync":
		return runSyncCmd(cmdArgs, stdout, stderr)
	case "logs":
		return runLogsCmd(cmdArgs, stdout, stderr)
	case "liquidity":
		return runLiquidityCmd(cmdArgs, stdout, stderr)
	case "halt":
		return runHaltCmd(cmdArgs, stdout, stderr)
	case "trip":
		return runTripCmd(cmdArgs, stdout, stderr)
	case "untrip":
		return runUntripCmd(cmdArgs, stdout, stderr)
	case "status":
		return runStatusCmd(cmdArgs, stdout, stderr)
	case "diff":
		return runDiffCmd(cmdArgs, stdout, stderr)
	case "breadth":
		return runBreadthCmd(cmdArgs, stdout, stderr)
	case "serve":
		return runServeCmd(cmdArgs, stdout, stderr)
	case "version", "-v", "--version":
		fmt.Fprintf(stdout, "xnlh-ctl %s (XNLH 外测机动运维工具集)\n", Version)
		return 0
	case "help", "-h", "--help":
		printUsage(stdout)
		return 0
	default:
		fmt.Fprintf(stderr, "未知子命令: %s\n\n", cmd)
		printUsage(stderr)
		return 1
	}
}

func printUsage(w io.Writer) {
	fmt.Fprintln(w, `XNLH 统一外测与极速交互运维工具 (xnlh-ctl)

使用方式:
  xnlh-ctl <子命令> [选项]

子命令:
  check               极速本地与状态体检 (替代 healthcheck.py, < 30ms)
    --remote, --cloud 执行云端生产机远程深度体检 (涵盖服务/断路器/时效, < 500ms)
    --strict          存在 CRIT 致命项时以退出码 1 退出
    --json            以 JSON 格式输出完整体检报告
  breadth             面包度见顶拐点门禁即时核验 (< 10ms, 替代 check_breadth.py)
    --remote, --cloud 直接读取云端生产库最新状态
    --json            以 JSON 格式输出门禁状态
  account             全 DEX 链上资产与持仓审计 (替代 audit_hl_account.py, 零私钥, 自适应代理)
    --account <ADDR>  指定/覆盖 Master 钱包公钥地址 (0x...)
    --json            以 JSON 格式输出资产概览
  probe               单标的机动秒级穿透探针 (查本地键值 + 链上仓位/挂单, < 150ms)
    --symbol <SYM>    指定标的代码 (如: KORU, NBIS, BTC) (必选)
    --account <ADDR>  指定/覆盖 Master 钱包公钥地址 (0x...)
  trades              最近平仓成交与对账快照 (替代 compare_trades.py, < 15ms)
    --limit <N>       查询条数 (默认 15)
    --json            以 JSON 格式输出成交记录
  deploy              极速并发代码发布与断链保护工具 (替代 deploy.py)
    --dry-run         仅打印发布计划与 MD5 预估，不上传执行
    --binary          同步发布本地编译好的 Rust 二进制并进行自动留底
    --no-restart-real 割接过渡模式：仅重启 dashboard 等周边，不重启实盘引擎 xnlh-real
    --no-restart      跳过所有服务重启
    --install-cron    安装/校验远端受管 Crontab (9 行保护)
    --allow-dirty     放行本地未提交改动 (默认拒绝脏树)
  sync                云端生产数据库安全拉取与快照镜像 (消除假对账)
    --db <TYPE>       指定同步库: trading, alpha, universe, all (默认 trading)
    --backup          同步替换前备份本地既有数据库至 backup/
  logs                生产多服务远程日志穿透与高亮流式跟踪
    --service <NAME>  目标服务: real (默认), breadth, heartbeat, doctor, signals, preflight, universe, dash
    --lines <N>       输出最后 N 行日志 (默认 50)
    --follow, -f      持续流式跟踪输出 (Ctrl+C 退出)
    --grep <PATTERN>  关键字正则过滤
  liquidity           L2 订单簿深度与滑点穿透探针 (替代 audit_hl_liquidity.py)
    --symbols <LIST>  逗号分隔标的代码 (如 ARM,NBIS,SAMSUNG, 默认取当前活跃池)
    --max-spread-bps  买卖价差上限 (默认 20.0 bps)
    --min-depth-usd   前 N 档深度名义价值下限 (默认 2000.0 USD)
    --taker-usd       滑点模拟吃单规模 (默认 1000.0 USD)
    --max-slip-pct    滑点上限百分比 (默认 0.15%)
    --levels <N>      统计档位数 (默认 5)
    --output <PATH>   合格标的白名单保存为 JSON 文件
    --json            以 JSON 格式输出完整审计结果
  halt                远程拉停云端实盘撮合引擎 (带 --confirm 护栏)
    --confirm         确认执行停止命令
    --status          查看服务运行与熔断状态
  trip                零私钥注入断路器硬熔断 (停止开仓, 维持出场)
    --confirm         确认执行熔断注入
    --reason <STR>    熔断触发原因
  untrip              复位云端断路器状态 (恢复开仓判定)
    --confirm         确认执行复位命令
  status              查看云端服务与断路器当前状态 (免确认)
  diff                本地 vs 云端生产数据库状态差分比对 (替代手动排障)
    --strict          若存在数据漂移或本地落后以退出码 1 退出
    --verbose, -v     展示全部匹配的影子状态键值
    --json            以 JSON 格式输出完整对比报告
  serve               启动单文件轻量无依赖监控面板 (替代 Python Flask app.py)
    --port <PORT>     监听端口 (默认 8080)
    --no-auth         禁用 Basic Auth 认证 (外测本地免密调试)
  version             查看版本信息
  help                查看帮助信息`)
}

func runCheckCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("check", flag.ContinueOnError)
	fs.SetOutput(stderr)
	strict := fs.Bool("strict", false, "遇到致命异常时退出码非零")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	remote := fs.Bool("remote", false, "执行云端生产机远程深度体检")
	cloud := fs.Bool("cloud", false, "别名：执行云端生产机远程深度体检")
	if err := fs.Parse(args); err != nil {
		return 1
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}

	exitCode, err := ops.RunCheckWithOptions(cfg, ops.CheckOptions{
		Strict: *strict,
		JSON:   *asJSON,
		Remote: *remote || *cloud,
	})
	if err != nil {
		fmt.Fprintf(stderr, "体检执行异常: %v\n", err)
		return 1
	}
	return exitCode
}

func runBreadthCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("breadth", flag.ContinueOnError)
	fs.SetOutput(stderr)
	remote := fs.Bool("remote", false, "通过 SSH 直接查询云端生产数据库")
	cloud := fs.Bool("cloud", false, "别名：直接查询云端生产数据库")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	if err := fs.Parse(args); err != nil {
		return 1
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}

	exitCode, err := ops.RunBreadth(cfg, ops.BreadthOptions{
		Remote: *remote || *cloud,
		JSON:   *asJSON,
	})
	if err != nil {
		fmt.Fprintf(stderr, "面包度查询失败: %v\n", err)
		return 1
	}
	return exitCode
}

func runAccountCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("account", flag.ContinueOnError)
	fs.SetOutput(stderr)
	account := fs.String("account", "", "覆盖 HL 账户公钥地址 (0x...)")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	if err := fs.Parse(args); err != nil {
		return 1
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}
	if *account != "" {
		cfg.AccountAddress = *account
	}

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	if err := ops.RunAccount(ctx, cfg, *asJSON); err != nil {
		fmt.Fprintf(stderr, "账户审计异常: %v\n", err)
		return 1
	}
	return 0
}

func runProbeCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("probe", flag.ContinueOnError)
	fs.SetOutput(stderr)
	symbol := fs.String("symbol", "", "目标标的代码 (必选)")
	account := fs.String("account", "", "覆盖 HL 账户公钥地址 (0x...)")
	if err := fs.Parse(args); err != nil {
		return 1
	}

	if *symbol == "" {
		fmt.Fprintln(stderr, "错误: 必须指定 --symbol <SYM>")
		return 1
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}
	if *account != "" {
		cfg.AccountAddress = *account
	}

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	if err := ops.RunProbe(ctx, cfg, *symbol); err != nil {
		fmt.Fprintf(stderr, "探针执行异常: %v\n", err)
		return 1
	}
	return 0
}

func runTradesCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("trades", flag.ContinueOnError)
	fs.SetOutput(stderr)
	limit := fs.Int("limit", 15, "查询成交记录数量")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	if err := fs.Parse(args); err != nil {
		return 1
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}

	if err := ops.RunTrades(cfg, *limit, *asJSON); err != nil {
		fmt.Fprintf(stderr, "对账查询异常: %v\n", err)
		return 1
	}
	return 0
}

func runDeployCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("deploy", flag.ContinueOnError)
	fs.SetOutput(stderr)
	dryRun := fs.Bool("dry-run", false, "仅打印发布计划与 MD5 预估，不执行实际上传")
	binary := fs.Bool("binary", false, "同步发布本地编译好的 Rust 二进制并进行自动留底")
	noRestartReal := fs.Bool("no-restart-real", false, "不重启实盘服务 xnlh-real")
	noRestart := fs.Bool("no-restart", false, "不重启任何服务")
	installCron := fs.Bool("install-cron", false, "检查并更新远端 crontab 调度任务")
	allowDirty := fs.Bool("allow-dirty", false, "放行本地未提交改动 (默认拒绝脏树)")

	if err := fs.Parse(args); err != nil {
		return 1
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}

	opts := ops.DeployOptions{
		DryRun:        *dryRun,
		Binary:        *binary,
		NoRestartReal: *noRestartReal,
		NoRestart:     *noRestart,
		InstallCron:   *installCron,
		AllowDirty:    *allowDirty,
	}

	exitCode, err := ops.RunDeploy(cfg, opts)
	if err != nil {
		fmt.Fprintf(stderr, "部署执行异常: %v\n", err)
		return exitCode
	}
	return exitCode
}

func runSyncCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("sync", flag.ContinueOnError)
	fs.SetOutput(stderr)
	dbType := fs.String("db", "trading", "指定同步数据库: trading, alpha, universe, all")
	backup := fs.Bool("backup", false, "在替换前备份本地既有数据库")

	if err := fs.Parse(args); err != nil {
		return 1
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}

	opts := ops.SyncOptions{
		DBType: *dbType,
		Backup: *backup,
	}

	exitCode, err := ops.RunSync(cfg, opts)
	if err != nil {
		fmt.Fprintf(stderr, "同步执行异常: %v\n", err)
		return exitCode
	}
	return exitCode
}

func runLogsCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("logs", flag.ContinueOnError)
	fs.SetOutput(stderr)
	service := fs.String("service", "real", "指定目标服务日志: real, breadth, heartbeat, doctor, signals, preflight, universe, dash")
	lines := fs.Int("lines", 50, "展示最后 N 行日志")
	follow := fs.Bool("follow", false, "持续流式跟踪 (Ctrl+C 退出)")
	fs.BoolVar(follow, "f", false, "持续流式跟踪 (简写)")
	grep := fs.String("grep", "", "关键字正则过滤")

	if err := fs.Parse(args); err != nil {
		return 1
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}

	opts := ops.LogsOptions{
		Service: *service,
		Lines:   *lines,
		Follow:  *follow,
		Grep:    *grep,
	}

	exitCode, err := ops.RunLogs(cfg, opts)
	if err != nil {
		fmt.Fprintf(stderr, "日志流异常: %v\n", err)
		return exitCode
	}
	return exitCode
}

func runLiquidityCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("liquidity", flag.ContinueOnError)
	fs.SetOutput(stderr)
	symbols := fs.String("symbols", "", "逗号分隔标的代码 (如 ARM,NBIS,SAMSUNG, 默认取当前活跃池)")
	maxSpread := fs.Float64("max-spread-bps", 20.0, "买卖价差上限 (bps)")
	minDepth := fs.Float64("min-depth-usd", 2000.0, "前 N 档深度名义价值下限 (USD)")
	takerUSD := fs.Float64("taker-usd", 1000.0, "滑点模拟吃单规模 (USD)")
	maxSlip := fs.Float64("max-slip-pct", 0.15, "滑点上限百分比 (%)")
	levels := fs.Int("levels", 5, "统计档位数")
	outputJSON := fs.String("output", "", "合格标的白名单保存为 JSON 文件")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出完整审计结果")

	if err := fs.Parse(args); err != nil {
		return 1
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}

	opts := ops.LiquidityOptions{
		Symbols:        *symbols,
		MaxSpreadBps:   *maxSpread,
		MinDepthUSD:    *minDepth,
		TakerUSD:       *takerUSD,
		MaxSlippagePct: *maxSlip,
		DepthLevels:    *levels,
		OutputJSON:     *outputJSON,
		AsJSON:         *asJSON,
	}

	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()

	exitCode, err := ops.RunLiquidity(ctx, cfg, opts)
	if err != nil {
		fmt.Fprintf(stderr, "流动性审计异常: %v\n", err)
		return exitCode
	}
	return exitCode
}

func runHaltCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("halt", flag.ContinueOnError)
	fs.SetOutput(stderr)
	confirm := fs.Bool("confirm", false, "二次确认停止云端实盘引擎")
	status := fs.Bool("status", false, "仅查询运行状态")
	if err := fs.Parse(args); err != nil {
		return 1
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}

	opts := ops.ControlOptions{
		Action:  ops.ActionHalt,
		Confirm: *confirm,
		Status:  *status,
	}

	exitCode, err := ops.RunControl(cfg, opts)
	if err != nil {
		fmt.Fprintf(stderr, "控制执行异常: %v\n", err)
		return exitCode
	}
	return exitCode
}

func runTripCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("trip", flag.ContinueOnError)
	fs.SetOutput(stderr)
	confirm := fs.Bool("confirm", false, "二次确认向生产机注入断路器硬熔断")
	reason := fs.String("reason", "manual_emergency_trip_by_ops", "指定熔断原因")
	if err := fs.Parse(args); err != nil {
		return 1
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}

	opts := ops.ControlOptions{
		Action:  ops.ActionTrip,
		Confirm: *confirm,
		Reason:  *reason,
	}

	exitCode, err := ops.RunControl(cfg, opts)
	if err != nil {
		fmt.Fprintf(stderr, "熔断执行异常: %v\n", err)
		return exitCode
	}
	return exitCode
}

func runUntripCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("untrip", flag.ContinueOnError)
	fs.SetOutput(stderr)
	confirm := fs.Bool("confirm", false, "二次确认复位云端生产断路器")
	if err := fs.Parse(args); err != nil {
		return 1
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}

	opts := ops.ControlOptions{
		Action:  ops.ActionUntrip,
		Confirm: *confirm,
	}

	exitCode, err := ops.RunControl(cfg, opts)
	if err != nil {
		fmt.Fprintf(stderr, "复位执行异常: %v\n", err)
		return exitCode
	}
	return exitCode
}

func runStatusCmd(args []string, stdout, stderr io.Writer) int {
	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}

	opts := ops.ControlOptions{
		Action: ops.ActionStatus,
		Status: true,
	}

	exitCode, err := ops.RunControl(cfg, opts)
	if err != nil {
		fmt.Fprintf(stderr, "状态查询异常: %v\n", err)
		return exitCode
	}
	return exitCode
}

func runDiffCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("diff", flag.ContinueOnError)
	fs.SetOutput(stderr)
	strict := fs.Bool("strict", false, "存在差异或本地落后时退出码非零")
	verbose := fs.Bool("verbose", false, "显示所有匹配的参数详情")
	fs.BoolVar(verbose, "v", false, "显示所有匹配的参数详情 (简写)")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	if err := fs.Parse(args); err != nil {
		return 1
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}

	opts := ops.DiffOptions{
		AsJSON:  *asJSON,
		Strict:  *strict,
		Verbose: *verbose,
	}

	exitCode, err := ops.RunDiff(cfg, opts)
	if err != nil {
		fmt.Fprintf(stderr, "对账执行异常: %v\n", err)
		return exitCode
	}
	return exitCode
}

func runServeCmd(args []string, stdout, stderr io.Writer) int {
	fs := flag.NewFlagSet("serve", flag.ContinueOnError)
	fs.SetOutput(stderr)
	port := fs.Int("port", 8080, "面板 HTTP 监听端口")
	noAuth := fs.Bool("no-auth", false, "禁用 Basic Auth 登录认证")
	if err := fs.Parse(args); err != nil {
		return 1
	}

	portSpecified := false
	fs.Visit(func(f *flag.Flag) {
		if f.Name == "port" {
			portSpecified = true
		}
	})
	if !portSpecified {
		if envPort := os.Getenv("DASHBOARD_PORT"); envPort != "" {
			if p, err := strconv.Atoi(envPort); err == nil && p > 0 {
				*port = p
			}
		}
	}

	cfg, err := config.LoadConfig()
	if err != nil {
		fmt.Fprintf(stderr, "配置加载失败: %v\n", err)
		return 1
	}

	opts := serve.ServerOptions{
		Port:   *port,
		NoAuth: *noAuth,
	}

	if err := serve.RunServer(cfg, opts); err != nil {
		fmt.Fprintf(stderr, "面板运行异常: %v\n", err)
		return 1
	}
	return 0
}
