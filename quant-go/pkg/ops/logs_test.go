package ops

import (
	"strings"
	"testing"
)

func TestEscapeShellArg(t *testing.T) {
	cases := []struct {
		in   string
		want string
	}{
		{"hello", "hello"},
		{"hello'world", "hello'\"'\"'world"},
		{"", ""},
	}
	for _, c := range cases {
		got := escapeShellArg(c.in)
		if got != c.want {
			t.Errorf("escapeShellArg(%q) = %q; 期望 %q", c.in, got, c.want)
		}
	}
}

func TestLogTargetMapValidity(t *testing.T) {
	requiredServices := []string{"real", "breadth", "heartbeat", "doctor", "signals", "preflight"}
	for _, s := range requiredServices {
		path, ok := logTargetMap[s]
		if !ok || !strings.HasPrefix(path, "/opt/xnlh/") {
			t.Errorf("日志目标映射缺失或路径不合规: service=%s, path=%s", s, path)
		}
	}
}

func TestPrintColorLine(t *testing.T) {
	// 验证彩色输出不发生 panic
	printColorLine("2026-09-23 11:00:00 [ERROR] test error")
	printColorLine("2026-09-23 11:00:00 [WARN] test warning")
	printColorLine("2026-09-23 11:00:00 [OK] test success")
	printColorLine("2026-09-23 11:00:00 [INFO] test info")
	printColorLine("normal log line")
}
