package serve

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"
	"xnlh/ops/pkg/config"
)

func TestHandleEngineConfig_DeclarationAndAccountIndependence(t *testing.T) {
	cases := []struct{ name, input, want string }{
		{"empty", "", ""},
		{"zero", "0x0000000000000000000000000000000000000000", ""},
		{"address", "0x1234567890abcdef1234567890abcdef12345678", "0x1234567890abcdef1234567890abcdef12345678"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			handler := BuildHandler(&config.Config{AccountAddress: tc.input}, ServerOptions{NoAuth: true})
			w := httptest.NewRecorder()
			handler.ServeHTTP(w, httptest.NewRequest("GET", "/api/engine_config", nil))
			if w.Code != http.StatusOK {
				t.Fatalf("status %d: %s", w.Code, w.Body.String())
			}
			var got map[string]interface{}
			if err := json.Unmarshal(w.Body.Bytes(), &got); err != nil {
				t.Fatal(err)
			}
			if got["status"] != "available" || got["configuration_source"] != "repository_profile" || got["runtime_verified"] != false {
				t.Fatalf("declaration must not claim running configuration: %+v", got)
			}
			if got["account_address"] != tc.want {
				t.Fatalf("account: %v", got["account_address"])
			}
			if got["schema_version"] != float64(1) {
				t.Fatalf("schema: %v", got)
			}
			definition := got["definition"].(map[string]interface{})
			if definition["profile_id"] != "live_hl" || definition["clock_policy"] != "fixed_utc" ||
				definition["production_param_hash"] != "bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85" {
				t.Fatalf("identity: %+v", definition)
			}
			runtime := got["runtime"].(map[string]interface{})
			if runtime["status"] != "unverified" || runtime["asof"] != nil || runtime["process_build_id"] != nil {
				t.Fatalf("invented observation: %+v", runtime)
			}
			for _, key := range []string{"version", "factor", "factor_display", "factor_params", "risk_params", "leverage", "breaker"} {
				a, _ := json.Marshal(got[key])
				b, _ := json.Marshal(definition[key])
				if string(a) != string(b) {
					t.Fatalf("legacy projection differs: %s", key)
				}
			}
			if got["leverage"] != 2.0 || got["max_positions"] != float64(5) {
				t.Fatal("frozen allocation changed")
			}
			if len(got["symbols"].([]interface{})) != 0 {
				t.Fatal("invented running pool")
			}
		})
	}
}

func TestRepositoryEngineConfigDoesNotShareMutableResponses(t *testing.T) {
	a, err := repositoryEngineConfig("")
	if err != nil {
		t.Fatal(err)
	}
	a["risk_params"].(map[string]interface{})["fixed_sl"] = 99.0
	b, err := repositoryEngineConfig("")
	if err != nil {
		t.Fatal(err)
	}
	if b["risk_params"].(map[string]interface{})["fixed_sl"] != .03 {
		t.Fatal("response mutation leaked")
	}
}
