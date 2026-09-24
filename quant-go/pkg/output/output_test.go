package output

import (
	"bytes"
	"strings"
	"testing"
	"time"
)

func TestParseFormat(t *testing.T) {
	tests := []struct {
		in   string
		want Format
	}{
		{"json", FormatJSON},
		{"JSON", FormatJSON},
		{"compact", FormatCompact},
		{"raw", FormatRaw},
		{"table", FormatTable},
		{"", FormatTable},
		{"unknown", FormatTable},
	}
	for _, tc := range tests {
		got := ParseFormat(tc.in)
		if got != tc.want {
			t.Errorf("ParseFormat(%q) = %v, want %v", tc.in, got, tc.want)
		}
	}
}

func TestPrinter_StatusTag(t *testing.T) {
	var out, err bytes.Buffer
	pColor := NewPrinter(&out, &err, FormatTable, false, false, false)
	tagColor := pColor.PrintStatusTag(StatusOK)
	if !strings.Contains(tagColor, "\033[32m") {
		t.Errorf("expected ANSI green in colored tag, got %q", tagColor)
	}

	pNoColor := NewPrinter(&out, &err, FormatTable, true, false, false)
	tagNoColor := pNoColor.PrintStatusTag(StatusOK)
	if tagNoColor != "[OK]" {
		t.Errorf("expected '[OK]', got %q", tagNoColor)
	}
}

func TestPrinter_PrintJSON(t *testing.T) {
	var out, err bytes.Buffer
	p := NewPrinter(&out, &err, FormatJSON, true, false, false)

	data := map[string]string{"foo": "bar"}
	if errJSON := p.PrintJSON(data); errJSON != nil {
		t.Fatalf("PrintJSON error: %v", errJSON)
	}

	outStr := out.String()
	if !strings.Contains(outStr, `"foo": "bar"`) {
		t.Errorf("expected json key 'foo', got %s", outStr)
	}
}

func TestPrinter_QuietAndVerbose(t *testing.T) {
	var out, err bytes.Buffer
	pQuiet := NewPrinter(&out, &err, FormatTable, true, true, false)
	pQuiet.PrintInfo("hello info")
	pQuiet.PrintDiag("hello diag")
	if out.Len() != 0 || err.Len() != 0 {
		t.Errorf("expected empty output in quiet mode, got out=%q, err=%q", out.String(), err.String())
	}

	out.Reset()
	err.Reset()
	pVerbose := NewPrinter(&out, &err, FormatTable, true, false, true)
	pVerbose.PrintVerbose("debug trace\n")
	if !strings.Contains(err.String(), "[verbose] debug trace") {
		t.Errorf("expected verbose log in stderr, got %q", err.String())
	}
}

func TestFormatDurationAndAge(t *testing.T) {
	if got := FormatDuration(500 * time.Microsecond); got != "500µs" {
		t.Errorf("FormatDuration microsecond error: %s", got)
	}
	if got := FormatDuration(250 * time.Millisecond); got != "250ms" {
		t.Errorf("FormatDuration millisecond error: %s", got)
	}
	if got := FormatDuration(5 * time.Second); got != "5.0s" {
		t.Errorf("FormatDuration second error: %s", got)
	}
	if got := FormatDuration(3 * time.Minute); got != "3.0m" {
		t.Errorf("FormatDuration minute error: %s", got)
	}

	past := time.Now().Add(-10 * time.Second)
	age := FormatAge(past)
	if !strings.HasSuffix(age, "前") {
		t.Errorf("FormatAge error: %s", age)
	}
}
