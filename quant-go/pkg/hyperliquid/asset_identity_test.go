package hyperliquid

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"testing"
)

func TestU2SharedNormalizationCases(t *testing.T) {
	raw, err := os.ReadFile("../../../contracts/asset-identity.cases.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases struct {
		Schema        int
		Normalization []struct{ Input, Canonical string }
	}
	if err = json.Unmarshal(raw, &cases); err != nil {
		t.Fatal(err)
	}
	if cases.Schema != 1 || len(cases.Normalization) < 25 {
		t.Fatal("missing conformance cases")
	}
	for _, c := range cases.Normalization {
		if got := NormalizeSymbol(c.Input); got != c.Canonical {
			t.Errorf("%q => %q, want %q", c.Input, got, c.Canonical)
		}
	}
	source, err := os.ReadFile("../../../contracts/asset-identity.rules.json")
	if err != nil {
		t.Fatal(err)
	}
	sum := sha256.Sum256(source)
	if hex.EncodeToString(sum[:]) != assetIdentityRulesSHA256 {
		t.Fatal("generated identity table does not match rule source")
	}
}

func TestU2InstrumentIsolationAndSourceScope(t *testing.T) {
	keys := map[InstrumentID]bool{}
	for _, dex := range []string{"xyz", "para", "mkts", "io", "future-dex"} {
		id, err := ResolveInstrument("CRWV", &dex)
		if err != nil {
			t.Fatal(err)
		}
		if keys[id] {
			t.Fatal("different DEX instruments collapsed")
		}
		keys[id] = true
		if id.Venue != "hyperliquid" || id.DEX != dex || id.Native != "CRWV" {
			t.Fatalf("incorrect identity: %+v", id)
		}
		if IsSameAsset("xyz:CRWV", dex+":CRWV") != (dex == "xyz") {
			t.Fatalf("cross-DEX comparison failed for %s", dex)
		}
	}
	if !IsSameAsset("XYZ-SMSN", "SAMSUNG") || IsSameAsset("xyz:SMSN", "para:SMSN") || IsSameAsset("xyz:BTC", "BTC") || IsSameAsset("", "") {
		t.Fatal("instrument alias or empty comparison violated")
	}
	dex := "para"
	for _, input := range []string{"xyz:CRWV", "XYZ-CRWV", "io:CRWV"} {
		if _, err := ResolveInstrument(input, &dex); err == nil {
			t.Fatalf("conflicting symbol/source accepted: %s", input)
		}
	}
	for _, input := range []string{"", ":CRWV", "para:", "para:io:CRWV", "para:CR WV"} {
		if _, err := ResolveInstrument(input, nil); err == nil {
			t.Fatalf("malformed identity accepted: %q", input)
		}
	}
	for _, input := range []string{"para:SMSN", "io:SMSN", "mkts:SMSN"} {
		for _, candidate := range SymbolCandidates(input) {
			if candidate == "SMSN" || candidate == "SAMSUNG" || candidate == "XYZ-SMSN" {
				t.Fatalf("cross-DEX alias candidate leaked: %s -> %s", input, candidate)
			}
		}
	}
}

func TestU2HTTPReaderPreservesNativeDEXContext(t *testing.T) {
	for _, dex := range []string{"xyz", "para", "mkts", "io"} {
		t.Run(dex, func(t *testing.T) {
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				var request map[string]interface{}
				if err := json.NewDecoder(r.Body).Decode(&request); err != nil {
					t.Error(err)
				}
				if request["dex"] != dex {
					t.Errorf("missing source scope: %+v", request)
				}
				if request["type"] == "clearinghouseState" {
					_, _ = w.Write([]byte(`{"assetPositions":[{"position":{"coin":"CRWV","szi":"1","entryPx":"100","unrealizedPnl":"0","liquidationPx":"50","leverage":{"type":"cross","value":2}}}]}`))
				} else {
					_, _ = w.Write([]byte(`[{"coin":"CRWV","oid":10,"cloid":"test","triggerCondition":"Stop Loss Price <= 95","triggerPx":"95","sz":"1","side":"A","reduceOnly":true,"orderType":"Stop Market"}]`))
				}
			}))
			defer server.Close()
			client := NewClientWithBaseURL(server.Client(), server.URL)
			positions, err := client.fetchPositionsForDEX(context.Background(), "0xABC", dex)
			if err != nil {
				t.Fatal(err)
			}
			orders, err := client.fetchOrdersForDEX(context.Background(), "0xABC", dex)
			if err != nil {
				t.Fatal(err)
			}
			expected := "CRWV"
			if dex != "xyz" {
				expected = NormalizeSymbol(dex + ":CRWV")
			}
			if len(positions) != 1 || positions[0].Symbol != expected || len(orders) != 1 || orders[0].Symbol != expected {
				t.Fatalf("source context lost: %+v %+v", positions, orders)
			}
		})
	}
}

func TestU2HTTPReaderRejectsContradictoryWireDEX(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write([]byte(`{"assetPositions":[{"position":{"coin":"xyz:CRWV","szi":"1"}}]}`))
	}))
	defer server.Close()
	client := NewClientWithBaseURL(server.Client(), server.URL)
	if _, err := client.fetchPositionsForDEX(context.Background(), "0xABC", "io"); err == nil {
		t.Fatal("wire/source contradiction accepted")
	}
}

func TestU2LiteralWireNamesKeepPrefixAndQuoteSuffix(t *testing.T) {
	for _, dex := range []string{"xyz", "para", "mkts", "io"} {
		for _, native := range []string{"XYZ-TSLA", "TUSDT"} {
			id, err := resolveWireInstrument(native, dex)
			if err != nil || id.Native != native || id.DEX != dex {
				t.Fatalf("wire native mutated: %q/%q => %+v %v", dex, native, id, err)
			}
			again, err := ResolveInstrument(id.Symbol(), &dex)
			if err != nil || again != id {
				t.Fatalf("instrument label lost identity: %+v -> %+v %v", id, again, err)
			}
		}
	}
}

func TestU2ExistingForwardRoutesMatchCapturedBaseline(t *testing.T) {
	raw, err := os.ReadFile("../../../contracts/asset-identity.cases.json")
	if err != nil {
		t.Fatal(err)
	}
	var payload struct {
		Forward []struct {
			Input string
			Go    string
		} `json:"forward_compatibility"`
	}
	if err = json.Unmarshal(raw, &payload); err != nil {
		t.Fatal(err)
	}
	if len(payload.Forward) != 23 {
		t.Fatal("forward compatibility baseline incomplete")
	}
	for _, item := range payload.Forward {
		if got := ToAPICoin(item.Input); got != item.Go {
			t.Errorf("forward route %q = %q, prior=%q", item.Input, got, item.Go)
		}
	}
}
