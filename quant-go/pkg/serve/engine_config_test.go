package serve

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"xnlh/ops/pkg/config"
)

func TestHandleEngineConfig_UnknownStatusAndAccountIndependence(t *testing.T) {
	cases := []struct {
		name            string
		inputAccount    string
		expectedAccount string
	}{
		{
			name:            "empty_account",
			inputAccount:    "",
			expectedAccount: "",
		},
		{
			name:            "zero_address_account_filtered",
			inputAccount:    "0x0000000000000000000000000000000000000000",
			expectedAccount: "",
		},
		{
			name:            "valid_account_preserved_independently",
			inputAccount:    "0x1234567890abcdef1234567890abcdef12345678",
			expectedAccount: "0x1234567890abcdef1234567890abcdef12345678",
		},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			cfg := &config.Config{
				AccountAddress: tc.inputAccount,
			}
			handler := BuildHandler(cfg, ServerOptions{NoAuth: true})

			req := httptest.NewRequest("GET", "/api/engine_config", nil)
			rec := httptest.NewRecorder()
			handler.ServeHTTP(rec, req)

			if rec.Code != http.StatusOK {
				t.Fatalf("GET /api/engine_config expected 200, got %d", rec.Code)
			}

			var res map[string]interface{}
			if err := json.Unmarshal(rec.Body.Bytes(), &res); err != nil {
				t.Fatalf("Unmarshal failed: %v", err)
			}

			// 1. 验证 status 与 status_reason
			if status, ok := res["status"].(string); !ok || status != "unknown" {
				t.Errorf("status expected 'unknown', got %v", res["status"])
			}
			if reason, ok := res["status_reason"].(string); !ok || reason != "no_trusted_runtime_config_source" {
				t.Errorf("status_reason expected 'no_trusted_runtime_config_source', got %v", res["status_reason"])
			}

			// 2. 验证 account_address 独立性
			if acc, ok := res["account_address"].(string); !ok || acc != tc.expectedAccount {
				t.Errorf("account_address expected %q, got %q", tc.expectedAccount, res["account_address"])
			}

			// 3. 验证未提供伪造版本、旧池或硬编码参数
			if ver, ok := res["version"].(string); !ok || ver != "" {
				t.Errorf("version expected empty string, got %v", res["version"])
			}
			if symbols, ok := res["symbols"].([]interface{}); !ok || len(symbols) != 0 {
				t.Errorf("symbols expected empty slice, got %v", res["symbols"])
			}
			if res["factor_params"] != nil {
				t.Errorf("factor_params expected nil, got %v", res["factor_params"])
			}
			if res["risk_params"] != nil {
				t.Errorf("risk_params expected nil, got %v", res["risk_params"])
			}
			if res["leverage"] != nil {
				t.Errorf("leverage expected nil, got %v", res["leverage"])
			}
			if res["max_positions"] != nil {
				t.Errorf("max_positions expected nil, got %v", res["max_positions"])
			}
		})
	}
}
