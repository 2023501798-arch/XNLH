package ops

import (
	"bytes"
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/db"
)

type inspectionRunner struct{ output, command string }

func (r *inspectionRunner) RunSSH(command string) (string, error) {
	r.command = command
	return r.output, nil
}
func TestInspectionRemoteDoesNotReadFinancialDatabase(t *testing.T) {
	now := time.Now().UTC().Truncate(time.Second)
	runner := &inspectionRunner{output: buildMockRemoteProbeOutput(true, now.Unix(), "[OK] "+now.Format("2006-01-02 15:04:05"), now)}
	out := captureStdout(func() {
		code, err := runRemoteCheckWithRunner(&config.Config{}, CheckOptions{Strict: true, JSON: true}, runner, now)
		if err != nil || code != 0 {
			t.Fatalf("code=%d err=%v", code, err)
		}
	})
	for _, bad := range []string{"sqlite3", "trading_log.db", "universe.db", ".backup", "sudo"} {
		if strings.Contains(runner.command, bad) {
			t.Errorf("remote probe accesses financial data: %q", bad)
		}
	}
	var report map[string]interface{}
	if err := json.Unmarshal([]byte(out), &report); err != nil {
		t.Fatal(err)
	}
	if report["scope"] != "remote_services_logs" || report["financial_checked"] != false {
		t.Errorf("missing scoped report: %s", out)
	}
	var typed CheckReport
	if err := json.Unmarshal([]byte(out), &typed); err != nil {
		t.Fatal(err)
	}
	for _, it := range typed.Items {
		if it.Category == "DB" || it.Category == "RISK" || it.Category == "GATE" || it.Category == "POOL" {
			t.Errorf("unread financial category reported: %+v", it)
		}
	}
}
func inspectionDB(t *testing.T) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), "approved.backup.db")
	createMockTradingDB(t, path)
	conn, err := sql.Open("sqlite", path)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	now := time.Now().UTC().Add(-time.Minute).Format("2006-01-02 15:04:05")
	if _, err = conn.Exec("UPDATE equity SET ts=?; UPDATE position_snapshots SET ts=?;", now, now); err != nil {
		t.Fatal(err)
	}
	if _, err = conn.Exec("INSERT INTO shadow_state VALUES ('kill_switch_stopped','0'),('kill_switch_reason',''),('consecutive_losses','0'),('peak_equity','805.0'),('day_start_equity','789.64'),('daily_anchor_day','2026-10-27');"); err != nil {
		t.Fatal(err)
	}
	return path
}
func inspectionExec(t *testing.T, path, query string, args ...interface{}) {
	t.Helper()
	conn, err := sql.Open("sqlite", path)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	if _, err = conn.Exec(query, args...); err != nil {
		t.Fatal(err)
	}
}
func TestInspectionLocalRejectsUnknownAndMalformedEvidence(t *testing.T) {
	for _, tc := range []struct{ name, sql string }{
		{"missing_risk", "DELETE FROM shadow_state WHERE key='kill_switch_stopped'"},
		{"invalid_risk", "UPDATE shadow_state SET value='not-a-bool' WHERE key='kill_switch_stopped'"},
		{"missing_table", "DROP TABLE shadow_state"},
		{"bad_equity_time", "UPDATE equity SET ts='broken-time'"},
		{"future_equity", "UPDATE equity SET ts='2099-01-01 00:00:00'"},
		{"negative_equity", "UPDATE equity SET equity=-1"},
		{"invalid_equity", "UPDATE equity SET equity='NaN'"},
		{"empty_snapshots", "DELETE FROM position_snapshots"},
		{"bad_position", "UPDATE position_snapshots SET size='invalid'"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			path := inspectionDB(t)
			inspectionExec(t, path, tc.sql)
			out := captureStdout(func() {
				code, err := runLocalCheck(&config.Config{TradingDBPath: path}, CheckOptions{Strict: true, JSON: true})
				if code == 0 && err == nil {
					t.Error("bad evidence accepted")
				}
			})
			var report CheckReport
			if json.Unmarshal([]byte(out), &report) == nil {
				if report.OverallStatus == "HEALTHY" {
					t.Errorf("false healthy: %s", out)
				}
				if strings.Contains(tc.name, "risk") || tc.name == "missing_table" {
					for _, it := range report.Items {
						if it.Category == "RISK" && it.Level == "OK" {
							t.Errorf("unknown risk shown normal: %+v", it)
						}
					}
				}
			}
		})
	}
}
func TestInspectionDiffRequiresExplicitSnapshotBeforeSSH(t *testing.T) {
	path := inspectionDB(t)
	log := installDoctorSSHStub(t, "printf 'pong\\n'")
	code, err := RunDiff(&config.Config{TradingDBPath: path}, DiffOptions{})
	if code == 0 || err == nil {
		t.Errorf("missing snapshot must fail: %d %v", code, err)
	}
	if calls, e := os.ReadFile(log); !os.IsNotExist(e) {
		t.Errorf("diff attempted SSH without snapshot: %s %v", calls, e)
	}
}
func TestInspectionStatusDoesNotInventNormalRisk(t *testing.T) {
	log := installDoctorSSHStub(t, "printf 'SERVICE:active\\n'")
	runner := &SSHRunner{Host: "fixture.invalid", Port: "9999", KeyPath: "/private/fixture"}
	out := captureStdout(func() { _, _ = queryControlStatus(runner, CheckOptions{Strict: true}) })
	calls, err := os.ReadFile(log)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(calls), "sqlite3") {
		t.Error("status reads remote main database")
	}
	if strings.Contains(out, "NORMAL") || strings.Contains(out, "安全") {
		t.Errorf("unknown risk rendered safe: %s", out)
	}
}

func TestInspectionValidSnapshotsRemainUsableAndReadOnly(t *testing.T) {
	path := inspectionDB(t)
	before, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	cfg := &config.Config{TradingDBPath: path}
	for _, mode := range []string{"check", "status", "diff"} {
		t.Run(mode, func(t *testing.T) {
			out := captureStdout(func() {
				var code int
				var err error
				switch mode {
				case "check":
					code, err = RunCheckWithOptions(cfg, CheckOptions{SnapshotPath: path, Strict: true, JSON: true})
				case "status":
					code, err = RunControl(cfg, ControlOptions{Action: ActionStatus, SnapshotPath: path, JSON: true})
				case "diff":
					code, err = RunDiff(cfg, DiffOptions{SnapshotPath: path, AsJSON: true, Strict: true})
				}
				if code != 0 || err != nil {
					t.Errorf("%s code=%d err=%v", mode, code, err)
				}
			})
			var payload map[string]interface{}
			if err := json.Unmarshal([]byte(out), &payload); err != nil {
				t.Fatal(err, out)
			}
			if mode == "diff" {
				if payload["is_synchronized"] != true || payload["scope"] != "local_snapshot_comparison" {
					t.Errorf("bad diff: %s", out)
				}
			} else if payload["overall_status"] != "HEALTHY" || payload["financial_checked"] != true {
				t.Errorf("bad inspection: %s", out)
			}
		})
	}
	after, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if sha256.Sum256(before) != sha256.Sum256(after) {
		t.Fatal("read-only inspection changed input")
	}
	d, err := db.OpenReadOnly(path)
	if err != nil {
		t.Fatal(err)
	}
	defer d.Close()
	if _, err = d.RawConn().Exec("INSERT INTO shadow_state VALUES ('forbidden','1')"); err == nil {
		t.Fatal("inspection connection is writable")
	}
}

func TestInspectionBrokenInputsNeverFallBackOrConnect(t *testing.T) {
	for _, kind := range []string{"missing", "corrupt", "directory", "blank", "invalid_uri"} {
		t.Run(kind, func(t *testing.T) {
			dir := t.TempDir()
			path := filepath.Join(dir, "missing.db")
			switch kind {
			case "corrupt":
				if err := os.WriteFile(path, []byte("not sqlite"), 0600); err != nil {
					t.Fatal(err)
				}
			case "directory":
				path = dir
			case "blank":
				path = " "
			case "invalid_uri":
				path = "file:ignored?mode=rw"
			}
			cfg := &config.Config{TradingDBPath: inspectionDB(t)}
			out := captureStdout(func() {
				code, err := RunCheckWithOptions(cfg, CheckOptions{SnapshotPath: path, JSON: true})
				if code == 0 {
					t.Errorf("invalid input accepted: %d %v", code, err)
				}
			})
			if strings.Contains(out, "HEALTHY") {
				t.Fatal(out)
			}
			if kind == "missing" {
				if _, err := os.Stat(path); !os.IsNotExist(err) {
					t.Fatal("missing input created")
				}
			}
		})
	}
	path := inspectionDB(t)
	if code, err := RunCheckWithOptions(&config.Config{TradingDBPath: path}, CheckOptions{Remote: true, SnapshotPath: path}); code == 0 || err == nil {
		t.Fatal("mixed scopes accepted")
	}
}
func TestInspectionTrippedAndLegacyRiskAreNotHidden(t *testing.T) {
	for _, kind := range []string{"canonical", "legacy", "bad_legacy", "missing_reason"} {
		t.Run(kind, func(t *testing.T) {
			path := inspectionDB(t)
			switch kind {
			case "canonical":
				inspectionExec(t, path, "UPDATE shadow_state SET value='1' WHERE key='kill_switch_stopped'")
			case "legacy":
				inspectionExec(t, path, "DELETE FROM shadow_state WHERE key='kill_switch_stopped'; INSERT INTO shadow_state VALUES ('breaker_tripped','true')")
			case "bad_legacy":
				inspectionExec(t, path, "INSERT INTO shadow_state VALUES ('breaker_tripped','broken')")
			case "missing_reason":
				inspectionExec(t, path, "UPDATE shadow_state SET value=NULL WHERE key='kill_switch_reason'")
			}
			out := captureStdout(func() {
				code, err := runLocalCheck(&config.Config{TradingDBPath: path}, CheckOptions{Strict: true, JSON: true})
				if code == 0 && err == nil {
					t.Error("unsafe or unreadable risk accepted")
				}
			})
			var report CheckReport
			if err := json.Unmarshal([]byte(out), &report); err != nil {
				t.Fatal(err, out)
			}
			for _, it := range report.Items {
				if it.Name == "风控断路器" && it.Level == "OK" {
					t.Errorf("risk washed out: %+v", it)
				}
			}
		})
	}
}
func TestInspectionDoctorAndDiffShareReadFailures(t *testing.T) {
	for _, query := range []string{
		"DELETE FROM shadow_state WHERE key='kill_switch_stopped'",
		"DROP TABLE signals",
		"UPDATE equity SET ts='bad'",
		"UPDATE position_snapshots SET size='broken'",
	} {
		path := inspectionDB(t)
		inspectionExec(t, path, query)
		failed := false
		for _, it := range doctorDatabaseResults(path, time.Now().UTC()) {
			if it.Status == "FAIL" {
				failed = true
			}
		}
		if !failed {
			t.Errorf("doctor suppressed %s", query)
		}
		cfg := &config.Config{TradingDBPath: inspectionDB(t)}
		out := captureStdout(func() {
			code, err := RunDiff(cfg, DiffOptions{SnapshotPath: path, AsJSON: true})
			if code == 0 || err == nil {
				t.Errorf("diff suppressed %s", query)
			}
		})
		if strings.Contains(out, "true") {
			t.Fatal("failed comparison published success", out)
		}
	}
}
func TestInspectionExplicitFlatAndMixedBadBatch(t *testing.T) {
	path := inspectionDB(t)
	inspectionExec(t, path, "UPDATE equity SET positions=0; UPDATE position_snapshots SET symbol='__FLAT__',size=0,entry_price=0,mark_price=0")
	out := captureStdout(func() {
		code, err := RunCheckWithOptions(&config.Config{TradingDBPath: path}, CheckOptions{JSON: true, Strict: true})
		if code != 0 || err != nil {
			t.Errorf("explicit FLAT rejected: %d %v", code, err)
		}
	})
	if !strings.Contains(out, "HEALTHY") {
		t.Fatal(out)
	}
	inspectionExec(t, path, "INSERT INTO position_snapshots SELECT 'BAD','NaN',1,1,ts FROM position_snapshots")
	captureStdout(func() {
		if code, _ := runLocalCheck(&config.Config{TradingDBPath: path}, CheckOptions{Strict: true}); code == 0 {
			t.Error("mixed bad batch accepted")
		}
	})
}
func TestInspectionActualServiceScriptAndDoctorParsing(t *testing.T) {
	dir := t.TempDir()
	if err := os.WriteFile(filepath.Join(dir, "systemctl"), []byte("#!/bin/sh\nprintf 'active\\n'\n"), 0700); err != nil {
		t.Fatal(err)
	}
	cmd := exec.Command("bash", "-c", ServiceStatusScript)
	cmd.Env = []string{"PATH=" + dir + ":/usr/bin:/bin"}
	out, err := cmd.Output()
	if err != nil {
		t.Fatal(err)
	}
	for _, it := range doctorServiceResults(string(out)) {
		if it.Status != "PASS" {
			t.Fatal(it)
		}
	}
	for _, it := range doctorServiceResults("SVC_REAL:inactive\nSVC_DASH:active\nBREAKER:0") {
		if it.Category == "RISK" {
			t.Fatal("remote financial state invented")
		}
		if it.Name != "xnlh-dashboard" && it.Status == "PASS" {
			t.Fatal("missing/down service marked pass", it)
		}
	}
	if bytes.Contains(out, []byte("NORMAL")) {
		t.Fatal(string(out))
	}
}
func TestInspectionLiteralFilenameCannotChangeReadMode(t *testing.T) {
	original := inspectionDB(t)
	data, err := os.ReadFile(original)
	if err != nil {
		t.Fatal(err)
	}
	literal := filepath.Join(t.TempDir(), "copy?mode=rw&other=1.db")
	if err = os.WriteFile(literal, data, 0600); err != nil {
		t.Fatal(err)
	}
	d, err := db.OpenReadOnly(literal)
	if err != nil {
		t.Fatal(err)
	}
	defer d.Close()
	if _, err = d.RawConn().Exec("CREATE TABLE forbidden(x)"); err == nil {
		t.Fatal("URI filename enabled writes")
	}
}

func TestInspectionRealRemoteWrapperProducesScopedJSON(t *testing.T) {
	now := time.Now().UTC().Truncate(time.Second)
	payload := buildMockRemoteProbeOutput(true, now.Unix(), "[OK] "+now.Format("2006-01-02 15:04:05"), now)
	script := "case \"$*\" in *\"echo pong\"*) printf 'pong\\n';; *) cat <<'PAYLOAD'\n" + payload + "\nPAYLOAD\n;; esac"
	installDoctorSSHStub(t, script)
	out := captureStdout(func() {
		code, err := RunCheckWithOptions(&config.Config{CloudHost: "fixture.invalid", SSHPort: "9999", SSHKeyPath: "/private/fixture"}, CheckOptions{Remote: true, Strict: true, JSON: true})
		if err != nil || code != 0 {
			t.Errorf("real wrapper code=%d err=%v", code, err)
		}
	})
	var report CheckReport
	if err := json.Unmarshal([]byte(out), &report); err != nil {
		t.Fatalf("proxy diagnostics broke JSON: %v %s", err, out)
	}
	if report.Scope != "remote_services_logs" || report.FinancialChecked || report.OverallStatus != "HEALTHY" {
		t.Fatal(out)
	}
}

func TestInspectionUnreadableSLAlertIsNotDropped(t *testing.T) {
	path := inspectionDB(t)
	inspectionExec(t, path, "INSERT INTO shadow_state VALUES ('sl_alert_TEST',NULL)")
	out := captureStdout(func() {
		code, _ := RunCheckWithOptions(&config.Config{TradingDBPath: path}, CheckOptions{JSON: true})
		if code == 0 {
			t.Error("unreadable SL alert was silently discarded")
		}
	})
	if strings.Contains(out, "HEALTHY") {
		t.Fatal(out)
	}
}

func TestInspectionDiffRejectsMissingCoreStateEvenOnBothSides(t *testing.T) {
	for _, key := range []string{"peak_equity", "day_start_equity", "daily_anchor_day", "consecutive_losses"} {
		for _, mode := range []string{"missing", "null"} {
			t.Run(key+"/"+mode, func(t *testing.T) {
				path := inspectionDB(t)
				if mode == "missing" {
					inspectionExec(t, path, "DELETE FROM shadow_state WHERE key=?", key)
				} else {
					inspectionExec(t, path, "UPDATE shadow_state SET value=NULL WHERE key=?", key)
				}
				out := captureStdout(func() {
					code, err := RunDiff(&config.Config{TradingDBPath: path}, DiffOptions{SnapshotPath: path, AsJSON: true})
					if code == 0 || err == nil {
						t.Error("two incomplete inputs must not compare successfully")
					}
				})
				if strings.Contains(out, "is_synchronized") {
					t.Fatal("comparison published for incomplete evidence", out)
				}
			})
		}
	}
}
