package main

import (
	"bytes"
	"encoding/json"
	"testing"
)

func TestCalendarBypassesRuntimeConfiguration(t *testing.T) {
	var out, errOut bytes.Buffer
	code := runApp([]string{"--config", "/missing/config.json", "calendar", "--file", "../../../quant/config/market_calendar.sessions.json", "--date", "2026-11-02"}, &out, &errOut)
	if code != 0 {
		t.Fatalf("%d %s", code, errOut.String())
	}
	var result map[string]interface{}
	if err := json.Unmarshal(out.Bytes(), &result); err != nil {
		t.Fatal(err)
	}
	if result["date"] != "2026-11-02" {
		t.Fatal(result)
	}
	out.Reset()
	errOut.Reset()
	if runApp([]string{"calendar"}, &out, &errOut) == 0 {
		t.Fatal("missing source accepted")
	}
	if runApp([]string{"calendar", "--help"}, &out, &errOut) != 0 {
		t.Fatal("calendar help failed")
	}
}
