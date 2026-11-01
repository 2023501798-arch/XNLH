package ops

import (
	"bytes"
	"context"
	_ "embed"
	"encoding/json"
	"fmt"
	"io"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"xnlh/ops/pkg/config"
)

//go:embed overview_probe.py
var overviewProbe string

const overviewStamp = "2006-01-02 15:04:05"
const overviewMaxBytes = 262144

type OverviewService struct {
	Load   string `json:"load"`
	Active string `json:"active"`
	Sub    string `json:"sub"`
	PID    int64  `json:"pid"`
}
type OverviewLog struct {
	Status string `json:"status"`
	MTime  int64  `json:"mtime"`
	Tail   string `json:"tail"`
}
type OverviewSample struct {
	Status string `json:"status"`
	MTime  int64  `json:"mtime"`
	Bytes  int64  `json:"bytes"`
	Files  int    `json:"files"`
}
type OverviewJobs struct {
	Status   string              `json:"status"`
	Timezone string              `json:"timezone"`
	Entries  map[string][]string `json:"entries"`
}
type OverviewSnapshot struct {
	SchemaVersion int                        `json:"schema_version"`
	ObservedAtUTC string                     `json:"observed_at_utc"`
	DataRoot      string                     `json:"data_root"`
	Services      map[string]OverviewService `json:"services"`
	Logs          map[string]OverviewLog     `json:"logs"`
	Samples       map[string]OverviewSample  `json:"samples"`
	Jobs          OverviewJobs               `json:"jobs"`
}
type OverviewCheck struct {
	ID     string `json:"id"`
	Name   string `json:"name"`
	Level  string `json:"level"`
	Detail string `json:"detail"`
	Source string `json:"source"`
	AtUTC  string `json:"at_utc,omitempty"`
}
type OverviewReport struct {
	Origin           string          `json:"origin"`
	Scope            string          `json:"scope"`
	ObservedAtUTC    string          `json:"observed_at_utc"`
	EvaluatedAtUTC   string          `json:"evaluated_at_utc"`
	DataRoot         string          `json:"data_root"`
	Overall          string          `json:"overall"`
	FinancialChecked bool            `json:"financial_checked"`
	Checks           []OverviewCheck `json:"checks"`
}

// DecodeOverview rejects ambiguous JSON rather than accepting duplicate keys or a truncated/new schema.
func DecodeOverview(raw []byte) (OverviewSnapshot, error) {
	var snapshot OverviewSnapshot
	if len(raw) > overviewMaxBytes {
		return snapshot, fmt.Errorf("总览输入超过256KiB")
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.UseNumber()
	if err := overviewUniqueValue(decoder, 0); err != nil {
		return snapshot, fmt.Errorf("总览JSON无效：%w", err)
	}
	if _, err := decoder.Token(); err != io.EOF {
		return snapshot, fmt.Errorf("总览包含额外内容")
	}
	if err := json.Unmarshal(raw, &snapshot); err != nil {
		return snapshot, fmt.Errorf("总览字段类型无效")
	}
	if snapshot.SchemaVersion != 1 || !filepath.IsAbs(snapshot.DataRoot) {
		return snapshot, fmt.Errorf("总览版本或数据根目录无效")
	}
	return snapshot, nil
}
func overviewUniqueValue(dec *json.Decoder, depth int) error {
	if depth > 12 {
		return fmt.Errorf("嵌套超过上限")
	}
	tok, err := dec.Token()
	if err != nil {
		return err
	}
	delimiter, ok := tok.(json.Delim)
	if !ok {
		return nil
	}
	if delimiter != '{' && delimiter != '[' {
		return fmt.Errorf("结构无效")
	}
	keys := map[string]bool{}
	for dec.More() {
		if delimiter == '{' {
			k, err := dec.Token()
			if err != nil {
				return err
			}
			key, ok := k.(string)
			if !ok || keys[key] {
				return fmt.Errorf("字段重复或无效")
			}
			keys[key] = true
		}
		if err := overviewUniqueValue(dec, depth+1); err != nil {
			return err
		}
	}
	_, err = dec.Token()
	return err
}

func EvaluateOverview(snapshot OverviewSnapshot, now time.Time) (OverviewReport, error) {
	now = now.UTC()
	at, err := time.Parse(overviewStamp, snapshot.ObservedAtUTC)
	if err != nil || at.Format(overviewStamp) != snapshot.ObservedAtUTC || snapshot.SchemaVersion != 1 || !filepath.IsAbs(snapshot.DataRoot) || at.After(now) {
		return OverviewReport{}, fmt.Errorf("采集时间、版本或来源无效/来自未来")
	}
	report := OverviewReport{Scope: "services_logs_file_metadata", ObservedAtUTC: snapshot.ObservedAtUTC, EvaluatedAtUTC: now.Format(overviewStamp), DataRoot: snapshot.DataRoot, Overall: "OK", Checks: []OverviewCheck{}}
	add := func(c OverviewCheck) {
		report.Checks = append(report.Checks, c)
		if c.Level == "CRIT" {
			report.Overall = "CRITICAL"
		} else if (c.Level == "WARN" || c.Level == "UNKNOWN") && report.Overall != "CRITICAL" {
			report.Overall = "ATTENTION"
		}
	}
	if now.Sub(at) > 15*time.Minute {
		add(OverviewCheck{ID: "capture", Name: "采集时点", Level: "WARN", Detail: "采集记录已超过15分钟，请重新获取", Source: "observed_at_utc", AtUTC: snapshot.ObservedAtUTC})
	}
	for _, name := range []string{"xnlh-real", "xnlh-dashboard", "xnlh-market-collector"} {
		state, exists := snapshot.Services[name]
		c := OverviewCheck{ID: "service." + name, Name: name, Level: "UNKNOWN", Detail: "未取得完整服务状态", Source: "systemctl show"}
		if exists && state.Load != "" && state.Active != "" && state.Sub != "" {
			c.Level = "CRIT"
			c.Detail = "服务未处于 active/running，或没有有效主进程"
			if state.Load == "loaded" && state.Active == "active" && state.Sub == "running" && state.PID > 0 {
				c.Level = "OK"
				c.Detail = fmt.Sprintf("active/running · PID %d", state.PID)
			}
		}
		add(c)
	}
	heartbeat := snapshot.Logs["heartbeat"]
	hc := OverviewCheck{ID: "heartbeat", Name: "定时巡检", Source: "logs/heartbeat.log", Level: "UNKNOWN", Detail: "巡检日志不可用"}
	if heartbeat.Status == "ok" && heartbeat.MTime > 0 && len(heartbeat.Tail) <= 65536 {
		item := EvaluateHeartbeatStatus(HeartbeatEvaluationInput{FileExists: true, MTime: heartbeat.MTime, LogTail: heartbeat.Tail, Now: now})
		hc.Level = item.Level
		hc.Detail = "最近一轮巡检已完成"
		if hc.Level == "WARN" {
			hc.Detail = "巡检记录过期或新一轮尚未完成"
		}
		if hc.Level == "CRIT" {
			hc.Detail = overviewHeartbeatReason(item, heartbeat.Tail)
		}
		if time.Unix(heartbeat.MTime, 0).After(at) {
			hc.Level = "CRIT"
			hc.Detail = "日志修改时间来自未来"
		}
		if stamp, ok := overviewLastOK(heartbeat.Tail); ok {
			hc.AtUTC = stamp.Format(overviewStamp)
		}
	} else if heartbeat.Status == "empty" || heartbeat.Status == "missing" {
		hc.Level = "CRIT"
		hc.Detail = "巡检日志缺失或为空"
	}
	add(hc)
	candles := OverviewCheck{ID: "candles", Name: "引擎行情（巡检记录）", Level: "UNKNOWN", Detail: "缺少本轮监控池与通过记录", Source: "logs/heartbeat.log / 监控池 + 完成终态", AtUTC: hc.AtUTC}
	if hc.Level == "OK" {
		if count := overviewPoolCount(heartbeat.Tail); count > 0 {
			candles.Level = "OK"
			candles.Detail = fmt.Sprintf("最近巡检通过 · %d个监控标的", count)
		}
	} else if hc.Level == "WARN" {
		candles.Level = "WARN"
		candles.Detail = "行情检查引用的巡检记录已过期或未完成"
	} else if hc.Level == "CRIT" {
		candles.Level = "WARN"
		candles.Detail = "最新巡检未通过，行情待核查"
		if strings.Contains(hc.Detail, "行情K线") {
			candles.Level = "CRIT"
			candles.Detail = hc.Detail
		}
	}
	add(candles)
	for _, def := range []struct{ id, name string }{{"l2", "盘口样本文件"}, {"trades", "逐笔样本文件"}} {
		sample := snapshot.Samples[def.id]
		c := OverviewCheck{ID: "samples." + def.id, Name: def.name, Level: "UNKNOWN", Detail: "采样文件缺失或无法完成有界扫描", Source: "采样目录 / *.jsonl.gz 元数据"}
		if sample.Status == "ok" && sample.Files > 0 && sample.Files <= 20000 && sample.MTime > 0 && sample.Bytes >= 0 {
			written := time.Unix(sample.MTime, 0).UTC()
			c.AtUTC = written.Format(overviewStamp)
			age := now.Sub(written)
			switch {
			case age < 0 || written.After(at):
				c.Level = "CRIT"
				c.Detail = "最新分片时间来自未来"
			case sample.Bytes == 0:
				c.Level = "WARN"
				c.Detail = "最新分片为0字节"
			case age <= 3*time.Minute:
				c.Level = "OK"
				c.Detail = "最近3分钟有非空分片更新"
			case def.id == "trades":
				c.Level = "IDLE"
				c.Detail = "暂无近期逐笔样本，不代表采集器已停止"
			default:
				c.Level = "WARN"
				c.Detail = "盘口样本超过3分钟未更新"
			}
		}
		add(c)
	}
	selection := overviewSelection(snapshot.Logs["selection"], now)
	if time.Unix(snapshot.Logs["selection"].MTime, 0).After(at) {
		selection.Level = "CRIT"
		selection.Detail = "选股日志修改时间晚于采集时点"
	}
	add(selection)
	for _, def := range []struct{ id, name string }{{"heartbeat", "巡检任务登记"}, {"selection", "选股任务登记"}} {
		c := OverviewCheck{ID: "job." + def.id, Name: def.name, Level: "UNKNOWN", Detail: "未取得对应任务登记", Source: "服务用户 crontab"}
		schedules := snapshot.Jobs.Entries[def.id]
		if snapshot.Jobs.Status == "ok" && len(schedules) > 0 {
			valid := len(schedules) <= 8
			for _, v := range schedules {
				if len(strings.Fields(v)) != 5 || len(v) > 128 || !regexp.MustCompile(`^[0-9*/,\ -]+$`).MatchString(v) {
					valid = false
				}
			}
			if valid {
				c.Level = "RECORDED"
				c.Detail = "UTC " + strings.Join(schedules, " / ")
				if snapshot.Jobs.Timezone != "UTC" {
					c.Level = "WARN"
					c.Detail = "已发现任务登记，但调度时区未核为UTC"
				}
			}
		}
		add(c)
	}
	return report, nil
}

// Return a specific, bounded reason without copying raw logs or credential-bearing URLs.
func overviewHeartbeatReason(item CheckItem, tail string) string {
	detail := item.Detail
	if strings.HasPrefix(detail, "巡检失败") {
		lines := strings.Split(tail, "\n")
		for i := len(lines) - 1; i >= 0; i-- {
			line := strings.TrimSpace(lines[i])
			if !isFailureLine(line) {
				continue
			}
			switch {
			case strings.Contains(line, "bar stale"):
				return "巡检失败：行情K线陈旧"
			case strings.Contains(line, "no bars") || strings.Contains(line, "alpha_os.db"):
				return "巡检失败：行情K线缺失或不可读取"
			case strings.Contains(line, "equity stale"):
				return "巡检失败：权益落盘记录停更"
			case strings.Contains(line, "breadth"):
				return "巡检失败：广度门禁检查未通过"
			case strings.Contains(line, "状态文件"):
				return "巡检失败：状态文件损坏或不可读"
			}
			break
		}
		return "最新一轮巡检报告失败"
	}
	if strings.Contains(detail, "未来") {
		return "巡检时间来自未来"
	}
	if strings.Contains(detail, "60") {
		return "巡检成功记录超过60分钟"
	}
	if strings.Contains(detail, "格式") || strings.Contains(detail, "损坏") {
		return "巡检成功记录格式无效"
	}
	return "巡检记录无效，请检查心跳日志"
}

func overviewLastOK(tail string) (time.Time, bool) {
	lines := strings.Split(tail, "\n")
	for i := len(lines) - 1; i >= 0; i-- {
		if t, ok := parseOkLine(strings.TrimSpace(lines[i])); ok {
			return t, true
		}
	}
	return time.Time{}, false
}
func overviewPoolCount(tail string) int {
	lines := strings.Split(tail, "\n")
	header := ""
	lastOK := -1
	for i, line := range lines {
		if _, ok := parseOkLine(strings.TrimSpace(line)); ok {
			lastOK = i
		}
	}
	if lastOK < 0 {
		return 0
	}
	for _, line := range lines[:lastOK] {
		if strings.HasPrefix(strings.TrimSpace(line), "[heartbeat]") {
			header = strings.TrimSpace(line)
		}
	}
	match := regexp.MustCompile(`^\[heartbeat\] 监控池 \([^)]*\): (\[.*\])$`).FindStringSubmatch(header)
	if match == nil {
		return 0
	}
	var symbols []string
	if json.Unmarshal([]byte(match[1]), &symbols) != nil || len(symbols) == 0 || len(symbols) > 64 {
		return 0
	}
	seen := map[string]bool{}
	for _, symbol := range symbols {
		if symbol == "" || symbol != strings.TrimSpace(symbol) || seen[symbol] {
			return 0
		}
		seen[symbol] = true
	}
	return len(symbols)
}

func overviewSelection(log OverviewLog, now time.Time) OverviewCheck {
	c := OverviewCheck{ID: "selection", Name: "选股最近运行", Level: "UNKNOWN", Detail: "缺少完整的选股运行记录", Source: "logs/universe.log / 最新运行块"}
	if log.Status != "ok" || log.MTime <= 0 || len(log.Tail) > 65536 {
		return c
	}
	if time.Unix(log.MTime, 0).After(now) {
		c.Level = "CRIT"
		c.Detail = "选股日志修改时间来自未来"
		return c
	}
	lines := strings.Split(log.Tail, "\n")
	start := -1
	for i, l := range lines {
		if strings.Contains(l, "Universe Engine — ") {
			start = i
		}
	}
	if start < 0 {
		return c
	}
	header := strings.TrimSpace(lines[start])
	header = strings.TrimPrefix(header, "Universe Engine — ")
	t, err := time.Parse("2006-01-02 15:04 UTC", header)
	if err != nil || t.After(now) || t.After(time.Unix(log.MTime, 0)) {
		c.Level = "CRIT"
		c.Detail = "选股运行时间无效或来自未来"
		return c
	}
	c.AtUTC = t.Format(overviewStamp)
	last := ""
	warn := false
	for _, l := range lines[start+1:] {
		l = strings.TrimSpace(l)
		if l == "" || strings.Trim(l, "=") == "" {
			continue
		}
		last = l
		if isFailureLine(l) || strings.HasPrefix(l, "Traceback") || strings.Contains(l, "[FATAL]") || strings.Contains(l, "[PoolBridge] FAILED") || strings.HasPrefix(l, "CRITICAL:") {
			c.Level = "CRIT"
			c.Detail = "本轮选股记录包含失败；请查选股日志"
			return c
		}
		if strings.Contains(l, "WARNING:") {
			warn = true
		}
	}
	if last == "Done!" {
		c.Level = "RECORDED"
		c.Detail = "最近一轮运行已结束"
		if warn {
			c.Level = "WARN"
			c.Detail = "最近一轮已结束，但包含警告"
		}
	} else {
		c.Level = "WARN"
		c.Detail = "最新运行尚未见完成终态"
	}
	return c
}

type overviewSSH interface {
	RunSSHContext(context.Context, string) (string, error)
}

func CollectRemoteOverview(ctx context.Context, cfg *config.Config) (OverviewReport, error) {
	root := "/opt/xnlh"
	if cfg != nil && cfg.RemoteRoot != "" {
		root = cfg.RemoteRoot
	}
	if !filepath.IsAbs(root) {
		return OverviewReport{}, fmt.Errorf("总览远端根目录必须是绝对路径")
	}
	runner := NewSSHRunnerWithConfig(cfg)
	if !runner.PickProxyContext(ctx) {
		return OverviewReport{}, fmt.Errorf("总览SSH连接未建立或超时")
	}
	return collectOverviewWithRunner(ctx, filepath.Join(root, "data"), runner, time.Time{})
}

func collectOverviewWithRunner(ctx context.Context, root string, runner overviewSSH, now time.Time) (OverviewReport, error) {
	quoted := func(s string) string { return "'" + strings.ReplaceAll(s, "'", "'\"'\"'") + "'" }
	raw, err := runner.RunSSHContext(ctx, "python3 -I -B -S -c "+quoted(overviewProbe)+" "+quoted(root))
	if err != nil {
		return OverviewReport{}, fmt.Errorf("总览采集失败；请核对SSH连通性和超时")
	}
	snapshot, err := DecodeOverview([]byte(raw))
	if err != nil {
		return OverviewReport{}, err
	}
	if now.IsZero() {
		now = time.Now().UTC()
	}
	report, err := EvaluateOverview(snapshot, now)
	report.Origin = "remote_probe"
	return report, err
}
