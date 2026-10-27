package main

import (
	"bytes"
	"os"
	"path/filepath"
	"testing"
)

func TestInspectionCLIRejectsInvalidSnapshotBeforeNetwork(t *testing.T) {
	dir := t.TempDir()
	log := filepath.Join(dir, "ssh-called")
	t.Setenv("XNLH_INSPECTION_SSH_LOG", log)
	if err := os.WriteFile(filepath.Join(dir, "ssh"), []byte("#!/bin/sh\necho called >> \"$XNLH_INSPECTION_SSH_LOG\"\nexit 99\n"), 0700); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", dir+":"+os.Getenv("PATH"))
	for _, args := range [][]string{
		{"check", "--snapshot", ""}, {"status", "--snapshot", ""}, {"doctor", "--snapshot", ""},
		{"check", "--remote", "--snapshot", filepath.Join(dir, "missing.db")},
		{"status", "--snapshot", filepath.Join(dir, "missing.db")},
		{"diff"}, {"diff", "--snapshot", filepath.Join(dir, "missing.db")},
		{"status", "--bad-flag"}, {"doctor", "--bad-flag"},
	} {
		var out, errout bytes.Buffer
		if code := runApp(args, &out, &errout); code == 0 {
			t.Errorf("accepted %v: %s %s", args, &out, &errout)
		}
	}
	if calls, err := os.ReadFile(log); !os.IsNotExist(err) {
		t.Errorf("invalid CLI invoked SSH: %s %v", calls, err)
	}
}
