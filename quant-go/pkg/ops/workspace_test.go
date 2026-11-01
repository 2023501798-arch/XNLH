package ops

import (
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func workspaceFixture(t *testing.T) (string, WorkspaceOptions) {
	t.Helper()
	root := t.TempDir()
	files := []string{"quant-go/go.mod", "quant-rs/Cargo.toml", "contracts/manifest.json", "data/alpha_os.db", "data/hyperliquid_1h.db", "data/trading_log.db", "quant/universe/universe.db", "quant-rs/target/release/xnlh-ops", "quant-rs/target/release/backtest-cli", "quant-rs/target/release/xnlh-real"}
	for _, name := range files {
		workspaceWrite(t, filepath.Join(root, name), "fixture", 0755)
	}
	workspaceWrite(t, filepath.Join(root, "quant/requirements.txt"), "pandas==9.9.9\n", 0644)
	tools := filepath.Join(root, "tools")
	for _, name := range []string{"go", "cargo", "rustc", "ssh", "curl", "pip"} {
		workspaceWrite(t, filepath.Join(tools, name), "#!/bin/sh\nexit 99\n", 0755)
	}
	t.Setenv("PATH", tools)
	t.Setenv("XNLH_DATA_DIR", "")
	t.Setenv("CARGO_TARGET_DIR", "")
	py := filepath.Join(tools, "python3")
	workspacePython(t, py, `{"executable":"/fixture/python","version":"3.12.1","distributions":{"pandas":["9.9.9"]}}`)
	return root, WorkspaceOptions{Root: root, Python: py}
}

func workspaceWrite(t *testing.T, path, content string, mode os.FileMode) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(content), mode); err != nil {
		t.Fatal(err)
	}
}
func workspacePython(t *testing.T, path, response string) {
	t.Helper()
	workspaceWrite(t, path, "#!/bin/sh\nprintf '%s' '"+response+"'\n", 0755)
}
func workspaceItem(t *testing.T, report WorkspaceReport, id string) WorkspaceItem {
	t.Helper()
	for _, item := range report.Items {
		if item.ID == id {
			return item
		}
	}
	t.Fatalf("missing %s: %+v", id, report)
	return WorkspaceItem{}
}

func TestWorkspaceReadyChecksOnlyPresenceWithoutOpeningDatabases(t *testing.T) {
	root, opts := workspaceFixture(t)
	before, _ := os.ReadFile(filepath.Join(root, "data/trading_log.db"))
	report, err := InspectWorkspace(context.Background(), opts)
	if err != nil || !report.Ready || report.Scope != "local_workspace" {
		t.Fatalf("%+v %v", report, err)
	}
	if report.FinancialChecked || report.BuildVerified {
		t.Fatal("availability promoted to financial/build verification")
	}
	after, _ := os.ReadFile(filepath.Join(root, "data/trading_log.db"))
	if string(before) != string(after) {
		t.Fatal("database changed")
	}
	if workspaceItem(t, report, "data.trading").Status != "OK" {
		t.Fatal(report)
	}
	if _, err = time.Parse("2006-01-02 15:04:05", report.CheckedAtUTC); err != nil {
		t.Fatal(err)
	}
	if _, err = json.Marshal(report); err != nil {
		t.Fatal(err)
	}
}
func TestWorkspaceExplicitPathsNeverFallBack(t *testing.T) {
	root, opts := workspaceFixture(t)
	opts.DataDir = "missing-data"
	opts.TargetDir = "missing-target"
	report, err := InspectWorkspace(context.Background(), opts)
	if err != nil || report.Ready {
		t.Fatalf("%+v %v", report, err)
	}
	for _, id := range []string{"data.alpha", "artifact.ops"} {
		if workspaceItem(t, report, id).Status != "FAIL" {
			t.Fatal(report)
		}
	}
	if workspaceItem(t, report, "data.alpha").Path != filepath.Join(root, "missing-data/alpha_os.db") {
		t.Fatal(report)
	}
	if _, err = os.Stat(filepath.Join(root, "missing-data")); !os.IsNotExist(err) {
		t.Fatal("created missing directory")
	}
}
func TestWorkspaceEmptyBrokenAndDirectoryAssetsFail(t *testing.T) {
	root, opts := workspaceFixture(t)
	workspaceWrite(t, filepath.Join(root, "data/alpha_os.db"), "", 0644)
	if err := os.Remove(filepath.Join(root, "data/hyperliquid_1h.db")); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink("absent.db", filepath.Join(root, "data/hyperliquid_1h.db")); err != nil {
		t.Fatal(err)
	}
	if err := os.Remove(filepath.Join(root, "data/trading_log.db")); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(root, "data/trading_log.db"), 0755); err != nil {
		t.Fatal(err)
	}
	report, err := InspectWorkspace(context.Background(), opts)
	if err != nil || report.Ready {
		t.Fatalf("%+v %v", report, err)
	}
	for _, id := range []string{"data.alpha", "data.history", "data.trading"} {
		if workspaceItem(t, report, id).Status != "FAIL" {
			t.Fatal(id, report)
		}
	}
}
func TestWorkspaceDependenciesRejectMissingVersionMismatchAndConflicts(t *testing.T) {
	cases := []string{`{"executable":"/fixture/python","version":"3.12.1","distributions":{}}`, `{"executable":"/fixture/python","version":"3.12.1","distributions":{"pandas":["1.0"]}}`, `{"executable":"/fixture/python","version":"3.12.1","distributions":{"pandas":["9.9.9","1.0"]}}`}
	for _, response := range cases {
		t.Run(response, func(t *testing.T) {
			_, opts := workspaceFixture(t)
			workspacePython(t, opts.Python, response)
			report, err := InspectWorkspace(context.Background(), opts)
			if err != nil || report.Ready || workspaceItem(t, report, "python.dependencies").Status != "FAIL" {
				t.Fatalf("%+v %v", report, err)
			}
		})
	}
}
func TestWorkspacePythonFailureAndUnsupportedRequirements(t *testing.T) {
	for _, response := range []string{"not JSON", `{"version":"3.12.1"}`} {
		t.Run(response, func(t *testing.T) {
			_, opts := workspaceFixture(t)
			workspacePython(t, opts.Python, response)
			report, err := InspectWorkspace(context.Background(), opts)
			if err != nil || report.Ready || workspaceItem(t, report, "python.runtime").Status != "FAIL" {
				t.Fatalf("%+v %v", report, err)
			}
		})
	}
	root, opts := workspaceFixture(t)
	workspaceWrite(t, filepath.Join(root, "quant/requirements.txt"), "pandas>=1\n", 0644)
	report, err := InspectWorkspace(context.Background(), opts)
	if err != nil || report.Ready || workspaceItem(t, report, "python.dependencies").Status != "FAIL" {
		t.Fatalf("%+v %v", report, err)
	}
}
func TestWorkspaceCancelledPythonIsNotReady(t *testing.T) {
	_, opts := workspaceFixture(t)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	report, err := InspectWorkspace(ctx, opts)
	if err != nil || report.Ready || workspaceItem(t, report, "python.runtime").Status != "FAIL" {
		t.Fatalf("%+v %v", report, err)
	}
}
func TestWorkspaceToolAndArtifactFailuresAreActionable(t *testing.T) {
	root, opts := workspaceFixture(t)
	if err := os.Remove(filepath.Join(root, "tools/cargo")); err != nil {
		t.Fatal(err)
	}
	if err := os.Chmod(filepath.Join(root, "quant-rs/target/release/xnlh-ops"), 0644); err != nil {
		t.Fatal(err)
	}
	report, err := InspectWorkspace(context.Background(), opts)
	if err != nil || report.Ready {
		t.Fatalf("%+v %v", report, err)
	}
	for _, id := range []string{"tool.cargo", "artifact.ops"} {
		item := workspaceItem(t, report, id)
		if item.Status != "FAIL" || item.Action == "" {
			t.Fatal(item)
		}
	}
}
func TestWorkspaceRealPythonDoesNotLoadProjectOrPythonPath(t *testing.T) {
	python, err := exec.LookPath("python3")
	if err != nil {
		t.Skip("python3 unavailable")
	}
	root, opts := workspaceFixture(t)
	opts.Python = python
	sentinel := filepath.Join(root, "executed")
	workspaceWrite(t, filepath.Join(root, "sitecustomize.py"), "from pathlib import Path; Path("+`'`+sentinel+`'`+").write_text('bad')", 0644)
	t.Setenv("PYTHONPATH", root)
	t.Setenv("PYTHONSTARTUP", filepath.Join(root, "sitecustomize.py"))
	report, err := InspectWorkspace(context.Background(), opts)
	if err != nil || workspaceItem(t, report, "python.runtime").Status != "OK" {
		t.Fatalf("%+v %v", report, err)
	}
	if _, err = os.Stat(sentinel); !os.IsNotExist(err) {
		t.Fatal("loaded custom startup code")
	}
	for _, f := range []string{"__pycache__", ".env"} {
		if _, err = os.Stat(filepath.Join(root, f)); !os.IsNotExist(err) {
			t.Fatal("unexpected local writes", f)
		}
	}
}
func TestWorkspaceEnvironmentSelectionsAndRootValidation(t *testing.T) {
	root, opts := workspaceFixture(t)
	t.Setenv("XNLH_DATA_DIR", filepath.Join(root, "explicit-missing"))
	t.Setenv("CARGO_TARGET_DIR", filepath.Join(root, "explicit-target"))
	report, err := InspectWorkspace(context.Background(), opts)
	if err != nil || report.Ready || !strings.Contains(workspaceItem(t, report, "data.alpha").Path, "explicit-missing") {
		t.Fatalf("%+v %v", report, err)
	}
	opts.Root = filepath.Join(root, "not-project")
	if _, err := InspectWorkspace(context.Background(), opts); err == nil {
		t.Fatal("invalid root accepted")
	}
}

func TestWorkspaceInterpreterDeadlineAndNonzeroExit(t *testing.T) {
	_, opts := workspaceFixture(t)
	workspaceWrite(t, opts.Python, "#!/bin/sh\nexec /bin/sleep 5\n", 0755)
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Millisecond)
	defer cancel()
	started := time.Now()
	report, err := InspectWorkspace(ctx, opts)
	if err != nil || report.Ready || workspaceItem(t, report, "python.runtime").Status != "FAIL" {
		t.Fatalf("%+v %v", report, err)
	}
	if time.Since(started) > time.Second {
		t.Fatal("deadline not honored")
	}
	workspaceWrite(t, opts.Python, "#!/bin/sh\nexit 17\n", 0755)
	report, err = InspectWorkspace(context.Background(), opts)
	if err != nil || report.Ready {
		t.Fatalf("%+v %v", report, err)
	}
}
func TestWorkspaceOptionalRealDoesNotClaimBuildVerification(t *testing.T) {
	root, opts := workspaceFixture(t)
	if err := os.Remove(filepath.Join(root, "quant-rs/target/release/xnlh-real")); err != nil {
		t.Fatal(err)
	}
	report, err := InspectWorkspace(context.Background(), opts)
	if err != nil || !report.Ready || report.BuildVerified || workspaceItem(t, report, "artifact.real").Status != "WARN" {
		t.Fatalf("%+v %v", report, err)
	}
}
func TestWorkspaceRequirementNamesNormalizeAndCommentsAreSupported(t *testing.T) {
	root, opts := workspaceFixture(t)
	workspaceWrite(t, filepath.Join(root, "quant/requirements.txt"), "# comment\nPandas==9.9.9 # pinned\npytest_xdist==1.0\n", 0644)
	workspacePython(t, opts.Python, `{"executable":"/fixture/python","version":"3.12.1","distributions":{"pandas":["9.9.9"],"pytest-xdist":["1.0"]}}`)
	report, err := InspectWorkspace(context.Background(), opts)
	if err != nil || !report.Ready {
		t.Fatalf("%+v %v", report, err)
	}
}

func TestWorkspaceVirtualEnvironmentSelectionDoesNotFallBack(t *testing.T) {
	root, opts := workspaceFixture(t)
	opts.Python = ""
	t.Setenv("VIRTUAL_ENV", filepath.Join(root, "missing-venv"))
	report, err := InspectWorkspace(context.Background(), opts)
	if err != nil || report.Ready || workspaceItem(t, report, "python.runtime").Status != "FAIL" {
		t.Fatalf("%+v %v", report, err)
	}
	if !strings.Contains(workspaceItem(t, report, "python.runtime").Path, "missing-venv") {
		t.Fatal(report)
	}
}
