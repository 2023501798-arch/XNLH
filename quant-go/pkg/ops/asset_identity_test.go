package ops

import (
	"bytes"
	"context"
	"crypto/sha256"
	"database/sql"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"xnlh/ops/pkg/config"
	"xnlh/ops/pkg/hyperliquid"
	"xnlh/ops/pkg/output"
)

// Use the exported entry, its real read-only DB reader and injected account facts.
func TestU2ReconcileKeepsSameTickerOnDistinctDEXs(t *testing.T) {
	for _, dex := range []string{"flx", "para", "mkts", "io"} {
		t.Run(dex, func(t *testing.T) {
			root := t.TempDir()
			file := filepath.Join(root, "trading_log.db")
			createMockTradingDB(t, file)
			qualified := strings.ToUpper(dex) + ":CRWV"
			con, err := sql.Open("sqlite", file)
			if err != nil {
				t.Fatal(err)
			}
			if _, err = con.Exec("DELETE FROM position_snapshots"); err != nil {
				t.Fatal(err)
			}
			_, err = con.Exec("INSERT INTO position_snapshots VALUES ('CRWV',1,100,100,'2026-10-28 12:00:00'), (?,2,200,200,'2026-10-28 12:00:00')", qualified)
			if err != nil {
				t.Fatal(err)
			}
			if err = con.Close(); err != nil {
				t.Fatal(err)
			}
			before, err := os.ReadFile(file)
			if err != nil {
				t.Fatal(err)
			}
			for _, reverse := range []bool{false, true} {
				positions := []hyperliquid.OnchainPosition{{Symbol: "CRWV", DEX: "xyz", Size: 1, EntryPx: 100}, {Symbol: "CRWV", DEX: dex, Size: 2, EntryPx: 200}}
				if reverse {
					positions[0], positions[1] = positions[1], positions[0]
				}
				var out, errs bytes.Buffer
				report, err := RunReconcileWithReader(context.Background(), &config.Config{TradingDBPath: file, AccountAddress: "0xABC"}, output.NewPrinter(&out, &errs, output.FormatJSON, true, false, false), fixedAccountSummary{value: &hyperliquid.AccountSummary{AccountValue: 789.64, Positions: positions}})
				if err != nil {
					t.Fatal(err)
				}
				got := map[string]ReconcileStatus{}
				for _, item := range report.Items {
					if item.Category == "POSITION" {
						got[item.Symbol] = item.Status
					}
				}
				if len(got) != 2 || got["CRWV"] != StatusMatch || got[qualified] != StatusMatch {
					t.Fatalf("cross-DEX records collapsed or matched incorrectly: %+v", got)
				}
			}
			after, err := os.ReadFile(file)
			if err != nil {
				t.Fatal(err)
			}
			if sha256.Sum256(before) != sha256.Sum256(after) {
				t.Fatal("read-only reconcile changed private DB")
			}
		})
	}
}

func TestU2ReconcileRejectsAmbiguousIdentities(t *testing.T) {
	for _, kind := range []string{"duplicate_remote", "contradictory_remote", "duplicate_local", "contradictory_order"} {
		t.Run(kind, func(t *testing.T) {
			root := t.TempDir()
			file := filepath.Join(root, "trading_log.db")
			createMockTradingDB(t, file)
			summary := &hyperliquid.AccountSummary{AccountValue: 789.64}
			switch kind {
			case "duplicate_remote":
				summary.Positions = []hyperliquid.OnchainPosition{{Symbol: "CRWV", DEX: "xyz", Size: 1}, {Symbol: "xyz:CRWV", DEX: "xyz", Size: 1}}
			case "contradictory_remote":
				summary.Positions = []hyperliquid.OnchainPosition{{Symbol: "para:CRWV", DEX: "xyz", Size: 1}}
			case "duplicate_local":
				d, err := sql.Open("sqlite", file)
				if err != nil {
					t.Fatal(err)
				}
				_, err = d.Exec("DELETE FROM position_snapshots; INSERT INTO position_snapshots VALUES ('CRWV',1,100,100,'2026-10-28 12:00:00'); INSERT INTO position_snapshots VALUES ('XYZ-CRWV',1,100,100,'2026-10-28 12:00:00')")
				if err != nil {
					t.Fatal(err)
				}
				if err = d.Close(); err != nil {
					t.Fatal(err)
				}
			case "contradictory_order":
				summary.OpenOrders = []hyperliquid.TriggerOrder{{Symbol: "xyz:CRWV", DEX: "io", OID: 10}}
			}
			var out, errs bytes.Buffer
			_, err := RunReconcileWithReader(context.Background(), &config.Config{TradingDBPath: file, AccountAddress: "0xABC"}, output.NewPrinter(&out, &errs, output.FormatJSON, true, false, false), fixedAccountSummary{value: summary})
			if err == nil || out.Len() != 0 {
				t.Fatalf("ambiguous identity produced a report: kind=%s err=%v report=%s", kind, err, out.String())
			}
		})
	}
}

func TestU2ProtectionCannotBorrowAnotherDEXOrder(t *testing.T) {
	for _, dex := range []string{"para", "mkts", "io"} {
		pos := hyperliquid.OnchainPosition{Symbol: "CRWV", DEX: "xyz", Size: 1}
		order := hyperliquid.TriggerOrder{Symbol: "CRWV", DEX: dex, Size: 1, TriggerPx: 95, Side: "SELL", TriggerCondition: "below 95", IsReduceOnly: true}
		if ok, _ := isQualifyingStopLoss(pos, order); ok {
			t.Fatalf("borrowed %s protection for xyz position", dex)
		}
	}
}
