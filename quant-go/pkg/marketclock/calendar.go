// Package marketclock reads the shared generated calendar without network or database access.
package marketclock

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"time"
)

type Session struct {
	TradingDay      *bool   `json:"trading_day"`
	Reason          string  `json:"reason"`
	OpenUTC         *string `json:"open_utc"`
	CloseUTC        *string `json:"close_utc"`
	RegularCloseUTC *string `json:"regular_close_utc"`
}
type Calendar struct {
	Schema      int                           `json:"schema"`
	Version     string                        `json:"version"`
	Start       string                        `json:"start"`
	End         string                        `json:"end"`
	RulesSHA256 string                        `json:"rules_sha256"`
	Days        map[string]map[string]Session `json:"days"`
	SHA256      string                        `json:"-"`
}

func Load(path string) (*Calendar, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	if len(data) > 4*1024*1024 {
		return nil, fmt.Errorf("calendar too large")
	}
	var c Calendar
	if err = json.Unmarshal(data, &c); err != nil {
		return nil, err
	}
	a, e1 := time.Parse("2006-01-02", c.Start)
	b, e2 := time.Parse("2006-01-02", c.End)
	if c.Schema != 1 || c.Version == "" || len(c.RulesSHA256) != 64 || e1 != nil || e2 != nil || a.After(b) {
		return nil, fmt.Errorf("invalid calendar metadata")
	}
	sum := sha256.Sum256(data)
	c.SHA256 = hex.EncodeToString(sum[:])
	return &c, nil
}
func (c *Calendar) Lookup(market, day string) (Session, error) {
	var empty Session
	if _, err := time.Parse("2006-01-02", day); err != nil {
		return empty, err
	}
	if day < c.Start || day > c.End {
		return empty, fmt.Errorf("calendar date outside coverage")
	}
	row, ok := c.Days[market][day]
	if !ok || row.TradingDay == nil || row.Reason == "" {
		return empty, fmt.Errorf("unknown market or missing calendar day")
	}
	if *row.TradingDay {
		if row.OpenUTC == nil || row.CloseUTC == nil || row.RegularCloseUTC == nil {
			return empty, fmt.Errorf("missing session fields")
		}
		a, e1 := time.Parse("2006-01-02 15:04:05", *row.OpenUTC)
		b, e2 := time.Parse("2006-01-02 15:04:05", *row.CloseUTC)
		c, e3 := time.Parse("2006-01-02 15:04:05", *row.RegularCloseUTC)
		if e1 != nil || e2 != nil || e3 != nil || !a.Before(b) || b.After(c) || a.Format("2006-01-02") != day || b.Format("2006-01-02") != day || c.Format("2006-01-02") != day {
			return empty, fmt.Errorf("invalid session interval")
		}
	} else if row.OpenUTC != nil || row.CloseUTC != nil || row.RegularCloseUTC != nil {
		return empty, fmt.Errorf("closed day carries session")
	}
	return row, nil
}
