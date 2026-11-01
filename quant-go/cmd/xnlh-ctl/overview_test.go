package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestOverviewCLIHelpAndModes(t *testing.T) {
	for _, args := range [][]string{{"overview"}, {"overview", "--remote", "--input", "x"}, {"overview", "--input", ""}, {"overview", "--remote", "--at", "2026-11-01 12:00:00"}, {"overview", "--bad"}} {
		var out, e bytes.Buffer
		if runApp(args, &out, &e) != 2 {
			t.Fatal(args, out.String(), e.String())
		}
	}
	var out, e bytes.Buffer
	if runApp([]string{"overview", "--help"}, &out, &e) != 0 {
		t.Fatal(e.String())
	}
}
func TestOverviewCLIInputBypassesAccountConfiguration(t *testing.T) {
	p := filepath.Join(t.TempDir(), "snapshot.json")
	raw := `{"schema_version":1,"observed_at_utc":"2026-11-01 12:00:00","data_root":"/fixture/data"}`
	if err := os.WriteFile(p, []byte(raw), 0644); err != nil {
		t.Fatal(err)
	}
	var out, e bytes.Buffer
	code := runApp([]string{"--config", "/invalid/account-config", "overview", "--input", p, "--at", "2026-11-01 12:00:00", "--json"}, &out, &e)
	if code != 1 {
		t.Fatalf("%d %s %s", code, out.String(), e.String())
	}
	var report map[string]any
	if err := json.Unmarshal(out.Bytes(), &report); err != nil || report["financial_checked"] != false || report["origin"] != "offline_input" {
		t.Fatalf("%v %s", err, out.String())
	}
}

func TestOverviewCLITextAndInvalidCaptureInputs(t *testing.T) {
	root := t.TempDir()
	file := filepath.Join(root, "capture.json")
	raw := `{"schema_version":1,"observed_at_utc":"2026-11-01 12:00:00","data_root":"/fixture/data"}`
	if err := os.WriteFile(file, []byte(raw), 0644); err != nil {
		t.Fatal(err)
	}
	var out, e bytes.Buffer
	if code := runApp([]string{"overview", "--input", file, "--at", "2026-11-01 12:00:00", "--verbose"}, &out, &e); code != 1 {
		t.Fatalf("%d %s", code, e.String())
	}
	if !bytes.Contains(out.Bytes(), []byte("离线输入")) || !bytes.Contains(out.Bytes(), []byte("来源")) {
		t.Fatal(out.String())
	}
	for _, input := range []string{root, filepath.Join(root, "missing.json")} {
		out.Reset()
		e.Reset()
		if code := runApp([]string{"overview", "--input", input}, &out, &e); code != 1 {
			t.Fatal(code)
		}
	}
	out.Reset()
	e.Reset()
	if code := runApp([]string{"overview", "--input", file, "--at", "2026-11-01 12:00:00.1"}, &out, &e); code != 2 {
		t.Fatal(code)
	}
}
