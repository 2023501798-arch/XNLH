package ops

import (
	"bytes"
	"context"
	"crypto/sha256"
	"database/sql"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/output"
)

func syncFixture(t *testing.T) (*config.Config, string, string) {
	t.Helper()
	base := t.TempDir()
	bin := filepath.Join(base, "bin")
	if err := os.Mkdir(bin, 0700); err != nil {
		t.Fatal(err)
	}
	// Real RunSync -> SSHRunner -> exec.Command. The only two executables on PATH
	// are fixtures, so neither a real SSH connection nor a credential read can occur.
	ssh := `#!/bin/sh
for last do :; done
printf 'ssh:%s\n' "$last" >> "$SYNC_CALLS"
case "$last" in
 'echo pong') printf 'pong\n';;
 sqlite3*) if [ "$SYNC_SNAPSHOT_FAIL" = 1 ]; then exit 7; fi;;
esac
`
	scp := `#!/bin/sh
for last do :; done
printf 'scp:%s\n' "$last" >> "$SYNC_CALLS"
if [ "$SYNC_DOWNLOAD_FAIL" = 1 ]; then exit 8; fi
/bin/cp "$SYNC_FIXTURE" "$last"
`
	for name, body := range map[string]string{"ssh": ssh, "scp": scp} {
		if err := os.WriteFile(filepath.Join(bin, name), []byte(body), 0700); err != nil {
			t.Fatal(err)
		}
	}
	fixture := filepath.Join(base, "fixture.db")
	d, err := sql.Open("sqlite", fixture)
	if err != nil {
		t.Fatal(err)
	}
	_, err = d.Exec("CREATE TABLE fresh_data(x INTEGER); INSERT INTO fresh_data VALUES (7)")
	if err != nil {
		t.Fatal(err)
	}
	if err = d.Close(); err != nil {
		t.Fatal(err)
	}
	tmp := filepath.Join(base, "tmp")
	if err = os.Mkdir(tmp, 0700); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", bin)
	t.Setenv("TMPDIR", tmp)
	t.Setenv("SYNC_FIXTURE", fixture)
	t.Setenv("SYNC_CALLS", filepath.Join(base, "calls"))
	t.Setenv("XNLH_SSH_PROXY", "fixture-only")
	t.Setenv("XNLH_SSH_HOST", "fixture.invalid")
	t.Setenv("XNLH_SSH_KEY", filepath.Join(base, "nonexistent-key"))
	t.Setenv("SYNC_DOWNLOAD_FAIL", "")
	t.Setenv("SYNC_SNAPSHOT_FAIL", "")
	project := filepath.Join(base, "project")
	selected := filepath.Join(base, "selected", "nested")
	return &config.Config{ProjectRoot: project, DataDir: selected, TradingDBPath: filepath.Join(selected, "trading_log.db"), AlphaOSDBPath: filepath.Join(selected, "alpha_os.db")}, fixture, base
}

func TestRunSyncSelectedTargets(t *testing.T) {
	for _, role := range []string{"trading", "alpha", "universe", "all", ""} {
		t.Run("role_"+role, func(t *testing.T) {
			cfg, fixture, base := syncFixture(t)
			before, err := os.ReadFile(fixture)
			if err != nil {
				t.Fatal(err)
			}
			code, err := RunSync(cfg, SyncOptions{DBType: role})
			if err != nil || code != 0 {
				t.Fatal(code, err)
			}
			targets := []string{cfg.TradingDBPath}
			if role == "alpha" {
				targets = []string{cfg.AlphaOSDBPath}
			}
			canonical := filepath.Join(cfg.ProjectRoot, "quant", "universe", "universe.db")
			if role == "universe" {
				targets = []string{canonical}
			}
			if role == "all" {
				targets = []string{cfg.TradingDBPath, cfg.AlphaOSDBPath, canonical}
			}
			for _, p := range targets {
				actual, err := os.ReadFile(p)
				if err != nil || sha256.Sum256(actual) != sha256.Sum256(before) {
					t.Errorf("wrong download target %s: %v", p, err)
				}
			}
			for _, name := range []string{"trading_log.db", "alpha_os.db"} {
				if _, err := os.Stat(filepath.Join(cfg.ProjectRoot, "data", name)); !os.IsNotExist(err) {
					t.Error("unselected project/data file created", name, err)
				}
			}
			files, err := os.ReadDir(filepath.Join(base, "tmp"))
			if err != nil || len(files) != 0 {
				t.Fatal("temporary download leaked", files, err)
			}
			calls, err := os.ReadFile(filepath.Join(base, "calls"))
			if err != nil || !strings.Contains(string(calls), "ssh:rm -f /tmp/sync_") {
				t.Fatal("remote fixture cleanup not requested", err)
			}
		})
	}
}

func TestRunSyncFailurePreservesOldTarget(t *testing.T) {
	for _, failure := range []string{"download", "snapshot", "integrity"} {
		t.Run(failure, func(t *testing.T) {
			cfg, fixture, base := syncFixture(t)
			if err := os.MkdirAll(filepath.Dir(cfg.TradingDBPath), 0700); err != nil {
				t.Fatal(err)
			}
			old := []byte("prior selected target")
			if err := os.WriteFile(cfg.TradingDBPath, old, 0600); err != nil {
				t.Fatal(err)
			}
			if failure == "download" {
				t.Setenv("SYNC_DOWNLOAD_FAIL", "1")
			}
			if failure == "snapshot" {
				t.Setenv("SYNC_SNAPSHOT_FAIL", "1")
			}
			if failure == "integrity" {
				if err := os.WriteFile(fixture, []byte("broken sqlite"), 0600); err != nil {
					t.Fatal(err)
				}
			}
			code, err := RunSync(cfg, SyncOptions{})
			if err == nil || code == 0 {
				t.Fatal("failed transfer accepted", code, err)
			}
			got, err := os.ReadFile(cfg.TradingDBPath)
			if err != nil || string(got) != string(old) {
				t.Fatal("old destination modified", err)
			}
			files, err := os.ReadDir(filepath.Join(base, "tmp"))
			if err != nil || len(files) != 0 {
				t.Fatal("temporary download leaked", files, err)
			}
		})
	}
}

func TestRunSyncBackupSelectedTarget(t *testing.T) {
	cfg, _, _ := syncFixture(t)
	if err := os.MkdirAll(filepath.Dir(cfg.TradingDBPath), 0700); err != nil {
		t.Fatal(err)
	}
	old := []byte("old selected content")
	if err := os.WriteFile(cfg.TradingDBPath, old, 0600); err != nil {
		t.Fatal(err)
	}
	code, err := RunSync(cfg, SyncOptions{Backup: true})
	if code != 0 || err != nil {
		t.Fatal(code, err)
	}
	matches, err := filepath.Glob(filepath.Join(cfg.ProjectRoot, "backup", "server-*", "trading_log.db"))
	if err != nil || len(matches) != 1 {
		t.Fatal("backup missing", matches, err)
	}
	actual, err := os.ReadFile(matches[0])
	if err != nil || string(actual) != string(old) {
		t.Fatal("wrong backup", err)
	}
}

func TestRunSyncDefaultLayoutAndInvalidTargets(t *testing.T) {
	t.Run("default_layout", func(t *testing.T) {
		cfg, fixture, _ := syncFixture(t)
		cfg.TradingDBPath = filepath.Join(cfg.ProjectRoot, "data", "trading_log.db")
		cfg.AlphaOSDBPath = filepath.Join(cfg.ProjectRoot, "data", "alpha_os.db")
		code, err := RunSync(cfg, SyncOptions{DBType: "all"})
		if code != 0 || err != nil {
			t.Fatal(code, err)
		}
		want, err := os.ReadFile(fixture)
		if err != nil {
			t.Fatal(err)
		}
		for _, p := range []string{cfg.TradingDBPath, cfg.AlphaOSDBPath} {
			got, err := os.ReadFile(p)
			if err != nil || sha256.Sum256(got) != sha256.Sum256(want) {
				t.Fatal("legacy layout mismatch", p, err)
			}
		}
	})
	for _, bad := range []string{"", "  ", "bad\x00path"} {
		t.Run("invalid_"+bad, func(t *testing.T) {
			cfg, _, base := syncFixture(t)
			cfg.TradingDBPath = bad
			code, err := RunSync(cfg, SyncOptions{})
			if code == 0 || err == nil {
				t.Fatal("invalid destination accepted")
			}
			if _, err := os.Stat(filepath.Join(base, "calls")); !os.IsNotExist(err) {
				t.Fatal("transport called for invalid destination", err)
			}
		})
	}
}

// Public configuration and I/O are linked in one process; only SSH/SCP are fake.
func TestConfiguredSyncReadback(t *testing.T) {
	if os.Getenv("XNLH_SYNC_READBACK_CHILD") != "1" {
		base := t.TempDir()
		empty := filepath.Join(base, "empty")
		if err := os.WriteFile(empty, nil, 0600); err != nil {
			t.Fatal(err)
		}
		fallback := filepath.Join(base, "fallback")
		if err := os.Mkdir(fallback, 0700); err != nil {
			t.Fatal(err)
		}
		script := `set -eu
for f in /mnt/d/XNLH/.env /opt/xnlh/.env; do
 if [ -e "$f" ]; then mount --bind "$XNLH_BOUNDARY_EMPTY" "$f"; fi
done
for d in /mnt/d/XNLH/data /opt/xnlh/data; do
 if [ -d "$d" ]; then mount --bind "$XNLH_BOUNDARY_FALLBACK" "$d"; fi
done
exec "$@"`
		cmd := exec.Command("unshare", "-Urm", "--", "/bin/sh", "-c", script, "readback", os.Args[0], "-test.run=^TestConfiguredSyncReadback$", "-test.v")
		cmd.Dir = base
		cmd.Env = []string{"PATH=/usr/bin:/bin", "HOME=" + base, "XNLH_SYNC_READBACK_CHILD=1", "XNLH_BOUNDARY_EMPTY=" + empty, "XNLH_BOUNDARY_FALLBACK=" + fallback}
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("isolated readback: %v\n%s", err, out)
		}
		t.Log(string(out))
		return
	}
	for _, state := range []string{"missing", "zero", "corrupt", "valid", "config_file"} {
		t.Run(state, func(t *testing.T) {
			original, fixture, base := syncFixture(t)
			selected := filepath.Join(original.ProjectRoot, "selected")
			target := filepath.Join(selected, "trading_log.db")
			legacy := filepath.Join(original.ProjectRoot, "quant", "data", "trading_log.db")
			if err := os.MkdirAll(filepath.Dir(legacy), 0700); err != nil {
				t.Fatal(err)
			}
			d, err := sql.Open("sqlite", legacy)
			if err != nil {
				t.Fatal(err)
			}
			if _, err = d.Exec("CREATE TABLE legacy_B(x INTEGER)"); err != nil {
				t.Fatal(err)
			}
			if err = d.Close(); err != nil {
				t.Fatal(err)
			}
			if state != "missing" && state != "config_file" {
				if err = os.MkdirAll(selected, 0700); err != nil {
					t.Fatal(err)
				}
				if state == "valid" {
					b, err := os.ReadFile(fixture)
					if err != nil {
						t.Fatal(err)
					}
					if err = os.WriteFile(target, b, 0600); err != nil {
						t.Fatal(err)
					}
				} else {
					var data []byte
					if state == "corrupt" {
						data = []byte("corrupt SQLite")
					}
					if err = os.WriteFile(target, data, 0600); err != nil {
						t.Fatal(err)
					}
				}
			}
			before, err := os.ReadFile(legacy)
			if err != nil {
				t.Fatal(err)
			}
			fixtureBefore, err := os.ReadFile(fixture)
			if err != nil {
				t.Fatal(err)
			}
			t.Setenv("XNLH_PROJECT_ROOT", original.ProjectRoot)
			opts := config.LoadOptions{}
			if state == "config_file" {
				os.Unsetenv("XNLH_DATA_DIR")
				opts.ConfigFile = filepath.Join(base, "private.env")
				if err = os.WriteFile(opts.ConfigFile, []byte("XNLH_DATA_DIR="+selected+"\n"), 0600); err != nil {
					t.Fatal(err)
				}
			} else {
				t.Setenv("XNLH_DATA_DIR", selected)
			}
			cfg, err := config.LoadConfigWithOptions(opts)
			if err != nil {
				t.Fatal(err)
			}
			if cfg.TradingDBPath != target {
				t.Fatalf("selected trading path escaped: %s", cfg.TradingDBPath)
			}
			diagnose := func() (string, error) {
				var b, e bytes.Buffer
				p := output.NewPrinter(&b, &e, output.FormatJSON, true, false, false)
				err := RunDBDiag(context.Background(), cfg, p, DBDiagOptions{Action: "tables", TargetDB: "trading"})
				return b.String(), err
			}
			prior, priorErr := diagnose()
			if strings.Contains(prior, "legacy_B") {
				t.Fatal("legacy B read before sync")
			}
			if (state == "missing" || state == "config_file" || state == "corrupt") && priorErr == nil {
				t.Fatal("invalid/missing input accepted", prior)
			}
			if state == "missing" || state == "config_file" {
				if _, err = os.Stat(selected); !os.IsNotExist(err) {
					t.Fatal("readonly stage created selected directory", err)
				}
			}
			code, err := RunSync(cfg, SyncOptions{})
			if code != 0 || err != nil {
				t.Fatal(code, err)
			}
			after, err := diagnose()
			if err != nil || !strings.Contains(after, "fresh_data") || strings.Contains(after, "legacy_B") {
				t.Fatal("wrong readback", after, err)
			}
			actual, err := os.ReadFile(target)
			if err != nil || sha256.Sum256(actual) != sha256.Sum256(fixtureBefore) {
				t.Fatal("wrong synchronized content", err)
			}
			old, err := os.ReadFile(legacy)
			if err != nil || sha256.Sum256(old) != sha256.Sum256(before) {
				t.Fatal("legacy B changed", err)
			}
			f, err := os.ReadFile(fixture)
			if err != nil || sha256.Sum256(f) != sha256.Sum256(fixtureBefore) {
				t.Fatal("fixture changed", err)
			}
		})
	}
}
