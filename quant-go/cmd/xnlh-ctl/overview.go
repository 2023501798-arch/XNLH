package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"os"
	"time"
	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/ops"
	"xnlh/ops/pkg/output"
)

func runOverviewCmd(args []string, g GlobalFlags, stdout, stderr io.Writer) int {
	f := flag.NewFlagSet("overview", flag.ContinueOnError)
	f.SetOutput(stderr)
	remote := f.Bool("remote", false, "只读采集云端服务、日志和采样文件元数据（不读库）")
	input := f.String("input", "", "离线采集JSON路径；不加载账户配置、不连接服务器")
	at := f.String("at", "", "仅离线使用的评估UTC时间 YYYY-MM-DD HH:MM:SS")
	if err := f.Parse(args); err != nil {
		if err == flag.ErrHelp {
			return 0
		}
		return 2
	}
	if f.NArg() != 0 || (*remote == (*input != "")) || (*remote && *at != "") {
		fmt.Fprintln(stderr, "指定 --remote 或非空 --input，二者互斥；--at 只用于离线输入")
		return 2
	}
	empty := false
	f.Visit(func(v *flag.Flag) {
		if v.Name != "remote" && v.Value.String() == "" {
			empty = true
		}
	})
	if empty {
		fmt.Fprintln(stderr, "显式参数不能为空")
		return 2
	}
	var report ops.OverviewReport
	var err error
	if *remote {
		timeout := g.Timeout
		if timeout <= 0 {
			timeout = 15 * time.Second
		}
		ctx, cancel := context.WithTimeout(context.Background(), timeout)
		defer cancel()
		cfg, e := config.LoadConfigWithOptions(config.LoadOptions{ConfigFile: g.ConfigFile, Timeout: timeout, OutputFormat: g.OutputFormat})
		if e != nil {
			fmt.Fprintln(stderr, "总览配置加载失败")
			return 2
		}
		report, err = ops.CollectRemoteOverview(ctx, cfg)
	} else {
		now := time.Now().UTC()
		if *at != "" {
			now, err = time.Parse("2006-01-02 15:04:05", *at)
			if err != nil || now.Format("2006-01-02 15:04:05") != *at {
				fmt.Fprintln(stderr, "--at 需要UTC格式 YYYY-MM-DD HH:MM:SS")
				return 2
			}
		}
		meta, e := os.Lstat(*input)
		if e != nil || !meta.Mode().IsRegular() || meta.Size() == 0 || meta.Size() > 262144 {
			fmt.Fprintln(stderr, "总览输入须为非空普通JSON文件，且不超过256KiB")
			return 1
		}
		file, e := os.Open(*input)
		if e != nil {
			fmt.Fprintln(stderr, "无法读取总览输入")
			return 1
		}
		defer file.Close()
		data, e := io.ReadAll(io.LimitReader(file, 262145))
		if e != nil {
			fmt.Fprintln(stderr, "无法读取总览输入")
			return 1
		}
		snapshot, e := ops.DecodeOverview(data)
		if e != nil {
			fmt.Fprintln(stderr, e)
			return 1
		}
		report, err = ops.EvaluateOverview(snapshot, now)
		report.Origin = "offline_input"
	}
	if err != nil {
		fmt.Fprintln(stderr, err)
		return 1
	}
	if output.ParseFormat(g.OutputFormat) == output.FormatJSON {
		if err = json.NewEncoder(stdout).Encode(report); err != nil {
			fmt.Fprintln(stderr, "总览输出失败")
			return 1
		}
	} else {
		origin := "云端只读采集"
		if report.Origin == "offline_input" {
			origin = "离线输入"
		}
		fmt.Fprintf(stdout, "XNLH 运行总览（%s） · %s UTC · %s\n", origin, report.ObservedAtUTC, report.Overall)
		for _, c := range report.Checks {
			if g.Quiet && (c.Level == "OK" || c.Level == "RECORDED" || c.Level == "IDLE") {
				continue
			}
			fmt.Fprintf(stdout, "[%s] %s：%s\n", c.Level, c.Name, c.Detail)
			if g.Verbose {
				fmt.Fprintf(stdout, "     来源：%s · %s\n", c.Source, c.AtUTC)
			}
		}
		fmt.Fprintln(stdout, "范围：服务、已有日志与文件元数据；账户财务未核查。")
	}
	if report.Overall != "OK" {
		return 1
	}
	return 0
}
