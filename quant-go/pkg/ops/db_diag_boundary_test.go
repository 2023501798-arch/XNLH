package ops

import (
	"bytes"
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/output"
)

func TestDBDiagHLUsesSelectedDirectory(t *testing.T) {
	for _, state := range []string{"valid", "missing", "zero", "corrupt"} {
		t.Run(state, func(t *testing.T) {
			base := t.TempDir()
			selected := filepath.Join(base, "selected")
			legacy := filepath.Join(base, "project", "quant", "data")
			for _, dir := range []string{selected, legacy} {
				if err := os.MkdirAll(dir, 0700); err != nil {
					t.Fatal(err)
				}
			}
			makeDB := func(path, table string) {
				db, err := sql.Open("sqlite", path)
				if err != nil {
					t.Fatal(err)
				}
				if _, err = db.Exec("CREATE TABLE " + table + " (x INTEGER)"); err != nil {
					t.Fatal(err)
				}
				if err = db.Close(); err != nil {
					t.Fatal(err)
				}
			}
			old := filepath.Join(legacy, "hyperliquid_1h.db")
			makeDB(old, "legacy_B")
			chosen := filepath.Join(selected, "hyperliquid_1h.db")
			if state == "valid" {
				makeDB(chosen, "selected_A")
			}
			if state == "zero" {
				if err := os.WriteFile(chosen, nil, 0600); err != nil {
					t.Fatal(err)
				}
			}
			if state == "corrupt" {
				if err := os.WriteFile(chosen, []byte("bad sqlite"), 0600); err != nil {
					t.Fatal(err)
				}
			}
			before, err := os.ReadFile(old)
			if err != nil {
				t.Fatal(err)
			}
			cfg := &config.Config{ProjectRoot: filepath.Join(base, "project"), DataDir: selected}
			var stdout, stderr bytes.Buffer
			printer := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)
			err = RunDBDiag(context.Background(), cfg, printer, DBDiagOptions{Action: "tables", TargetDB: "hl"})
			if state == "valid" {
				if err != nil || !strings.Contains(stdout.String(), "selected_A") {
					t.Fatalf("selected input: %v %s", err, stdout.String())
				}
			} else if state != "zero" && err == nil {
				t.Fatalf("%s selected DB must fail: %s", state, stdout.String())
			}
			if strings.Contains(stdout.String(), "legacy_B") {
				t.Fatalf("foreign data leaked: %s", stdout.String())
			}
			after, err := os.ReadFile(old)
			if err != nil {
				t.Fatal(err)
			}
			if sha256.Sum256(before) != sha256.Sum256(after) {
				t.Fatal("foreign fixture modified")
			}
			if state == "missing" {
				if _, err := os.Stat(chosen); !os.IsNotExist(err) {
					t.Fatal("missing readonly DB created")
				}
			}
		})
	}
}

func TestDBDiagStatsAndOtherRolePaths(t *testing.T) {
	for _, missingHL := range []bool{false, true} {
		t.Run(map[bool]string{false: "all_present", true: "hl_missing"}[missingHL], func(t *testing.T) {
			base := t.TempDir()
			selected := filepath.Join(base, "selected")
			legacy := filepath.Join(base, "project", "quant", "data")
			for _, dir := range []string{selected, legacy} {
				if err := os.MkdirAll(dir, 0700); err != nil {
					t.Fatal(err)
				}
			}
			paths := map[string]string{"trading": filepath.Join(selected, "custom-trades.db"), "alpha": filepath.Join(selected, "custom-alpha.db"), "universe": filepath.Join(selected, "custom-universe.db"), "hl": filepath.Join(selected, "hyperliquid_1h.db")}
			create := func(path, table string) {
				db, err := sql.Open("sqlite", path)
				if err != nil {
					t.Fatal(err)
				}
				defer db.Close()
				if _, err = db.Exec("CREATE TABLE " + table + " (x INTEGER)"); err != nil {
					t.Fatal(err)
				}
			}
			old := filepath.Join(legacy, "hyperliquid_1h.db")
			create(old, "legacy_B")
			before := map[string][32]byte{}
			for role, path := range paths {
				if role == "hl" && missingHL {
					continue
				}
				create(path, role+"_selected")
				b, err := os.ReadFile(path)
				if err != nil {
					t.Fatal(err)
				}
				before[path] = sha256.Sum256(b)
			}
			b, err := os.ReadFile(old)
			if err != nil {
				t.Fatal(err)
			}
			before[old] = sha256.Sum256(b)
			cfg := &config.Config{ProjectRoot: filepath.Join(base, "project"), DataDir: selected, TradingDBPath: paths["trading"], AlphaOSDBPath: paths["alpha"], UniverseDBPath: paths["universe"]}
			var stdout, stderr bytes.Buffer
			printer := output.NewPrinter(&stdout, &stderr, output.FormatJSON, true, false, false)
			if err := RunDBDiag(context.Background(), cfg, printer, DBDiagOptions{Action: "stats"}); err != nil {
				t.Fatal(err)
			}
			var stats []DBStatsItem
			if err := json.Unmarshal(stdout.Bytes(), &stats); err != nil {
				t.Fatal(err)
			}
			found := map[string]bool{}
			for _, item := range stats {
				want, ok := paths[item.Name]
				if !ok || item.Path != want {
					t.Fatalf("unexpected role/path: %+v", item)
				}
				found[item.Name] = true
			}
			for _, role := range []string{"trading", "alpha", "universe"} {
				if !found[role] {
					t.Fatalf("missing %s stats", role)
				}
				stdout.Reset()
				if err := RunDBDiag(context.Background(), cfg, printer, DBDiagOptions{Action: "tables", TargetDB: role}); err != nil {
					t.Fatal(err)
				}
				if !strings.Contains(stdout.String(), role+"_selected") {
					t.Fatalf("wrong role table: %s", stdout.String())
				}
			}
			if !missingHL && !found["hl"] {
				t.Fatal("HL stats omitted")
			}
			for path, sum := range before {
				b, err := os.ReadFile(path)
				if err != nil {
					t.Fatal(err)
				}
				if sha256.Sum256(b) != sum {
					t.Fatalf("readonly fixture changed: %s", path)
				}
			}
			if missingHL {
				if _, err := os.Stat(paths["hl"]); !os.IsNotExist(err) {
					t.Fatal("stats created missing HL")
				}
			}
		})
	}
}
