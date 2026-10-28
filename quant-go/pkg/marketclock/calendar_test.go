package marketclock

import (
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestGeneratedCalendar(t *testing.T) {
	c, err := Load("../../../quant/config/market_calendar.sessions.json")
	if err != nil {
		t.Fatal(err)
	}
	start, _ := time.Parse("2006-01-02", c.Start)
	end, _ := time.Parse("2006-01-02", c.End)
	for _, market := range []string{"US", "KR"} {
		for day := start; !day.After(end); day = day.AddDate(0, 0, 1) {
			if _, err := c.Lookup(market, day.Format("2006-01-02")); err != nil {
				t.Fatal(err)
			}
		}
	}
	if _, err := c.Lookup("US", "2028-01-01"); err == nil {
		t.Fatal("unsupported year accepted")
	}
	if _, err := c.Lookup("bad", "2026-11-02"); err == nil {
		t.Fatal("unsupported market accepted")
	}
	row, _ := c.Lookup("US", "2026-11-02")
	if *row.OpenUTC != "2026-11-02 14:30:00" {
		t.Fatal(row)
	}
	row, _ = c.Lookup("US", "2026-11-27")
	if *row.CloseUTC != "2026-11-27 18:00:00" {
		t.Fatal(row)
	}
	row, _ = c.Lookup("US", "2026-11-26")
	if *row.TradingDay {
		t.Fatal(row)
	}
}
func TestBadCalendar(t *testing.T) {
	p := filepath.Join(t.TempDir(), "bad.json")
	for _, data := range []string{"", "{}", "not json"} {
		if err := os.WriteFile(p, []byte(data), 0600); err != nil {
			t.Fatal(err)
		}
		if _, err := Load(p); err == nil {
			t.Fatal("bad input accepted")
		}
	}
}
