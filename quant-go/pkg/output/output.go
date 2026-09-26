package output

import (
	"encoding/json"
	"fmt"
	"io"
	"os"
	"strings"
	"time"
)

// Format 表示输出格式
type Format string

const (
	FormatTable   Format = "table"
	FormatJSON    Format = "json"
	FormatCompact Format = "compact"
	FormatRaw     Format = "raw"
)

// ParseFormat 将字符串解析为 Format，默认返回 FormatTable
func ParseFormat(s string) Format {
	switch strings.ToLower(strings.TrimSpace(s)) {
	case "json":
		return FormatJSON
	case "compact":
		return FormatCompact
	case "raw":
		return FormatRaw
	default:
		return FormatTable
	}
}

// Status 表示统一的状态类型
type Status string

const (
	StatusOK       Status = "OK"
	StatusWarn     Status = "WARN"
	StatusCrit     Status = "CRIT"
	StatusDegraded Status = "DEGRADED"
	StatusTimeout  Status = "TIMEOUT"
	StatusLocked   Status = "LOCKED"
	StatusHealthy  Status = "HEALTHY"
	StatusInfo     Status = "INFO"
)

// ANSI 颜色转义码
const (
	ColorReset  = "\033[0m"
	ColorRed    = "\033[31m"
	ColorGreen  = "\033[32m"
	ColorYellow = "\033[33m"
	ColorBlue   = "\033[34m"
	ColorCyan   = "\033[36m"
	ColorBold   = "\033[1m"

	colorReset  = ColorReset
	colorRed    = ColorRed
	colorGreen  = ColorGreen
	colorYellow = ColorYellow
	colorBlue   = ColorBlue
	colorCyan   = ColorCyan
	colorBold   = ColorBold
)

// Printer 封装统一格式化输出器
type Printer struct {
	stdout  io.Writer
	stderr  io.Writer
	format  Format
	noColor bool
	quiet   bool
	verbose bool
}

// NewPrinter 创建输出器
func NewPrinter(stdout, stderr io.Writer, fmt Format, noColor, quiet, verbose bool) *Printer {
	if stdout == nil {
		stdout = os.Stdout
	}
	if stderr == nil {
		stderr = os.Stderr
	}
	return &Printer{
		stdout:  stdout,
		stderr:  stderr,
		format:  fmt,
		noColor: noColor,
		quiet:   quiet,
		verbose: verbose,
	}
}

// Format 返回当前配置的格式
func (p *Printer) Format() Format {
	return p.format
}

// Stdout 返回标准输出流
func (p *Printer) Stdout() io.Writer {
	return p.stdout
}

// Stderr 返回标准错误/诊断输出流
func (p *Printer) Stderr() io.Writer {
	return p.stderr
}

// IsQuiet 是否处于静默模式
func (p *Printer) IsQuiet() bool {
	return p.quiet
}

// IsVerbose 是否处于详细模式
func (p *Printer) IsVerbose() bool {
	return p.verbose
}

// PrintStatusTag 返回带 ANSI 颜色的状态标签
func (p *Printer) PrintStatusTag(s Status) string {
	raw := fmt.Sprintf("[%s]", s)
	if p.noColor {
		return raw
	}
	switch s {
	case StatusOK, StatusHealthy:
		return colorGreen + raw + colorReset
	case StatusWarn, StatusDegraded:
		return colorYellow + raw + colorReset
	case StatusCrit, StatusTimeout, StatusLocked:
		return colorRed + raw + colorReset
	case StatusInfo:
		return colorCyan + raw + colorReset
	default:
		return raw
	}
}

// PrintJSON 将任意数据结构转为缩进 JSON 输出至 stdout
func (p *Printer) PrintJSON(v interface{}) error {
	b, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return fmt.Errorf("JSON 序列化失败: %w", err)
	}
	_, err = fmt.Fprintln(p.stdout, string(b))
	return err
}

// PrintRaw 直接输出原始数据至 stdout
func (p *Printer) PrintRaw(s string) {
	fmt.Fprint(p.stdout, s)
	if !strings.HasSuffix(s, "\n") {
		fmt.Fprintln(p.stdout)
	}
}

// PrintInfo 打印常规信息 (quiet 时跳过)
func (p *Printer) PrintInfo(format string, a ...interface{}) {
	if p.quiet {
		return
	}
	fmt.Fprintf(p.stdout, format, a...)
}

// PrintDiag 打印诊断信息至 stderr (不污染 stdout 机器可读数据)
func (p *Printer) PrintDiag(format string, a ...interface{}) {
	if p.quiet {
		return
	}
	fmt.Fprintf(p.stderr, format, a...)
}

// PrintVerbose 仅在 verbose 模式下输出至 stderr
func (p *Printer) PrintVerbose(format string, a ...interface{}) {
	if !p.verbose || p.quiet {
		return
	}
	fmt.Fprintf(p.stderr, "[verbose] "+format, a...)
}

// PrintWarning 统一向 stderr 输出警告
func (p *Printer) PrintWarning(format string, a ...interface{}) {
	msg := fmt.Sprintf(format, a...)
	if p.noColor {
		fmt.Fprintf(p.stderr, "警告: %s\n", msg)
		return
	}
	fmt.Fprintf(p.stderr, "%s警告: %s%s\n", ColorYellow, msg, ColorReset)
}

// Colorize 为文本包裹指定 ANSI 颜色代码 (若 noColor 则原样返回)
func (p *Printer) Colorize(s string, color string) string {
	if p.noColor {
		return s
	}
	return color + s + ColorReset
}

// PrintError 统一向 stderr 输出错误
func (p *Printer) PrintError(format string, a ...interface{}) {
	msg := fmt.Sprintf(format, a...)
	if p.noColor {
		fmt.Fprintf(p.stderr, "错误: %s\n", msg)
		return
	}
	fmt.Fprintf(p.stderr, "%s错误: %s%s\n", colorRed, msg, colorReset)
}

// FormatDuration 统一友好的耗时/时效展示
func FormatDuration(d time.Duration) string {
	if d < time.Millisecond {
		return fmt.Sprintf("%dµs", d.Microseconds())
	}
	if d < time.Second {
		return fmt.Sprintf("%dms", d.Milliseconds())
	}
	if d < time.Minute {
		return fmt.Sprintf("%.1fs", d.Seconds())
	}
	if d < time.Hour {
		return fmt.Sprintf("%.1fm", d.Minutes())
	}
	return fmt.Sprintf("%.1fh", d.Hours())
}

// FormatAge 统一数据新鲜度展示 (如 "2.1m 前", "12s 前")
func FormatAge(t time.Time) string {
	if t.IsZero() {
		return "未知"
	}
	diff := time.Since(t)
	if diff < 0 {
		return "刚刚"
	}
	return FormatDuration(diff) + " 前"
}
