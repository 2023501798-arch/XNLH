package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestWorkspaceCLIIsOfflineAndBypassesAccountConfig(t *testing.T) {
	root := t.TempDir()
	for _, f := range []string{"quant-go/go.mod", "quant-rs/Cargo.toml", "contracts/manifest.json", "quant/requirements.txt"} {
		p := filepath.Join(root, f)
		if err := os.MkdirAll(filepath.Dir(p), 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(p, []byte("fixture"), 0644); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(root, "quant/requirements.txt"), []byte("pandas==1.0\n"), 0644); err != nil {
		t.Fatal(err)
	}
	// An explicit malformed account config must not prevent a purely local report.
	config := filepath.Join(root, "account-config")
	if err := os.WriteFile(config, []byte("XNLH_DATA_DIR=\n"), 0644); err != nil {
		t.Fatal(err)
	}
	var out, errOut bytes.Buffer
	code := runApp([]string{"--config", config, "workspace", "check", "--root", root, "--python", "/does-not-exist/python", "--json"}, &out, &errOut)
	if code != 1 {
		t.Fatalf("want actionable incomplete report, got %d: %s %s", code, out.String(), errOut.String())
	}
	var report struct {
		Scope string `json:"scope"`
		Ready bool   `json:"ready"`
		Items []any  `json:"items"`
	}
	if err := json.Unmarshal(out.Bytes(), &report); err != nil {
		t.Fatalf("%v: %s", err, out.String())
	}
	if report.Scope != "local_workspace" || report.Ready || len(report.Items) == 0 {
		t.Fatal(out.String())
	}
	if errOut.Len() != 0 {
		t.Fatal(errOut.String())
	}
}
func TestWorkspaceCLIUsageAndFlagErrors(t *testing.T) {
	cases := []struct {
		args []string
		want int
	}{{[]string{"workspace", "--help"}, 0}, {[]string{"workspace", "check", "--help"}, 0}, {[]string{"workspace"}, 2}, {[]string{"workspace", "prepare"}, 2}, {[]string{"workspace", "check", "--unknown"}, 2}, {[]string{"workspace", "check", "extra"}, 2}, {[]string{"workspace", "check", "--data-dir", ""}, 2}}
	for _, tc := range cases {
		t.Run(strings.Join(tc.args, "_"), func(t *testing.T) {
			var out, errOut bytes.Buffer
			if code := runApp(tc.args, &out, &errOut); code != tc.want {
				t.Fatalf("%d want %d: %s %s", code, tc.want, out.String(), errOut.String())
			}
		})
	}
}

func TestWorkspaceCLIReadyTableJSONAndQuiet(t *testing.T) {
	root := t.TempDir()
	for _, f := range []string{"quant-go/go.mod", "quant-rs/Cargo.toml", "contracts/manifest.json", "quant/requirements.txt", "data/trading_log.db", "data/alpha_os.db", "data/hyperliquid_1h.db", "quant/universe/universe.db", "quant-rs/target/release/xnlh-ops", "quant-rs/target/release/backtest-cli", "quant-rs/target/release/xnlh-real"} {
		p := filepath.Join(root, f)
		if err := os.MkdirAll(filepath.Dir(p), 0755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(p, []byte("fixture"), 0755); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(filepath.Join(root, "quant/requirements.txt"), []byte("pandas==1.0\n"), 0644); err != nil {
		t.Fatal(err)
	}
	tools := filepath.Join(root, "tools")
	if err := os.MkdirAll(tools, 0755); err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"go", "cargo", "rustc"} {
		if err := os.WriteFile(filepath.Join(tools, name), []byte("#!/bin/sh\nexit 99\n"), 0755); err != nil {
			t.Fatal(err)
		}
	}
	python := filepath.Join(tools, "python")
	script := `#!/bin/sh
printf '%s' '{"executable":"/fixture/python","version":"3.12.3","distributions":{"pandas":["1.0"]}}'
`
	if err := os.WriteFile(python, []byte(script), 0755); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", tools)
	t.Setenv("VIRTUAL_ENV", "")
	t.Setenv("XNLH_DATA_DIR", "")
	t.Setenv("CARGO_TARGET_DIR", "")
	for _, format := range []string{"table", "json", "quiet"} {
		t.Run(format, func(t *testing.T) {
			args := []string{"workspace", "check", "--root", root}
			if format == "json" {
				args = append(args, "--json")
			}
			if format == "quiet" {
				args = append(args, "--quiet")
			}
			var out, errOut bytes.Buffer
			if code := runApp(args, &out, &errOut); code != 0 {
				t.Fatalf("%d: %s %s", code, out.String(), errOut.String())
			}
			if format == "json" {
				var v map[string]any
				if err := json.Unmarshal(out.Bytes(), &v); err != nil || v["ready"] != true {
					t.Fatalf("%v %s", err, out.String())
				}
			} else if !strings.Contains(out.String(), "准备项齐备") {
				t.Fatal(out.String())
			}
			if format == "quiet" && strings.Contains(out.String(), "[OK]") {
				t.Fatal("quiet printed successful items")
			}
		})
	}
}
func TestWorkspaceCLIDiscoversRootFromNestedSourceDirectory(t *testing.T) {
	var out, errOut bytes.Buffer
	code := runApp([]string{"workspace", "check", "--python", "/missing/python", "--json"}, &out, &errOut)
	if code != 1 {
		t.Fatalf("%d %s %s", code, out.String(), errOut.String())
	}
	var v map[string]any
	if err := json.Unmarshal(out.Bytes(), &v); err != nil || v["scope"] != "local_workspace" {
		t.Fatalf("%v %s", err, out.String())
	}
}
