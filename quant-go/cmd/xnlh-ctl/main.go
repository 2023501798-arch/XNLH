package main

import (
	"context"
	"flag"
	"fmt"
	"io"
	"os"
	"strconv"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/ops"
	"xnlh/ops/pkg/output"
	"xnlh/ops/pkg/serve"
)

const Version = "v0.2.0-beta"

// GlobalFlags 保存全局通用命令行标志
type GlobalFlags struct {
	OutputFormat string
	Quiet        bool
	Verbose      bool
	Timeout      time.Duration
	ConfigFile   string
	NoColor      bool
}

func main() {
	os.Exit(runApp(os.Args[1:], os.Stdout, os.Stderr))
}

func runApp(args []string, stdout, stderr io.Writer) int {
	if len(args) < 1 {
		printUsage(stdout)
		return 1
	}

	// 1. 预提取全局标志与子命令参数
	gFlags, subCmd, subArgs := parseGlobalFlags(args)

	// 2. 初始化统一输出器
	fmtType := output.ParseFormat(gFlags.OutputFormat)
	printer := output.NewPrinter(stdout, stderr, fmtType, gFlags.NoColor, gFlags.Quiet, gFlags.Verbose)

	if subCmd == "" {
		printUsage(stdout)
		return 1
	}

	// 3. 处理全局帮助与版本
	switch subCmd {
	case "version", "-v", "--version":
		fmt.Fprintf(stdout, "xnlh-ctl %s (XNLH 统一外测与日常运维控制台)\n", Version)
		return 0
	case "help", "-h", "--help":
		printUsage(stdout)
		return 0
	case "calendar":
		return runCalendarCmd(subArgs, stdout, stderr)
	case "workspace":
		return runWorkspaceCmd(subArgs, gFlags, stdout, stderr)
	case "overview":
		return runOverviewCmd(subArgs, gFlags, stdout, stderr)
	}

	// 4. 加载集中配置
	cfg, err := config.LoadConfigWithOptions(config.LoadOptions{
		ConfigFile:   gFlags.ConfigFile,
		Timeout:      gFlags.Timeout,
		OutputFormat: gFlags.OutputFormat,
	})
	if err != nil {
		printer.PrintError("配置加载失败: %v", err)
		return 2
	}

	// 5. 子命令路由分发
	switch subCmd {
	case "check":
		return runCheckCmd(subArgs, cfg, printer)
	case "breadth":
		return runBreadthCmd(subArgs, cfg, printer)
	case "account":
		return runAccountCmd(subArgs, cfg, printer)
	case "probe":
		return runProbeCmd(subArgs, cfg, printer)
	case "trades":
		return runTradesCmd(subArgs, cfg, printer)
	case "compare":
		return runCompareCmd(subArgs, cfg, printer)
	case "deploy":
		return runDeployCmd(subArgs, cfg, printer)
	case "sync":
		return runSyncCmd(subArgs, cfg, printer)
	case "logs":
		return runLogsCmd(subArgs, cfg, printer)
	case "liquidity":
		return runLiquidityCmd(subArgs, cfg, printer)
	case "halt":
		return runHaltCmd(subArgs, cfg, printer)
	case "trip":
		return runTripCmd(subArgs, cfg, printer)
	case "untrip":
		return runUntripCmd(subArgs, cfg, printer)
	case "resume-review":
		return runResumeReviewCmd(subArgs, cfg, printer)
	case "status":
		return runStatusCmd(subArgs, cfg, printer)
	case "diff":
		return runDiffCmd(subArgs, cfg, printer)
	case "serve":
		return runServeCmd(subArgs, cfg, printer)
	case "config":
		return runConfigCmd(subArgs, cfg, printer)
	case "doctor":
		return runDoctorCmd(subArgs, cfg, printer)
	case "reconcile":
		return runReconcileCmd(subArgs, cfg, printer)
	case "db":
		return runDBCmd(subArgs, cfg, printer)
	default:
		printer.PrintError("未知子命令: %s", subCmd)
		fmt.Fprintln(stderr)
		printUsage(stderr)
		return 2
	}
}

func parseGlobalFlags(args []string) (GlobalFlags, string, []string) {
	var g GlobalFlags
	var cleaned []string
	subCmd := ""
	subArgs := []string{}

	i := 0
	for i < len(args) {
		arg := args[i]
		switch {
		case arg == "--json":
			g.OutputFormat = "json"
		case arg == "--quiet" || arg == "-q":
			g.Quiet = true
		case arg == "--verbose":
			g.Verbose = true
		case arg == "--no-color":
			g.NoColor = true
		case arg == "--output" || arg == "-o":
			if i+1 < len(args) {
				g.OutputFormat = args[i+1]
				i++
			}
		case strings.HasPrefix(arg, "--output="):
			g.OutputFormat = strings.TrimPrefix(arg, "--output=")
		case arg == "--timeout":
			if i+1 < len(args) {
				if d, err := time.ParseDuration(args[i+1]); err == nil {
					g.Timeout = d
				}
				i++
			}
		case strings.HasPrefix(arg, "--timeout="):
			if d, err := time.ParseDuration(strings.TrimPrefix(arg, "--timeout=")); err == nil {
				g.Timeout = d
			}
		case arg == "--config" || arg == "-c":
			if i+1 < len(args) {
				g.ConfigFile = args[i+1]
				i++
			}
		case strings.HasPrefix(arg, "--config="):
			g.ConfigFile = strings.TrimPrefix(arg, "--config=")
		default:
			cleaned = append(cleaned, arg)
		}
		i++
	}

	if len(cleaned) > 0 {
		subCmd = cleaned[0]
		subArgs = cleaned[1:]
	}

	return g, subCmd, subArgs
}

func printUsage(w io.Writer) {
	fmt.Fprintln(w, `XNLH 统一外测与极速运维控制台 (xnlh-ctl)

使用方式:
  xnlh-ctl [全局选项] <子命令> [选项]

全局选项:
  --output, -o <FMT>  指定输出格式: table (默认), json, compact, raw
  --json              快速切换至 JSON 格式输出 (--output json 简写)
  --quiet, -q         静默模式: 仅输出核心结果，屏蔽过程诊断
  --verbose           详细调试模式: 输出网络与子命令执行明细
  --timeout <DUR>     网络/命令超时 (如 5s, 15s)
  --config, -c <PATH> 指定配置文件或 .env 路径
  --no-color          禁用终端 ANSI 颜色转义

核心子命令:
  workspace check     本地开发准备检查（不读账户配置、不联网、不改工作区）
    --root <PATH>     指定工作区；--python / --data-dir / --target-dir 选择本地输入
  overview            简明运行总览 --remote 或 --input <采集JSON>（不读库）
  calendar            只读日历查询 --file <sessions.json> --date YYYY-MM-DD [--market US|KR]
  check               本地数据库/副本与服务状态核查
    --remote, --cloud 只查云端服务/资源/日志（不读库）
    --snapshot <PATH> 核查已获批下载的本地副本（不自动获取生产库）
    --strict          存在 CRIT 致命项时以退出码 1 退出
  breadth             面包度见顶拐点门禁即时核验 (< 10ms, 替代 check_breadth.py)
    --remote, --cloud 直接读取云端生产库最新状态
  account             全 DEX 链上资产与持仓审计 (零私钥, 自适应代理)
    --account <ADDR>  指定/覆盖 Master 钱包公钥地址 (0x...)
  probe               单标的机动秒级穿透探针 (查本地键值 + 链上仓位/挂单)
    --symbol <SYM>    指定标的代码 (如: KORU, NBIS, BTC) (必选)
  trades              最近平仓成交快照 (快速查看最近平仓，< 10ms)
    --limit <N>       查询条数 (默认 15)
  compare             实盘 vs 回测逐笔同源对账 (毫秒级，替代 compare_trades.py)
    --limit <N>       核对最近 N 笔平仓成交 (默认 15)
    --days <N>        回测时间跨度天数 (默认 7)
    --live-db <PATH>  指定本地实盘库 (默认 data/trading_log.db)
    --alpha-db <PATH> 指定回测行情库 (默认 data/alpha_os.db)
    --max-delay <SEC> 入场时间对齐最大容差秒数 (默认 120)
    --max-slip <F>    进出场价格滑点容差 (默认 0.02, 即 2%)
    --sync            对账前先自动通过事务快照拉取云端生产库
  deploy              极速并发代码发布与断链保护工具 (替代 deploy.py)
    --dry-run         仅打印发布计划与 MD5 预估，不上传执行
    --binary          同步发布本地编译好的 Rust 二进制并进行自动留底
    --no-restart-real 割接过渡模式：仅重启 dashboard 等周边，不重启实盘引擎
    --no-restart      跳过所有服务重启
  sync                云端生产数据库安全拉取与快照镜像 (消除假对账)
    --db <TYPE>       指定同步库: trading, alpha, universe, all (默认 trading)
    --backup          同步替换前备份本地既有数据库
  logs                生产多服务远程日志穿透与高亮流式跟踪
    --service <NAME>  目标服务: real (默认), breadth, heartbeat, doctor, signals, preflight, universe, dash
    --lines <N>       输出最后 N 行日志 (默认 50)
    --follow, -f      持续流式跟踪输出 (Ctrl+C 退出)
  halt                远程拉停云端实盘撮合引擎 (带 --confirm 护栏)
  trip                零私钥注入断路器硬熔断 (带 --confirm 护栏)
  untrip              复位云端断路器状态 (带 --confirm 护栏)
  resume-review       从 10% 回撤复盘节点恢复 (--reason 必填，带 --confirm 护栏)
  status              查看云端服务/日志（不查询生产财务）
    --snapshot <PATH> 只核查指定本地副本，不发起 SSH
  diff                本地数据库 vs 指定本地副本的状态差分
    --snapshot <PATH> 必填；不会自动创建或下载远端备份
    --strict          若存在数据漂移或本地落后以退出码 1 退出
  doctor              本地输入/API/云端服务诊断（远端不读库）
    --snapshot <PATH> 替换本地数据库检查输入
  reconcile           链上真实事实 vs 本地 SQLite 账本逐笔只读对账
  db                  数据库多维只读诊断 (freshness / tables / stats / integrity)
  config              统一配置查看与诊断
    show              查看当前生效配置 (敏感信息自动脱敏)
    check             检查配置文件、数据库与私钥连通性
  serve               启动单文件轻量无依赖监控面板 (替代 Python Flask app.py)
    --host <HOST>     监听地址 (默认 127.0.0.1 安全回环)
    --port <PORT>     监听端口 (默认 8080)
    --no-auth         禁用 Basic Auth 登录认证 (仅限内网/回环)
  version             查看版本信息
  help                查看帮助信息`)
}

func runCheckCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("check", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	strict := fs.Bool("strict", false, "遇到致命异常时退出码非零")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	snapshot := fs.String("snapshot", "", "已获批下载的本地 SQLite 副本（不自动取生产库）")
	remote := fs.Bool("remote", false, "只检查云端服务/资源/日志，不读生产数据库")
	cloud := fs.Bool("cloud", false, "别名：只查云端服务/资源/日志（不读库）")
	if err := fs.Parse(args); err != nil {
		return 2
	}
	explicitSnapshot := false
	fs.Visit(func(f *flag.Flag) {
		if f.Name == "snapshot" {
			explicitSnapshot = true
		}
	})
	if explicitSnapshot && strings.TrimSpace(*snapshot) == "" {
		p.PrintError("--snapshot 需要非空的本地副本路径")
		return 2
	}
	if fs.NArg() != 0 {
		p.PrintError("不支持的位置参数: %v", fs.Args())
		return 2
	}

	jsonOutput := *asJSON || p.Format() == output.FormatJSON
	exitCode, err := ops.RunCheckWithOptions(cfg, ops.CheckOptions{
		Strict:       *strict,
		JSON:         jsonOutput,
		Remote:       *remote || *cloud,
		SnapshotPath: *snapshot,
	})
	if err != nil {
		p.PrintError("体检执行异常: %v", err)
		return 2
	}
	return exitCode
}

func runBreadthCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("breadth", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	remote := fs.Bool("remote", false, "通过 SSH 直接查询云端生产数据库")
	cloud := fs.Bool("cloud", false, "别名：直接查询云端生产数据库")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	if err := fs.Parse(args); err != nil {
		return 2
	}

	jsonOutput := *asJSON || p.Format() == output.FormatJSON
	exitCode, err := ops.RunBreadth(cfg, ops.BreadthOptions{
		Remote: *remote || *cloud,
		JSON:   jsonOutput,
	})
	if err != nil {
		p.PrintError("面包度查询失败: %v", err)
		return 2
	}
	return exitCode
}

func runAccountCmd(args []string, cfg *config.Config, p *output.Printer) int {
	subCmd := "summary"
	var remainingArgs []string
	if len(args) > 0 && !strings.HasPrefix(args[0], "-") {
		subCmd = strings.ToLower(args[0])
		remainingArgs = args[1:]
	} else {
		remainingArgs = args
	}

	fs := flag.NewFlagSet("account", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	account := fs.String("account", "", "覆盖 HL 账户公钥地址 (0x...)")
	watch := fs.Bool("watch", false, "持续监视刷新 (Ctrl+C 退出)")
	fs.BoolVar(watch, "w", false, "持续监视刷新 (简写)")
	interval := fs.Duration("interval", 3*time.Second, "watch 刷新间隔 (默认 3s)")
	limit := fs.Int("limit", 15, "fills 历史条数 (默认 15)")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	if err := fs.Parse(remainingArgs); err != nil {
		return 2
	}

	if *account != "" {
		cfg.AccountAddress = *account
	}

	jsonOutput := *asJSON || p.Format() == output.FormatJSON
	if jsonOutput {
		p = output.NewPrinter(p.Stdout(), p.Stderr(), output.FormatJSON, true, p.IsQuiet(), p.IsVerbose())
	}

	timeout := cfg.Timeout
	if *watch {
		timeout = 24 * time.Hour
	}
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()

	opts := ops.AccountOptions{
		SubCommand:    subCmd,
		Watch:         *watch,
		WatchInterval: *interval,
		Limit:         *limit,
	}

	if err := ops.RunAccountWithOptions(ctx, cfg, p, opts); err != nil {
		p.PrintError("账户审计异常: %v", err)
		return 2
	}
	return 0
}

func runProbeCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("probe", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	symbol := fs.String("symbol", "", "目标标的代码 (必选)")
	account := fs.String("account", "", "覆盖 HL 账户公钥地址 (0x...)")
	if err := fs.Parse(args); err != nil {
		return 2
	}

	if *symbol == "" {
		p.PrintError("必须指定 --symbol <SYM>")
		return 2
	}

	if *account != "" {
		cfg.AccountAddress = *account
	}

	ctx, cancel := context.WithTimeout(context.Background(), cfg.Timeout)
	defer cancel()

	if err := ops.RunProbe(ctx, cfg, *symbol); err != nil {
		p.PrintError("探针执行异常: %v", err)
		return 2
	}
	return 0
}

func runTradesCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("trades", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	limit := fs.Int("limit", 15, "查询成交记录数量")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	if err := fs.Parse(args); err != nil {
		return 2
	}

	jsonOutput := *asJSON || p.Format() == output.FormatJSON
	if err := ops.RunTrades(cfg, *limit, jsonOutput); err != nil {
		p.PrintError("对账查询异常: %v", err)
		return 2
	}
	return 0
}

func runCompareCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("compare", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	limit := fs.Int("limit", 15, "核对最近 N 笔平仓成交")
	days := fs.Int("days", 7, "回测时间跨度天数")
	liveDB := fs.String("live-db", "", "指定本地实盘库路径 (默认 data/trading_log.db)")
	alphaDB := fs.String("alpha-db", "", "指定回测行情库路径 (默认 data/alpha_os.db)")
	rustBin := fs.String("rust-bin", "", "指定 Rust backtest-cli 二进制路径 (默认自动探测)")
	maxDelay := fs.Float64("max-delay", 120.0, "入场时间对齐最大容差秒数")
	maxSlip := fs.Float64("max-slip", 0.02, "进出场价格滑点容差 (0.02 = 2%)")
	syncRemote := fs.Bool("sync", false, "对账前先自动通过事务快照拉取云端生产库")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	if err := fs.Parse(args); err != nil {
		return 2
	}

	opts := ops.CompareOptions{
		Limit:        *limit,
		Days:         *days,
		LiveDBPath:   *liveDB,
		AlphaDBPath:  *alphaDB,
		RustBinPath:  *rustBin,
		MaxDelaySec:  *maxDelay,
		MaxPriceSlip: *maxSlip,
		SyncRemote:   *syncRemote,
		JSON:         *asJSON || p.Format() == output.FormatJSON,
	}

	exitCode, err := ops.RunCompare(cfg, opts, p)
	if err != nil {
		p.PrintError("实盘 vs 回测对账异常: %v", err)
		return 2
	}
	return exitCode
}

func runDeployCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("deploy", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	dryRun := fs.Bool("dry-run", false, "仅打印发布计划与 MD5 预估，不执行实际上传")
	binary := fs.Bool("binary", false, "同步发布本地编译好的 Rust 二进制并进行自动留底")
	noRestartReal := fs.Bool("no-restart-real", false, "不重启实盘服务 xnlh-real")
	noRestart := fs.Bool("no-restart", false, "不重启任何服务")
	installCron := fs.Bool("install-cron", false, "检查并更新远端 crontab 调度任务")
	allowDirty := fs.Bool("allow-dirty", false, "放行本地未提交改动 (默认拒绝脏树)")
	if err := fs.Parse(args); err != nil {
		return 2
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
		p.PrintError("部署执行异常: %v", err)
		return exitCode
	}
	return exitCode
}

func runSyncCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("sync", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	dbType := fs.String("db", "trading", "指定同步数据库: trading, alpha, universe, all")
	backup := fs.Bool("backup", false, "在替换前备份本地既有数据库")
	if err := fs.Parse(args); err != nil {
		return 2
	}

	opts := ops.SyncOptions{
		DBType: *dbType,
		Backup: *backup,
	}

	exitCode, err := ops.RunSync(cfg, opts)
	if err != nil {
		p.PrintError("同步执行异常: %v", err)
		return exitCode
	}
	return exitCode
}

func runLogsCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("logs", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	service := fs.String("service", "real", "指定目标服务日志: real, breadth, heartbeat, doctor, signals, preflight, universe, dash")
	lines := fs.Int("lines", 50, "展示最后 N 行日志")
	follow := fs.Bool("follow", false, "持续流式跟踪 (Ctrl+C 退出)")
	fs.BoolVar(follow, "f", false, "持续流式跟踪 (简写)")
	grep := fs.String("grep", "", "关键字正则过滤")
	if err := fs.Parse(args); err != nil {
		return 2
	}

	opts := ops.LogsOptions{
		Service: *service,
		Lines:   *lines,
		Follow:  *follow,
		Grep:    *grep,
	}

	exitCode, err := ops.RunLogs(cfg, opts)
	if err != nil {
		p.PrintError("日志流异常: %v", err)
		return exitCode
	}
	return exitCode
}

func runLiquidityCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("liquidity", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	symbols := fs.String("symbols", "", "逗号分隔标的代码 (如 ARM,NBIS,SAMSUNG, 默认取当前活跃池)")
	maxSpread := fs.Float64("max-spread-bps", 20.0, "买卖价差上限 (bps)")
	minDepth := fs.Float64("min-depth-usd", 2000.0, "前 N 档深度名义价值下限 (USD)")
	takerUSD := fs.Float64("taker-usd", 1000.0, "滑点模拟吃单规模 (USD)")
	maxSlip := fs.Float64("max-slip-pct", 0.15, "滑点上限百分比 (%)")
	levels := fs.Int("levels", 5, "统计档位数")
	outputJSON := fs.String("output", "", "合格标的白名单保存为 JSON 文件")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出完整审计结果")
	if err := fs.Parse(args); err != nil {
		return 2
	}

	opts := ops.LiquidityOptions{
		Symbols:        *symbols,
		MaxSpreadBps:   *maxSpread,
		MinDepthUSD:    *minDepth,
		TakerUSD:       *takerUSD,
		MaxSlippagePct: *maxSlip,
		DepthLevels:    *levels,
		OutputJSON:     *outputJSON,
		AsJSON:         *asJSON || p.Format() == output.FormatJSON,
	}

	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()

	exitCode, err := ops.RunLiquidity(ctx, cfg, opts)
	if err != nil {
		p.PrintError("流动性审计异常: %v", err)
		return exitCode
	}
	return exitCode
}

func runHaltCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("halt", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	confirm := fs.Bool("confirm", false, "二次确认停止云端实盘引擎")
	status := fs.Bool("status", false, "仅查询运行状态")
	if err := fs.Parse(args); err != nil {
		return 2
	}

	opts := ops.ControlOptions{
		Action:  ops.ActionHalt,
		Confirm: *confirm,
		Status:  *status,
	}

	exitCode, err := ops.RunControl(cfg, opts)
	if err != nil {
		p.PrintError("控制执行异常: %v", err)
		return exitCode
	}
	return exitCode
}

func runTripCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("trip", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	confirm := fs.Bool("confirm", false, "二次确认向生产机注入断路器硬熔断")
	reason := fs.String("reason", "manual_emergency_trip_by_ops", "指定熔断原因")
	if err := fs.Parse(args); err != nil {
		return 2
	}

	opts := ops.ControlOptions{
		Action:  ops.ActionTrip,
		Confirm: *confirm,
		Reason:  *reason,
	}

	exitCode, err := ops.RunControl(cfg, opts)
	if err != nil {
		p.PrintError("熔断执行异常: %v", err)
		return exitCode
	}
	return exitCode
}

func runUntripCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("untrip", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	confirm := fs.Bool("confirm", false, "二次确认复位云端生产断路器")
	if err := fs.Parse(args); err != nil {
		return 2
	}

	opts := ops.ControlOptions{
		Action:  ops.ActionUntrip,
		Confirm: *confirm,
	}

	exitCode, err := ops.RunControl(cfg, opts)
	if err != nil {
		p.PrintError("复位执行异常: %v", err)
		return exitCode
	}
	return exitCode
}

func runResumeReviewCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("resume-review", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	confirm := fs.Bool("confirm", false, "二次确认从回撤复盘节点恢复")
	reason := fs.String("reason", "", "复盘结论，写入账本")
	if err := fs.Parse(args); err != nil {
		return 2
	}
	exitCode, err := ops.RunControl(cfg, ops.ControlOptions{
		Action:  ops.ActionResumeReview,
		Confirm: *confirm,
		Reason:  *reason,
	})
	if err != nil {
		p.PrintError("恢复执行异常: %v", err)
	}
	return exitCode
}

func runStatusCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("status", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	snapshot := fs.String("snapshot", "", "只读核查指定本地副本；未指定则仅查云端服务/日志")
	asJSON := fs.Bool("json", false, "输出JSON")
	if err := fs.Parse(args); err != nil {
		return 2
	}
	explicitSnapshot := false
	fs.Visit(func(f *flag.Flag) {
		if f.Name == "snapshot" {
			explicitSnapshot = true
		}
	})
	if explicitSnapshot && strings.TrimSpace(*snapshot) == "" {
		p.PrintError("--snapshot 需要非空的本地副本路径")
		return 2
	}
	if fs.NArg() != 0 {
		p.PrintError("不支持的位置参数: %v", fs.Args())
		return 2
	}

	code, err := ops.RunControl(cfg, ops.ControlOptions{Action: ops.ActionStatus, Status: true, SnapshotPath: *snapshot, JSON: *asJSON || p.Format() == output.FormatJSON})
	if err != nil {
		p.PrintError("状态查询异常: %v", err)
	}
	return code
}

func runDiffCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("diff", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	strict := fs.Bool("strict", false, "存在差异或本地落后时退出码非零")
	verbose := fs.Bool("verbose", false, "显示所有匹配的参数详情")
	fs.BoolVar(verbose, "v", false, "显示所有匹配的参数详情 (简写)")
	snapshot := fs.String("snapshot", "", "已获批下载的本地对照副本；不自动连接云端")
	asJSON := fs.Bool("json", false, "以 JSON 格式输出")
	if err := fs.Parse(args); err != nil {
		return 2
	}

	opts := ops.DiffOptions{SnapshotPath: *snapshot,
		AsJSON:  *asJSON || p.Format() == output.FormatJSON,
		Strict:  *strict,
		Verbose: *verbose || p.IsVerbose(),
	}

	exitCode, err := ops.RunDiff(cfg, opts)
	if err != nil {
		p.PrintError("对账执行异常: %v", err)
		return exitCode
	}
	return exitCode
}

func runServeCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("serve", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	host := fs.String("host", "127.0.0.1", "面板 HTTP 监听地址 (默认 127.0.0.1 安全回环)")
	port := fs.Int("port", 8080, "面板 HTTP 监听端口")
	noAuth := fs.Bool("no-auth", false, "禁用 Basic Auth 登录认证")
	if err := fs.Parse(args); err != nil {
		return 2
	}

	portSpecified := false
	fs.Visit(func(f *flag.Flag) {
		if f.Name == "port" {
			portSpecified = true
		}
	})
	if !portSpecified {
		if envPort := os.Getenv("DASHBOARD_PORT"); envPort != "" {
			if pt, err := strconv.Atoi(envPort); err == nil && pt > 0 {
				*port = pt
			}
		}
	}

	opts := serve.ServerOptions{
		Host:   *host,
		Port:   *port,
		NoAuth: *noAuth,
	}

	if err := serve.RunServer(cfg, opts); err != nil {
		p.PrintError("面板运行异常: %v", err)
		return 2
	}
	return 0
}

func runConfigCmd(args []string, cfg *config.Config, p *output.Printer) int {
	action := "show"
	if len(args) > 0 {
		action = strings.ToLower(args[0])
	}

	switch action {
	case "show":
		masked := cfg.Masked()
		if p.Format() == output.FormatJSON {
			if err := p.PrintJSON(masked); err != nil {
				p.PrintError("%v", err)
				return 2
			}
			return 0
		}
		p.PrintInfo("\n=== XNLH 当前运行配置 (已自动脱敏) ===\n")
		p.PrintInfo("  • 项目根目录 (ProjectRoot):    %s\n", masked.ProjectRoot)
		p.PrintInfo("  • 数据持久目录 (DataDir):      %s\n", masked.DataDir)
		p.PrintInfo("  • 交易账本数据库 (TradingDB):   %s\n", masked.TradingDBPath)
		p.PrintInfo("  • 选股状态机库 (UniverseDB):    %s\n", masked.UniverseDBPath)
		p.PrintInfo("  • 链上账户地址 (Account):      %s\n", masked.AccountAddress)
		p.PrintInfo("  • 云端主机目标 (CloudHost):    %s:%s (user: %s)\n", masked.CloudHost, masked.SSHPort, masked.SSHUser)
		p.PrintInfo("  • SSH 密钥路径 (SSHKey):       %s\n", masked.SSHKeyPath)
		p.PrintInfo("  • Hyperliquid API:            %s\n", masked.HyperliquidAPI)
		p.PrintInfo("  • 网络代理覆盖 (Proxy):        %s\n", masked.ProxyEndpoint)
		p.PrintInfo("  • 命令超时设置 (Timeout):      %v (重试: %d 次)\n", masked.Timeout, masked.Retry)
		p.PrintInfo("  • 输出偏好格式 (Output):       %s\n\n", p.Format())
		return 0

	case "check":
		issues := cfg.Validate()
		if p.Format() == output.FormatJSON {
			if err := p.PrintJSON(issues); err != nil {
				p.PrintError("%v", err)
				return 2
			}
			return 0
		}
		p.PrintInfo("\n=== XNLH 配置环境诊断 ===\n")
		hasCrit := false
		for _, it := range issues {
			tag := p.PrintStatusTag(output.Status(it.Level))
			p.PrintInfo("  %-16s %-18s %s: %s\n", tag, it.Key, it.Value, it.Message)
			if it.Level == "CRIT" {
				hasCrit = true
			}
		}
		p.PrintInfo("\n")
		if hasCrit {
			p.PrintError("诊断结论: 存在 CRIT 严重配置问题，请检查！")
			return 1
		}
		p.PrintInfo("诊断结论: %s 配置全部就绪\n\n", p.PrintStatusTag(output.StatusOK))
		return 0

	default:
		p.PrintError("未知 config 子命令: %s (可选: show, check)", action)
		return 2
	}
}

func runDoctorCmd(args []string, cfg *config.Config, p *output.Printer) int {
	fs := flag.NewFlagSet("doctor", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	snapshot := fs.String("snapshot", "", "本地副本输入（默认本地配置数据库）；远端部分不读生产库")
	if err := fs.Parse(args); err != nil {
		return 2
	}
	explicitSnapshot := false
	fs.Visit(func(f *flag.Flag) {
		if f.Name == "snapshot" {
			explicitSnapshot = true
		}
	})
	if explicitSnapshot && strings.TrimSpace(*snapshot) == "" {
		p.PrintError("--snapshot 需要非空的本地副本路径")
		return 2
	}
	if fs.NArg() != 0 {
		p.PrintError("不支持的位置参数: %v", fs.Args())
		return 2
	}

	if *snapshot != "" {
		copyConfig := *cfg
		copyConfig.TradingDBPath = *snapshot
		cfg = &copyConfig
	}
	ctx, cancel := context.WithTimeout(context.Background(), cfg.Timeout)
	defer cancel()

	if err := ops.RunDoctor(ctx, cfg, p); err != nil {
		p.PrintError("诊断异常: %v", err)
		return 2
	}
	return 0
}

var reconcileReader ops.AccountSummaryReader

func runReconcileCmd(args []string, cfg *config.Config, p *output.Printer) int {
	ctx, cancel := context.WithTimeout(context.Background(), cfg.Timeout)
	defer cancel()

	var report *ops.ReconcileReport
	var err error
	if reconcileReader != nil {
		report, err = ops.RunReconcileWithReader(ctx, cfg, p, reconcileReader)
	} else {
		report, err = ops.RunReconcile(ctx, cfg, p)
	}

	if err != nil {
		p.PrintError("对账异常: %v", err)
		return 2
	}
	if report != nil && report.HasMissingProtection() {
		return 1
	}
	return 0
}

func runDBCmd(args []string, cfg *config.Config, p *output.Printer) int {
	action := "freshness"
	var remainingArgs []string
	if len(args) > 0 && !strings.HasPrefix(args[0], "-") {
		action = strings.ToLower(args[0])
		remainingArgs = args[1:]
	} else {
		remainingArgs = args
	}

	fs := flag.NewFlagSet("db", flag.ContinueOnError)
	fs.SetOutput(p.Stderr())
	targetDB := fs.String("db", "trading", "指定目标库: trading, universe, alpha, hl")
	if err := fs.Parse(remainingArgs); err != nil {
		return 2
	}

	timeout := cfg.Timeout
	if timeout < 30*time.Second {
		timeout = 30 * time.Second
	}
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()

	opts := ops.DBDiagOptions{
		Action:   action,
		TargetDB: *targetDB,
	}

	if err := ops.RunDBDiag(ctx, cfg, p, opts); err != nil {
		p.PrintError("数据库诊断异常: %v", err)
		return 2
	}
	return 0
}
