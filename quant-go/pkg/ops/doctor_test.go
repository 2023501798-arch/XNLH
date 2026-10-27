package ops

import (
	"bytes"
	"context"
	"database/sql"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/output"
)

// Run the real diagnostic in a private network namespace. Config overrides alone
// do not isolate its default SSH runner or its real HTTP client.
func TestRunDoctor_LocalOnly(t *testing.T) {

	if os.Getenv("XNLH_DOCTOR_OFFLINE_CHILD") != "1" {
		for _, mode := range []string{"success", "cancelled", "probe_timeout", "command_timeout"} {
			t.Run(mode, func(t *testing.T) {
				private := t.TempDir()
				parentNet, err := os.Readlink("/proc/self/ns/net")
				if err != nil {
					t.Fatal(err)
				}
				script := `#!/bin/sh
printf 'CALL\n' >> "$HOME/ssh-attempts"
printf 'ARG:%s\n' "$@" >> "$HOME/ssh-attempts"
case "$*" in
 *"echo pong"*)
  if [ "$DOCTOR_MODE" = probe_timeout ]; then exec sleep 30; fi
  printf 'pong\n';;
 *)
  if [ "$DOCTOR_MODE" = command_timeout ]; then exec sleep 30; fi
  printf 'SVC_REAL:active\nSVC_DASH:active\nSVC_MKT:active\n';;
esac
`
				if err := os.WriteFile(filepath.Join(private, "ssh"), []byte(script), 0700); err != nil {
					t.Fatal(err)
				}
				ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
				defer cancel()
				cmd := exec.CommandContext(ctx, "unshare", "-Urnm", "--", os.Args[0], "-test.run=^TestRunDoctor_LocalOnly$", "-test.v")
				cmd.Dir = private
				cmd.Env = []string{"PATH=" + private + ":/usr/bin:/bin", "HOME=" + private, "XNLH_DOCTOR_OFFLINE_CHILD=1", "XNLH_DOCTOR_PARENT_NET=" + parentNet, "DOCTOR_MODE=" + mode}
				out, err := cmd.CombinedOutput()
				if err != nil {
					t.Fatalf("offline doctor failed (no unsafe fallback): %v\n%s", err, out)
				}
				attempts, err := os.ReadFile(filepath.Join(private, "ssh-attempts"))
				if mode == "cancelled" {
					if !os.IsNotExist(err) {
						t.Fatalf("cancelled doctor spawned SSH: %s %v", attempts, err)
					}
					return
				}
				if err != nil || !strings.Contains(string(attempts), "ARG:doctor-fixture.invalid") || !strings.Contains(string(attempts), "ARG:9999") || !strings.Contains(string(attempts), "dummy_key") {
					t.Fatalf("configured target not used: %s %v", attempts, err)
				}
				if strings.Contains(string(attempts), "sqlite3") || strings.Contains(string(attempts), ".backup") {
					t.Fatalf("doctor remote probe accessed database: %s", attempts)
				}
				expected := 2
				if mode == "probe_timeout" {
					expected = 1
				}
				if strings.Count(string(attempts), "CALL\n") != expected {
					t.Fatalf("unexpected SSH retry count: %s", attempts)
				}
				t.Log(string(out))
			})
		}
		return
	}
	parentNet := os.Getenv("XNLH_DOCTOR_PARENT_NET")
	childNet, err := os.Readlink("/proc/self/ns/net")
	if err != nil || parentNet == "" || parentNet == childNet {
		t.Fatalf("network namespace not isolated: %s %s %v", parentNet, childNet, err)
	}

	tmpDir := t.TempDir()
	dbPath := filepath.Join(tmpDir, "trading_log.db")

	// 创建带完整表结构的 mock db
	createMockTradingDB(t, dbPath)

	cfg := &config.Config{
		ProjectRoot:    tmpDir,
		DataDir:        tmpDir,
		TradingDBPath:  dbPath,
		CloudHost:      "doctor-fixture.invalid",
		SSHPort:        "9999", // Namespace and SSH stub enforce isolation; config alone does not.
		SSHKeyPath:     filepath.Join(tmpDir, "dummy_key"),
		AccountAddress: "0x0000000000000000000000000000000000000001",
	}

	var stdout, stderr bytes.Buffer
	p := output.NewPrinter(&stdout, &stderr, output.FormatTable, true, false, false)

	mode := os.Getenv("DOCTOR_MODE")
	timeout := 3 * time.Second
	if mode != "success" {
		timeout = time.Second
	}
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	if mode == "cancelled" {
		cancel()
	}

	err = RunDoctor(ctx, cfg, p)
	if err == nil {
		t.Fatal("离线 API/不完整数据库诊断失败必须返回非零，仍须完成报告")
	}

	outStr := stdout.String()
	if mode == "success" {
		for _, name := range []string{"xnlh-real", "xnlh-dashboard", "xnlh-market-collector"} {
			found := false
			for _, line := range strings.Split(outStr, "\n") {
				if strings.Contains(line, name) && strings.Contains(line, "PASS") {
					found = true
				}
			}
			if !found {
				t.Fatalf("service fixture lost successful state for %s: %s", name, outStr)
			}
		}
	}

	if mode == "success" && !strings.Contains(outStr, "doctor-fixture.invalid:9999") {
		t.Errorf("diagnostic did not use configured SSH target: %s", outStr)
	}
	if mode != "success" {
		expected := "deadline exceeded"
		if mode == "cancelled" {
			expected = "context canceled"
		}
		if !strings.Contains(outStr, expected) {
			t.Fatalf("doctor lost cancellation reason: %s", outStr)
		}
	}
	if !strings.Contains(outStr, "XNLH 系统全景自动诊断") {
		t.Errorf("未包含诊断标题: %s", outStr)
	}
	if !strings.Contains(outStr, "本地 trading_log.db") {
		t.Errorf("未包含本地数据库检查项: %s", outStr)
	}
}

func createMockTradingDB(t *testing.T, dbPath string) {
	t.Helper()
	sqlStmt := `
		CREATE TABLE trades (ts TEXT, trade_id TEXT, symbol TEXT, direction TEXT, entry_price REAL, exit_price REAL, entry_time TEXT, exit_time TEXT, exit_type TEXT, pnl REAL, pnl_pct REAL, fee_total REAL);
		CREATE TABLE equity (ts TEXT, equity REAL, capital REAL, positions INTEGER);
		CREATE TABLE position_snapshots (symbol TEXT, size REAL, entry_price REAL, mark_price REAL, ts TEXT);
		CREATE TABLE signals (symbol TEXT, signal INTEGER, ts TEXT);
		CREATE TABLE event_log (ts TEXT, event_type TEXT, message TEXT);
		CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);
		INSERT INTO equity VALUES ('2026-09-24T17:00:00Z', 789.64, 789.64, 1);
		INSERT INTO position_snapshots VALUES ('NBIS', 1.27, 247.70, 248.00, '2026-09-24T17:00:00Z');
		INSERT INTO shadow_state VALUES ('breadth_gate_state', '{"asof":"2026-09-24 06:00:00","day":"2026-09-24","n_elig":70,"b_now":0.629,"b_ref_7d":0.814,"drop_pp":-18.5,"new_trigger":false,"state":"OFF","needs_human":false,"reason":null}');
	`
	f, err := os.Create(dbPath)
	if err != nil {
		t.Fatalf("创建 db 文件失败: %v", err)
	}
	_ = f.Close()

	d, err := sql.Open("sqlite", dbPath)
	if err != nil {
		t.Fatalf("连接 db 失败: %v", err)
	}
	defer d.Close()

	if _, err := d.Exec(sqlStmt); err != nil {
		t.Fatalf("初始化 mock db 失败: %v", err)
	}
}

// Explicit resolved configuration wins over legacy SSH environment fallback.
func TestSSHRunnerConfiguredTargetPrecedence(t *testing.T) {
	t.Setenv("HOME", t.TempDir())
	for _, tc := range []struct {
		name            string
		cfg             *config.Config
		env             bool
		host, port, key string
	}{
		{"defaults", nil, false, DefaultHost, DefaultPort, ""},
		{"legacy_environment", nil, true, "env-host.invalid", "2201", "/private/env-key"},
		{"explicit_over_environment", &config.Config{CloudHost: "cfg-host.invalid", SSHPort: "2302", SSHKeyPath: "/private/config key"}, true, "cfg-host.invalid", "2302", "/private/config key"},
		{"partial_configuration", &config.Config{CloudHost: "cfg-host.invalid"}, true, "cfg-host.invalid", "2201", "/private/env-key"},
		{"empty_configuration", &config.Config{}, false, DefaultHost, DefaultPort, ""},
	} {
		t.Run(tc.name, func(t *testing.T) {
			t.Setenv("XNLH_SSH_HOST", "")
			t.Setenv("XNLH_SSH_PORT", "")
			t.Setenv("XNLH_SSH_KEY", "")
			if tc.env {
				t.Setenv("XNLH_SSH_HOST", "env-host.invalid")
				t.Setenv("XNLH_SSH_PORT", "2201")
				t.Setenv("XNLH_SSH_KEY", "/private/env-key")
			}
			got := NewSSHRunnerWithConfig(tc.cfg)
			key := tc.key
			if key == "" {
				key = filepath.Join(os.Getenv("HOME"), ".ssh", "xnlh-new")
			}
			if got.Host != tc.host || got.Port != tc.port || got.KeyPath != key {
				t.Fatalf("target mismatch: %+v want %s/%s/%s", got, tc.host, tc.port, key)
			}
		})
	}
}

func installDoctorSSHStub(t *testing.T, body string) string {
	t.Helper()
	dir := t.TempDir()
	log := filepath.Join(dir, "calls")
	script := "#!/bin/sh\nprintf 'call\\n' >> \"$DOCTOR_STUB_LOG\"\n" + body + "\n"
	if err := os.WriteFile(filepath.Join(dir, "ssh"), []byte(script), 0700); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", dir+":/usr/bin:/bin")
	t.Setenv("DOCTOR_STUB_LOG", log)
	t.Setenv("XNLH_SSH_PROXY", "")
	return log
}

func TestDoctorSSHDeadlineAndCancellation(t *testing.T) {
	for _, stage := range []string{"already_cancelled", "proxy_timeout", "command_timeout"} {
		t.Run(stage, func(t *testing.T) {
			log := installDoctorSSHStub(t, "exec sleep 30")
			r := &SSHRunner{Host: "fixture.invalid", Port: "2302", KeyPath: "/private/key with spaces", ProxyCmd: "stale proxy"}
			ctx, cancel := context.WithTimeout(context.Background(), 100*time.Millisecond)
			defer cancel()
			if stage == "already_cancelled" {
				cancel()
			}
			start := time.Now()
			if stage == "command_timeout" {
				_, err := r.RunSSHContext(ctx, "echo fixture")
				if !errors.Is(err, context.DeadlineExceeded) {
					t.Fatalf("deadline lost: %v", err)
				}
			} else {
				if r.PickProxyContext(ctx) {
					t.Fatal("cancelled probe accepted")
				}
				if r.ProxyCmd != "" {
					t.Fatal("stale proxy retained")
				}
				if stage == "already_cancelled" {
					_, err := r.RunSSHContext(ctx, "echo fixture")
					if !errors.Is(err, context.Canceled) {
						t.Fatalf("cancellation lost: %v", err)
					}
				}
			}
			if time.Since(start) > 2*time.Second {
				t.Fatal("SSH escaped caller deadline")
			}
			calls, err := os.ReadFile(log)
			if stage == "already_cancelled" {
				if !os.IsNotExist(err) {
					t.Fatalf("cancelled operation spawned ssh: %s %v", calls, err)
				}
			} else if err != nil || string(calls) != "call\n" {
				t.Fatalf("timed-out operation retried: %s %v", calls, err)
			}
		})
	}
}

func TestDoctorSSHRejectsMalformedExplicitTarget(t *testing.T) {
	for _, tc := range []struct{ name, host, port, key string }{
		{"option_host", "-oProxyCommand=bad", "22", "/private/key"},
		{"blank_host", " ", "22", "/private/key"},
		{"newline_host", "host\nother", "22", "/private/key"},
		{"zero_port", "fixture.invalid", "0", "/private/key"},
		{"oversized_port", "fixture.invalid", "65536", "/private/key"},
		{"signed_port", "fixture.invalid", "+22", "/private/key"},
		{"text_port", "fixture.invalid", "invalid", "/private/key"},
		{"whitespace_port", "fixture.invalid", " 22", "/private/key"},
		{"nul_key", "fixture.invalid", "22", "bad\x00key"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			log := installDoctorSSHStub(t, "printf 'pong\\n'")
			r := &SSHRunner{Host: tc.host, Port: tc.port, KeyPath: tc.key, ProxyCmd: "stale"}
			if r.PickProxyContext(context.Background()) {
				t.Fatal("invalid target probed")
			}
			if r.ProxyCmd != "" {
				t.Fatal("stale proxy retained")
			}
			if _, err := r.RunSSHContext(context.Background(), "echo fixture"); err == nil {
				t.Fatal("invalid target executed")
			}
			if _, err := os.Stat(log); !os.IsNotExist(err) {
				t.Fatal("SSH invoked for invalid target")
			}
		})
	}
}

func TestDoctorSSHProbeAcknowledgementAndCommandFailure(t *testing.T) {
	t.Run("stderr_banner_with_valid_stdout", func(t *testing.T) {
		installDoctorSSHStub(t, "printf 'banner\\n' >&2\nprintf 'pong\\n'")
		r := &SSHRunner{Host: "fixture.invalid", Port: "22", KeyPath: "/private/key"}
		if !r.PickProxyContext(context.Background()) || r.ProxyCmd == "" {
			t.Fatal("valid stdout acknowledgement rejected")
		}
	})
	t.Run("substring_is_not_acknowledgement", func(t *testing.T) {
		installDoctorSSHStub(t, "printf 'not pong\\n'")
		r := &SSHRunner{Host: "fixture.invalid", Port: "22", KeyPath: "/private/key"}
		if r.PickProxyContext(context.Background()) {
			t.Fatal("ambiguous acknowledgement accepted")
		}
	})
	t.Run("nonzero_is_not_success", func(t *testing.T) {
		installDoctorSSHStub(t, "printf 'pong\\n'\nexit 9")
		r := &SSHRunner{Host: "fixture.invalid", Port: "22", KeyPath: "/private/key"}
		if r.PickProxyContext(context.Background()) {
			t.Fatal("failed probe accepted")
		}
		out, err := r.RunSSHContext(context.Background(), "echo fixture")
		if err == nil || !strings.Contains(out, "pong") || !strings.Contains(err.Error(), "fixture.invalid:22") {
			t.Fatalf("command failure lost: %q %v", out, err)
		}
	})
}
