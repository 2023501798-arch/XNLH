package config

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

// The real loader also searches absolute host .env files. Run these public-entry
// tests in a private mount namespace instead of reading the developer's credentials.
func TestConfiguredDataDirectoryBoundary(t *testing.T) {
	if os.Getenv("XNLH_CONFIG_BOUNDARY_CHILD") != "1" {
		private := t.TempDir()
		empty := filepath.Join(private, "empty")
		if err := os.WriteFile(empty, nil, 0600); err != nil {
			t.Fatal(err)
		}
		fallback := filepath.Join(private, "fallback")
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
		cmd := exec.Command("unshare", "-Urm", "--", "/bin/sh", "-c", script, "boundary", os.Args[0], "-test.run=^TestConfiguredDataDirectoryBoundary$", "-test.v")
		cmd.Dir = private
		cmd.Env = []string{"PATH=/usr/local/go/bin:/usr/bin:/bin", "HOME=" + private, "XNLH_CONFIG_BOUNDARY_CHILD=1", "XNLH_BOUNDARY_EMPTY=" + empty, "XNLH_BOUNDARY_FALLBACK=" + fallback}
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("isolated public loader: %v\n%s", err, out)
		}
		t.Log(string(out))
		return
	}
	for _, state := range []string{"missing", "zero", "corrupt", "valid"} {
		t.Run(state, func(t *testing.T) {
			base := t.TempDir()
			selected := filepath.Join(base, "selected")
			legacy := filepath.Join(base, "quant", "data")
			if err := os.MkdirAll(legacy, 0700); err != nil {
				t.Fatal(err)
			}
			old := filepath.Join(legacy, "trading_log.db")
			if err := os.WriteFile(old, []byte("legacy B"), 0600); err != nil {
				t.Fatal(err)
			}
			target := filepath.Join(selected, "trading_log.db")
			if state != "missing" {
				if err := os.Mkdir(selected, 0700); err != nil {
					t.Fatal(err)
				}
				v := []byte{}
				if state != "zero" {
					v = []byte(state)
				}
				if err := os.WriteFile(target, v, 0600); err != nil {
					t.Fatal(err)
				}
			}
			t.Setenv("XNLH_PROJECT_ROOT", base)
			t.Setenv("XNLH_DATA_DIR", selected)
			cfg, err := LoadConfig()
			if err != nil {
				t.Fatal(err)
			}
			if cfg.DataDir != selected || cfg.TradingDBPath != target || cfg.AlphaOSDBPath != filepath.Join(selected, "alpha_os.db") {
				t.Fatalf("selected role escaped: %+v", cfg)
			}
			b, err := os.ReadFile(old)
			if err != nil || string(b) != "legacy B" {
				t.Fatal("legacy modified", err)
			}
			if state == "missing" {
				if _, err := os.Stat(selected); !os.IsNotExist(err) {
					t.Fatal("readonly config created selected directory", err)
				}
			}
		})
	}
	t.Run("file_then_environment_priority", func(t *testing.T) {
		base := t.TempDir()
		fileDir := filepath.Join(base, "from-file")
		envDir := filepath.Join(base, "from-env")
		envFile := filepath.Join(base, "private.env")
		if err := os.WriteFile(envFile, []byte("XNLH_DATA_DIR="+fileDir+"\n"), 0600); err != nil {
			t.Fatal(err)
		}
		t.Setenv("XNLH_PROJECT_ROOT", base)
		os.Unsetenv("XNLH_DATA_DIR")
		cfg, err := LoadConfigWithOptions(LoadOptions{ConfigFile: envFile})
		if err != nil || cfg.DataDir != fileDir {
			t.Fatalf("file directory ignored: %+v %v", cfg, err)
		}
		t.Setenv("XNLH_DATA_DIR", envDir)
		cfg, err = LoadConfigWithOptions(LoadOptions{ConfigFile: envFile})
		if err != nil || cfg.DataDir != envDir {
			t.Fatalf("env precedence: %+v %v", cfg, err)
		}
	})
	t.Run("relative_path_is_absolute_without_creation", func(t *testing.T) {
		base := t.TempDir()
		t.Setenv("XNLH_PROJECT_ROOT", base)
		t.Setenv("XNLH_DATA_DIR", "relative-selected")
		expected, err := filepath.Abs("relative-selected")
		if err != nil {
			t.Fatal(err)
		}
		cfg, err := LoadConfig()
		if err != nil || cfg.DataDir != expected {
			t.Fatalf("relative resolution: %+v %v", cfg, err)
		}
		if _, err = os.Stat(expected); !os.IsNotExist(err) {
			t.Fatal("created relative path", err)
		}
	})
	for _, bad := range []string{"", "   ", "bad\x00path"} {
		t.Run(fmt.Sprintf("invalid_%q", bad), func(t *testing.T) {
			t.Setenv("XNLH_PROJECT_ROOT", t.TempDir())
			// NUL cannot be represented in an OS environment; exercise the
			// real file parser instead of failing before the loader is reached.
			opts := LoadOptions{}
			if strings.ContainsRune(bad, 0) {
				os.Unsetenv("XNLH_DATA_DIR")
				opts.ConfigFile = filepath.Join(t.TempDir(), "bad.env")
				if err := os.WriteFile(opts.ConfigFile, []byte("XNLH_DATA_DIR="+bad+"\n"), 0600); err != nil {
					t.Fatal(err)
				}
			} else {
				t.Setenv("XNLH_DATA_DIR", bad)
			}
			if _, err := LoadConfigWithOptions(opts); err == nil || !strings.Contains(err.Error(), "XNLH_DATA_DIR") {
				t.Fatalf("invalid explicit directory accepted: %v", err)
			}
		})
	}
	t.Run("directory_is_file", func(t *testing.T) {
		base := t.TempDir()
		file := filepath.Join(base, "file")
		if err := os.WriteFile(file, []byte("x"), 0600); err != nil {
			t.Fatal(err)
		}
		t.Setenv("XNLH_PROJECT_ROOT", base)
		t.Setenv("XNLH_DATA_DIR", file)
		if _, err := LoadConfig(); err == nil {
			t.Fatal("non-directory accepted")
		}
	})
	t.Run("legacy_auto_and_universe_role", func(t *testing.T) {
		base := t.TempDir()
		t.Setenv("XNLH_PROJECT_ROOT", base)
		os.Unsetenv("XNLH_DATA_DIR")
		expected := resolveDataDir()
		cfg, err := LoadConfig()
		if err != nil || cfg.DataDir != expected {
			t.Fatal("legacy auto changed", cfg, err)
		}
		selected := filepath.Join(base, "selected")
		t.Setenv("XNLH_DATA_DIR", selected)
		projectPool := filepath.Join(base, "quant", "universe", "universe.db")
		if err := os.MkdirAll(filepath.Dir(projectPool), 0700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(projectPool, []byte("project pool"), 0600); err != nil {
			t.Fatal(err)
		}
		cfg, err = LoadConfig()
		if err != nil || cfg.UniverseDBPath != projectPool {
			t.Fatal("project universe role changed", cfg, err)
		}
		if err := os.Remove(projectPool); err != nil {
			t.Fatal(err)
		}
		cfg, err = LoadConfig()
		if err != nil || cfg.UniverseDBPath != filepath.Join(selected, "universe.db") {
			t.Fatal("existing universe fallback changed", cfg, err)
		}
	})
}
