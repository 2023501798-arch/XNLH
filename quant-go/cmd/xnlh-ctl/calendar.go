package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"xnlh/ops/pkg/marketclock"
)

func runCalendarCmd(args []string, stdout, stderr io.Writer) int {
	f := flag.NewFlagSet("calendar", flag.ContinueOnError)
	f.SetOutput(stderr)
	file := f.String("file", "", "explicit shared generated calendar file")
	day := f.String("date", "", "market-local trading date YYYY-MM-DD")
	market := f.String("market", "US", "US or KR")
	if err := f.Parse(args); err != nil {
		if err == flag.ErrHelp {
			return 0
		}
		return 2
	}
	if *file == "" || *day == "" || f.NArg() != 0 {
		fmt.Fprintln(stderr, "calendar requires --file and --date; no server/database access")
		return 2
	}
	c, err := marketclock.Load(*file)
	if err != nil {
		fmt.Fprintln(stderr, err)
		return 1
	}
	row, err := c.Lookup(*market, *day)
	if err != nil {
		fmt.Fprintln(stderr, err)
		return 1
	}
	if err = json.NewEncoder(stdout).Encode(map[string]interface{}{"market": *market, "date": *day, "version": c.Version, "calendar_sha256": c.SHA256, "rules_sha256": c.RulesSHA256, "session": row}); err != nil {
		fmt.Fprintln(stderr, err)
		return 1
	}
	return 0
}
