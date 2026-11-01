package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"time"

	"xnlh/ops/pkg/ops"
	"xnlh/ops/pkg/output"
)

func runWorkspaceCmd(args []string, g GlobalFlags, stdout, stderr io.Writer) int {
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") {
		fmt.Fprintln(stdout, "workspace check [--root PATH] [--python PATH] [--data-dir PATH] [--target-dir PATH] [--json]\n只检查本地准备项；不读取 .env/数据库内容，不联网，不安装或修改工作区。")
		return 0
	}
	if len(args) == 0 || args[0] != "check" {
		fmt.Fprintln(stderr, "用法：workspace check [--root PATH] [--python PATH] [--data-dir PATH] [--target-dir PATH]")
		return 2
	}
	fs := flag.NewFlagSet("workspace check", flag.ContinueOnError)
	fs.SetOutput(stderr)
	root := fs.String("root", "", "项目根目录；默认仅从当前目录向上查找")
	python := fs.String("python", "", "解释器；默认 VIRTUAL_ENV 或 PATH")
	data := fs.String("data-dir", "", "离线数据目录；相对路径以 root 为基准；默认 XNLH_DATA_DIR 或 root/data")
	target := fs.String("target-dir", "", "Rust target 目录；相对路径以 root 为基准；默认 CARGO_TARGET_DIR 或 quant-rs/target")
	if err := fs.Parse(args[1:]); err != nil {
		if err == flag.ErrHelp {
			return 0
		}
		return 2
	}
	if fs.NArg() != 0 {
		fmt.Fprintln(stderr, "workspace check 不接受额外位置参数")
		return 2
	}
	empty := false
	fs.Visit(func(f *flag.Flag) {
		if f.Value.String() == "" {
			empty = true
		}
	})
	if empty {
		fmt.Fprintln(stderr, "显式路径参数不能为空")
		return 2
	}
	timeout := g.Timeout
	if timeout <= 0 {
		timeout = 10 * time.Second
	}
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	report, err := ops.InspectWorkspace(ctx, ops.WorkspaceOptions{Root: *root, Python: *python, DataDir: *data, TargetDir: *target})
	if err != nil {
		fmt.Fprintln(stderr, err)
		return 2
	}
	if output.ParseFormat(g.OutputFormat) == output.FormatJSON {
		if err = json.NewEncoder(stdout).Encode(report); err != nil {
			fmt.Fprintln(stderr, err)
			return 1
		}
	} else {
		fmt.Fprintf(stdout, "本地开发准备检查 · %s\n", report.Root)
		for _, item := range report.Items {
			if g.Quiet && item.Status == "OK" {
				continue
			}
			fmt.Fprintf(stdout, "[%s] %s：%s\n", item.Status, item.Name, item.Detail)
			if item.Path != "" {
				fmt.Fprintf(stdout, "     路径：%s\n", item.Path)
			}
			if item.Action != "" {
				fmt.Fprintf(stdout, "     处理：%s\n", item.Action)
			}
		}
		conclusion := "准备项齐备"
		if !report.Ready {
			conclusion = "需要处理上面的缺项"
		}
		fmt.Fprintln(stdout, conclusion+"；此命令不代替测试、构建同源或生产验收。")
	}
	if !report.Ready {
		return 1
	}
	return 0
}
