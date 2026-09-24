package main

import (
	"bytes"
	"strings"
	"testing"
)

func TestRunApp_NoArgs(t *testing.T) {
	var stdout, stderr bytes.Buffer
	code := runApp([]string{}, &stdout, &stderr)
	if code != 1 {
		t.Errorf("runApp 无参数期望返回 1, 得到 %d", code)
	}
	if !strings.Contains(stdout.String(), "XNLH 统一外测与极速交互运维工具") {
		t.Errorf("stdout 未输出帮助信息: %s", stdout.String())
	}
}

func TestRunApp_Help(t *testing.T) {
	subcmds := []string{"help", "-h", "--help"}
	for _, cmd := range subcmds {
		var stdout, stderr bytes.Buffer
		code := runApp([]string{cmd}, &stdout, &stderr)
		if code != 0 {
			t.Errorf("runApp %s 期望返回 0, 得到 %d", cmd, code)
		}
		if !strings.Contains(stdout.String(), "使用方式:") {
			t.Errorf("runApp %s 未输出帮助用法", cmd)
		}
		if !strings.Contains(stdout.String(), "diff") {
			t.Errorf("runApp %s 帮助信息中未包含 diff 子命令", cmd)
		}
		if !strings.Contains(stdout.String(), "breadth") {
			t.Errorf("runApp %s 帮助信息中未包含 breadth 子命令", cmd)
		}
		if !strings.Contains(stdout.String(), "serve") {
			t.Errorf("runApp %s 帮助信息中未包含 serve 子命令", cmd)
		}
	}
}

func TestRunApp_Version(t *testing.T) {
	subcmds := []string{"version", "-v", "--version"}
	for _, cmd := range subcmds {
		var stdout, stderr bytes.Buffer
		code := runApp([]string{cmd}, &stdout, &stderr)
		if code != 0 {
			t.Errorf("runApp %s 期望返回 0, 得到 %d", cmd, code)
		}
		if !strings.Contains(stdout.String(), Version) {
			t.Errorf("runApp %s 未包含版本号 %s, 得到: %s", cmd, Version, stdout.String())
		}
	}
}

func TestRunApp_UnknownCommand(t *testing.T) {
	var stdout, stderr bytes.Buffer
	code := runApp([]string{"nonexistent-cmd"}, &stdout, &stderr)
	if code != 1 {
		t.Errorf("未知命令期望返回 1, 得到 %d", code)
	}
	if !strings.Contains(stderr.String(), "未知子命令: nonexistent-cmd") {
		t.Errorf("stderr 未包含未知命令提示: %s", stderr.String())
	}
}

func TestRunApp_ProbeMissingSymbol(t *testing.T) {
	var stdout, stderr bytes.Buffer
	code := runApp([]string{"probe"}, &stdout, &stderr)
	if code != 1 {
		t.Errorf("probe 缺失参数期望返回 1, 得到 %d", code)
	}
	if !strings.Contains(stderr.String(), "必须指定 --symbol") {
		t.Errorf("stderr 未提示必须指定 --symbol: %s", stderr.String())
	}
}

func TestRunApp_InvalidFlag(t *testing.T) {
	var stdout, stderr bytes.Buffer
	code := runApp([]string{"check", "--unknown-flag"}, &stdout, &stderr)
	if code != 1 {
		t.Errorf("非法 flag 期望返回 1, 得到 %d", code)
	}
}

func TestRunApp_ControlConfirmationGuard(t *testing.T) {
	cases := [][]string{
		{"halt"},
		{"trip"},
		{"untrip"},
	}
	for _, c := range cases {
		var stdout, stderr bytes.Buffer
		code := runApp(c, &stdout, &stderr)
		if code != 1 {
			t.Errorf("runApp %v 缺失 confirm 期望被护栏拦截返回 1, 得到 %d", c, code)
		}
	}
}
