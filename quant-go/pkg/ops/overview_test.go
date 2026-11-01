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

	"xnlh/ops/pkg/config"
)

func overviewFixture(t *testing.T) (OverviewSnapshot, time.Time) {
	t.Helper()
	now := time.Date(2026, 11, 1, 12, 0, 0, 0, time.UTC)
	snap := OverviewSnapshot{SchemaVersion: 1, ObservedAtUTC: now.Format("2006-01-02 15:04:05"), DataRoot: "/fixture/data", Services: map[string]OverviewService{}, Logs: map[string]OverviewLog{}, Samples: map[string]OverviewSample{}, Jobs: OverviewJobs{Status: "ok", Timezone: "UTC", Entries: map[string][]string{"heartbeat": {"*/5 * * * *"}, "selection": {"15 12 * * 2"}}}}
	for _, name := range []string{"xnlh-real", "xnlh-dashboard", "xnlh-market-collector"} {
		snap.Services[name] = OverviewService{Load: "loaded", Active: "active", Sub: "running", PID: 123}
	}
	snap.Logs["heartbeat"] = OverviewLog{Status: "ok", MTime: now.Add(-time.Minute).Unix(), Tail: "[heartbeat] 监控池 (trading): [\"CRWV\", \"GME\"]\n[OK] 2026-11-01 11:59:00"}
	snap.Logs["selection"] = OverviewLog{Status: "ok", MTime: now.Add(-time.Hour).Unix(), Tail: "Universe Engine — 2026-11-01 11:00 UTC\nStep 4.5: Pool Bridge\nDone!\n===="}
	for _, k := range []string{"l2", "trades"} {
		snap.Samples[k] = OverviewSample{Status: "ok", MTime: now.Add(-time.Minute).Unix(), Bytes: 16, Files: 1}
	}
	return snap, now
}
func overviewCheck(t *testing.T, r OverviewReport, id string) OverviewCheck {
	t.Helper()
	for _, v := range r.Checks {
		if v.ID == id {
			return v
		}
	}
	t.Fatal("missing", id)
	return OverviewCheck{}
}
func TestOverviewHealthyScopeAndMissingEvidence(t *testing.T) {
	s, now := overviewFixture(t)
	r, err := EvaluateOverview(s, now)
	if err != nil || r.Overall != "OK" || r.FinancialChecked {
		t.Fatalf("%+v %v", r, err)
	}
	delete(s.Services, "xnlh-dashboard")
	r, err = EvaluateOverview(s, now)
	if err != nil || r.Overall == "OK" || overviewCheck(t, r, "service.xnlh-dashboard").Level != "UNKNOWN" {
		t.Fatalf("%+v %v", r, err)
	}
}
func TestOverviewFailureCannotHideBehindOldSuccess(t *testing.T) {
	s, now := overviewFixture(t)
	v := s.Logs["heartbeat"]
	v.Tail += "\n[heartbeat] 监控池 (trading): [\"CRWV\"]\n[FAIL 1] CRWV: bar stale 160min"
	s.Logs["heartbeat"] = v
	r, err := EvaluateOverview(s, now)
	if err != nil || r.Overall != "CRITICAL" || overviewCheck(t, r, "heartbeat").Level != "CRIT" || overviewCheck(t, r, "candles").Level == "OK" {
		t.Fatalf("%+v %v", r, err)
	}
}
func TestOverviewNoPoolHeaderCannotProveCandles(t *testing.T) {
	s, now := overviewFixture(t)
	v := s.Logs["heartbeat"]
	v.Tail = "[OK] 2026-11-01 11:59:00"
	s.Logs["heartbeat"] = v
	r, _ := EvaluateOverview(s, now)
	if overviewCheck(t, r, "candles").Level != "UNKNOWN" || r.Overall == "OK" {
		t.Fatal(r)
	}
}
func TestOverviewEmptyPoolCannotProveCandles(t *testing.T) {
	s, now := overviewFixture(t)
	v := s.Logs["heartbeat"]
	v.Tail = "[heartbeat] 监控池 (trading): []\n[OK] 2026-11-01 11:59:00"
	s.Logs["heartbeat"] = v
	r, _ := EvaluateOverview(s, now)
	if overviewCheck(t, r, "candles").Level != "UNKNOWN" {
		t.Fatal(r)
	}
}
func TestOverviewSamplingIdleStaleFutureAndEmpty(t *testing.T) {
	for _, tc := range []struct {
		name    string
		seconds int64
		bytes   int64
		want    string
	}{{"fresh", 60, 16, "OK"}, {"stale", 181, 16, "WARN"}, {"future", -1, 16, "CRIT"}, {"empty", 60, 0, "WARN"}} {
		t.Run(tc.name, func(t *testing.T) {
			s, now := overviewFixture(t)
			s.Samples["l2"] = OverviewSample{Status: "ok", MTime: now.Unix() - tc.seconds, Bytes: tc.bytes, Files: 1}
			r, _ := EvaluateOverview(s, now)
			if overviewCheck(t, r, "samples.l2").Level != tc.want {
				t.Fatal(r)
			}
		})
	}
	s, now := overviewFixture(t)
	s.Samples["trades"] = OverviewSample{Status: "ok", MTime: now.Add(-time.Hour).Unix(), Bytes: 16, Files: 1}
	r, _ := EvaluateOverview(s, now)
	if overviewCheck(t, r, "samples.trades").Level != "IDLE" {
		t.Fatal(r)
	}
}
func TestOverviewSelectionBlocksAndCronAreSeparate(t *testing.T) {
	s, now := overviewFixture(t)
	v := s.Logs["selection"]
	v.Tail = "Universe Engine — 2026-11-01 11:00 UTC\n[FATAL] failure https://secret.invalid/token\nDone!"
	s.Logs["selection"] = v
	r, _ := EvaluateOverview(s, now)
	if overviewCheck(t, r, "selection").Level != "CRIT" {
		t.Fatal(r)
	}
	raw, _ := json.Marshal(r)
	if strings.Contains(string(raw), "secret.invalid") {
		t.Fatal("raw error leaked")
	}
	v.Tail += "\nUniverse Engine — 2026-11-01 11:50 UTC\nDone!"
	v.MTime = now.Add(-10 * time.Minute).Unix()
	s.Logs["selection"] = v
	r, _ = EvaluateOverview(s, now)
	if overviewCheck(t, r, "selection").Level != "RECORDED" {
		t.Fatal(r)
	}
	s.Jobs.Entries = map[string][]string{}
	r, _ = EvaluateOverview(s, now)
	if overviewCheck(t, r, "job.heartbeat").Level != "UNKNOWN" || overviewCheck(t, r, "selection").Level != "RECORDED" {
		t.Fatal(r)
	}
	s.Jobs.Entries = map[string][]string{"heartbeat": {"*/5 * * * *"}, "selection": {"15 12 * * 2"}}
	s.Jobs.Timezone = "America/New_York"
	r, _ = EvaluateOverview(s, now)
	if overviewCheck(t, r, "job.selection").Level != "WARN" {
		t.Fatal(r)
	}
}
func TestOverviewCaptureStaleOrFuture(t *testing.T) {
	s, now := overviewFixture(t)
	r, err := EvaluateOverview(s, now.Add(16*time.Minute))
	if err != nil || r.Overall != "ATTENTION" || overviewCheck(t, r, "capture").Level != "WARN" {
		t.Fatalf("%+v %v", r, err)
	}
	s.ObservedAtUTC = now.Add(time.Second).Format("2006-01-02 15:04:05")
	if _, err = EvaluateOverview(s, now); err == nil {
		t.Fatal("future capture accepted")
	}
}
func TestOverviewDecodeRejectsMalformedOrDuplicateJSON(t *testing.T) {
	for _, raw := range []string{`{"schema_version":1,"schema_version":2}`, `{"schema_version":1,"services":{"a":1,"a":2}}`, `{} {}`, strings.Repeat(" ", 262145), `{"schema_version":1,"samples":{"l2":{"mtime":NaN}}}`} {
		if _, err := DecodeOverview([]byte(raw)); err == nil {
			t.Fatal("accepted malformed input")
		}
	}
}
func TestOverviewProbeReadsOnlyFixtureFiles(t *testing.T) {
	python, err := exec.LookPath("python3")
	if err != nil {
		t.Skip("python3 unavailable")
	}
	root := t.TempDir()
	for _, d := range []string{"logs", "market_data/CRWV", "trades/CRWV", "tools"} {
		if err = os.MkdirAll(filepath.Join(root, d), 0755); err != nil {
			t.Fatal(err)
		}
	}
	now := time.Now().UTC().Add(-time.Second)
	for _, f := range []string{"logs/heartbeat.log", "logs/universe.log", "market_data/CRWV/part.jsonl.gz", "trades/CRWV/part.jsonl.gz"} {
		if err = os.WriteFile(filepath.Join(root, f), []byte("fixture"), 0644); err != nil {
			t.Fatal(err)
		}
	}
	if err = os.WriteFile(filepath.Join(root, "logs/heartbeat.log"), []byte("[heartbeat] 监控池 (trading): [\"CRWV\"]\n[OK] "+now.Format("2006-01-02 15:04:05")), 0644); err != nil {
		t.Fatal(err)
	}
	systemctl := `#!/bin/sh
printf '%s
' 'LoadState=loaded' 'ActiveState=active' 'SubState=running' 'MainPID=123'
`
	cron := `#!/bin/sh
printf '%s
' 'CRON_TZ=UTC' '*/5 * * * * /opt/xnlh/bin/xnlh-ops heartbeat' '15 12 * * 2 python -m quant.universe.run_daily'
`
	for name, content := range map[string]string{"systemctl": systemctl, "crontab": cron} {
		if err = os.WriteFile(filepath.Join(root, "tools", name), []byte(content), 0755); err != nil {
			t.Fatal(err)
		}
	}
	t.Setenv("PATH", filepath.Join(root, "tools"))
	t.Setenv("PYTHONPATH", root)
	cmd := exec.Command(python, "-I", "-B", "-S", "-c", overviewProbe, root)
	out, err := cmd.Output()
	if err != nil {
		t.Fatal(err)
	}
	snap, err := DecodeOverview(out)
	if err != nil {
		t.Fatalf("%v %s", err, out)
	}
	if snap.Services["xnlh-real"].Active != "active" || snap.Samples["l2"].Files != 1 || len(snap.Jobs.Entries["selection"]) != 1 {
		t.Fatal(string(out))
	}
	if _, err = os.Stat(filepath.Join(root, "__pycache__")); !os.IsNotExist(err) {
		t.Fatal("probe wrote bytecode")
	}
	if err = os.Remove(filepath.Join(root, "logs/heartbeat.log")); err != nil {
		t.Fatal(err)
	}
	if err = os.Symlink(filepath.Join(root, "logs/universe.log"), filepath.Join(root, "logs/heartbeat.log")); err != nil {
		t.Fatal(err)
	}
	out, err = exec.Command(python, "-I", "-B", "-S", "-c", overviewProbe, root).Output()
	if err != nil {
		t.Fatal(err)
	}
	snap, err = DecodeOverview(out)
	if err != nil || snap.Logs["heartbeat"].Status == "ok" {
		t.Fatal("symlink read", err)
	}
}

type overviewRunner struct {
	out    string
	err    error
	script string
}

func (r *overviewRunner) RunSSHContext(ctx context.Context, s string) (string, error) {
	r.script = s
	return r.out, r.err
}
func TestOverviewRemoteUsesSameProbeAndPropagatesErrors(t *testing.T) {
	s, now := overviewFixture(t)
	raw, _ := json.Marshal(s)
	runner := &overviewRunner{out: string(raw)}
	report, err := collectOverviewWithRunner(context.Background(), "/opt/xnlh/data", runner, now)
	if err != nil || report.Overall != "OK" {
		t.Fatalf("%+v %v", report, err)
	}
	if !strings.Contains(runner.script, "python3 -I -B -S -c") || strings.Contains(runner.script, "sqlite3") {
		t.Fatal("unsafe probe")
	}
	runner.err = context.DeadlineExceeded
	if _, err = collectOverviewWithRunner(context.Background(), "/opt/xnlh/data", runner, now); err == nil {
		t.Fatal("SSH failure hidden")
	}
}

func TestOverviewInlinePoolHeaderAndFutureMetadataCannotPass(t *testing.T) {
	s, now := overviewFixture(t)
	v := s.Logs["heartbeat"]
	v.Tail = "prefix [heartbeat] 监控池 (trading): [\"CRWV\"]\n[OK] 2026-11-01 11:59:00"
	s.Logs["heartbeat"] = v
	r, _ := EvaluateOverview(s, now)
	if overviewCheck(t, r, "candles").Level != "UNKNOWN" {
		t.Fatal(r)
	}
	s, now = overviewFixture(t)
	v = s.Logs["heartbeat"]
	v.MTime = now.Add(time.Second).Unix()
	s.Logs["heartbeat"] = v
	r, _ = EvaluateOverview(s, now)
	if r.Overall != "CRITICAL" {
		t.Fatal(r)
	}
	s, now = overviewFixture(t)
	s.ObservedAtUTC = now.Format("2006-01-02 15:04:05") + ".1"
	if _, err := EvaluateOverview(s, now.Add(time.Second)); err == nil {
		t.Fatal("fractional capture accepted")
	}
}
func TestOverviewUnknownStatusesAndDuplicatePoolRemainUnverified(t *testing.T) {
	s, now := overviewFixture(t)
	v := s.Logs["heartbeat"]
	v.Tail = "[heartbeat] 监控池 (trading): [\"CRWV\",\"CRWV\"]\n[OK] 2026-11-01 11:59:00"
	s.Logs["heartbeat"] = v
	r, _ := EvaluateOverview(s, now)
	if overviewCheck(t, r, "candles").Level != "UNKNOWN" {
		t.Fatal(r)
	}
	s, now = overviewFixture(t)
	v = s.Logs["heartbeat"]
	v.Status = "invented"
	s.Logs["heartbeat"] = v
	r, _ = EvaluateOverview(s, now)
	if r.Overall == "OK" {
		t.Fatal(r)
	}
}

func TestOverviewInvalidRemoteRootDoesNotConnect(t *testing.T) {
	_, err := CollectRemoteOverview(context.Background(), &config.Config{RemoteRoot: "relative-root", CloudHost: "invalid.invalid"})
	if err == nil {
		t.Fatal("invalid remote root accepted")
	}
}

func TestOverviewProbeBoundsCommandOutputAndTimeout(t *testing.T) {
	python, err := exec.LookPath("python3")
	if err != nil {
		t.Skip("python3 unavailable")
	}
	root := t.TempDir()
	tools := filepath.Join(root, "tools")
	if err = os.Mkdir(tools, 0755); err != nil {
		t.Fatal(err)
	}
	script := "#!/bin/sh\nexec " + python + " -I -B -S -c 'import os; os.write(1,b\"x\"*70000)'\n"
	if err = os.WriteFile(filepath.Join(tools, "systemctl"), []byte(script), 0755); err != nil {
		t.Fatal(err)
	}
	if err = os.WriteFile(filepath.Join(tools, "crontab"), []byte("#!/bin/sh\nexec /bin/sleep 2\n"), 0755); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", tools)
	ctx, cancel := context.WithTimeout(context.Background(), 6*time.Second)
	defer cancel()
	out, err := exec.CommandContext(ctx, python, "-I", "-B", "-S", "-c", overviewProbe, root).Output()
	if err != nil {
		t.Fatal(err)
	}
	snapshot, err := DecodeOverview(out)
	if err != nil {
		t.Fatal(err)
	}
	if snapshot.Services["xnlh-real"].Active != "" || snapshot.Jobs.Status != "unavailable" {
		t.Fatal("oversized or timed-out command trusted")
	}
}

func TestOverviewHeartbeatReasonsAreSpecificAndDoNotLeakRawErrors(t *testing.T) {
	s, now := overviewFixture(t)
	v := s.Logs["heartbeat"]
	v.Tail += "\n[FAIL 1] CRWV: bar stale 160min https://secret.invalid/token"
	s.Logs["heartbeat"] = v
	r, err := EvaluateOverview(s, now)
	if err != nil || overviewCheck(t, r, "heartbeat").Detail != "巡检失败：行情K线陈旧" || overviewCheck(t, r, "candles").Level != "CRIT" {
		t.Fatalf("%+v %v", r, err)
	}
	raw, _ := json.Marshal(r)
	if strings.Contains(string(raw), "secret.invalid") {
		t.Fatal("raw log leaked")
	}
}
