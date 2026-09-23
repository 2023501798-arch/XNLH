package ops

import (
	"bufio"
	"fmt"
	"io"
	"os"
	"os/exec"
	"os/signal"
	"strings"
	"syscall"

	"xnlh/ops/pkg/config"
)

// LogsOptions 日志查询选项
type LogsOptions struct {
	Service string // "real", "breadth", "heartbeat", "doctor", "signals", "preflight", "universe", "dash"
	Lines   int    // 尾部行数 (默认 50)
	Follow  bool   // 是否持续流式跟踪 (-f)
	Grep    string // 关键字过滤
}

var logTargetMap = map[string]string{
	"real":      "/opt/xnlh/data/logs/trading.log",
	"trading":   "/opt/xnlh/data/logs/trading.log",
	"breadth":   "/opt/xnlh/data/logs/breadth_gate.log",
	"heartbeat": "/opt/xnlh/data/logs/heartbeat.log",
	"doctor":    "/opt/xnlh/data/logs/doctor.log",
	"signals":   "/opt/xnlh/data/logs/signals.log",
	"preflight": "/opt/xnlh/data/logs/preflight.log",
	"universe":  "/opt/xnlh/data/logs/universe.log",
	"fills":     "/opt/xnlh/data/logs/fills.log",
	"report":    "/opt/xnlh/data/logs/report.log",
}

// RunLogs 穿透代理执行远端日志查询与流式输出
func RunLogs(cfg *config.Config, opts LogsOptions) (int, error) {
	service := strings.ToLower(strings.TrimSpace(opts.Service))
	if service == "" {
		service = "real"
	}

	lines := opts.Lines
	if lines <= 0 {
		lines = 50
	}

	var remoteCmd string
	if service == "dash" || service == "dashboard" {
		followFlag := ""
		if opts.Follow {
			followFlag = "-f "
		}
		grepFilter := ""
		if opts.Grep != "" {
			grepFilter = fmt.Sprintf(" | grep --line-buffered -E '%s'", escapeShellArg(opts.Grep))
		}
		remoteCmd = fmt.Sprintf("journalctl -u xnlh-dashboard -n %d %s--no-pager%s", lines, followFlag, grepFilter)
	} else {
		filePath, ok := logTargetMap[service]
		if !ok {
			return 1, fmt.Errorf("未知日志服务: %s (可选: real, breadth, heartbeat, doctor, signals, preflight, universe, dash)", service)
		}
		followFlag := ""
		if opts.Follow {
			followFlag = "-f "
		}
		grepFilter := ""
		if opts.Grep != "" {
			grepFilter = fmt.Sprintf(" | grep --line-buffered -E '%s'", escapeShellArg(opts.Grep))
		}
		remoteCmd = fmt.Sprintf("tail -n %d %s%s%s", lines, followFlag, filePath, grepFilter)
	}

	// 1. 探测代理
	runner := NewSSHRunner()
	if !runner.PickProxy() {
		return 2, fmt.Errorf("代理探测失败")
	}

	fmt.Printf("=== XNLH 云端日志流 [%s] (展示末尾 %d 行%s) ===\n\n", service, lines, followDesc(opts.Follow))

	// 2. 组装 SSH 命令
	args := []string{
		"-i", runner.KeyPath,
		"-p", runner.Port,
		"-o", "BatchMode=yes",
		"-o", "ServerAliveInterval=15",
		"-o", "ServerAliveCountMax=6",
	}
	if runner.ProxyCmd != "" {
		args = append(args, "-o", fmt.Sprintf("ProxyCommand=%s", runner.ProxyCmd))
	}
	args = append(args, runner.Host, remoteCmd)

	cmd := exec.Command("ssh", args...)

	if !opts.Follow {
		// 非流式直接抓取并彩色输出
		out, err := cmd.CombinedOutput()
		if err != nil {
			return 1, fmt.Errorf("获取日志失败: %w (%s)", err, strings.TrimSpace(string(out)))
		}
		formatAndPrintLogs(string(out))
		return 0, nil
	}

	// 3. 流式处理 (Follow)
	stdoutPipe, err := cmd.StdoutPipe()
	if err != nil {
		return 1, fmt.Errorf("创建 stdout pipe 失败: %w", err)
	}
	cmd.Stderr = os.Stderr

	// 拦截 Ctrl+C
	sigChan := make(chan os.Signal, 1)
	signal.Notify(sigChan, os.Interrupt, syscall.SIGTERM)
	go func() {
		<-sigChan
		if cmd.Process != nil {
			_ = cmd.Process.Kill()
		}
		fmt.Println("\n[已中断日志流]")
		os.Exit(0)
	}()

	if err := cmd.Start(); err != nil {
		return 1, fmt.Errorf("启动 SSH 流失败: %w", err)
	}

	reader := bufio.NewReader(stdoutPipe)
	for {
		line, err := reader.ReadString('\n')
		if len(line) > 0 {
			printColorLine(line)
		}
		if err != nil {
			if err != io.EOF {
				fmt.Fprintf(os.Stderr, "读取流异常: %v\n", err)
			}
			break
		}
	}

	_ = cmd.Wait()
	return 0, nil
}

func followDesc(follow bool) string {
	if follow {
		return "，按 Ctrl+C 退出持续跟踪"
	}
	return ""
}

func escapeShellArg(s string) string {
	return strings.ReplaceAll(s, "'", "'\"'\"'")
}

func formatAndPrintLogs(output string) {
	lines := strings.Split(output, "\n")
	for _, l := range lines {
		if l != "" {
			printColorLine(l + "\n")
		}
	}
}

// 终端颜色常量
const (
	colorReset  = "\033[0m"
	colorRed    = "\033[31m"
	colorGreen  = "\033[32m"
	colorYellow = "\033[33m"
	colorCyan   = "\033[36m"
)

func printColorLine(line string) {
	upper := strings.ToUpper(line)
	if strings.Contains(upper, "ERROR") || strings.Contains(upper, "FAIL") || strings.Contains(upper, "CRIT") || strings.Contains(upper, "PANIC") {
		fmt.Print(colorRed + line + colorReset)
	} else if strings.Contains(upper, "WARN") {
		fmt.Print(colorYellow + line + colorReset)
	} else if strings.Contains(upper, "SUCCESS") || strings.Contains(upper, "[OK]") || strings.Contains(upper, "EXECUTED") {
		fmt.Print(colorGreen + line + colorReset)
	} else if strings.Contains(upper, "INFO") {
		fmt.Print(colorCyan + line + colorReset)
	} else {
		fmt.Print(line)
	}
}
