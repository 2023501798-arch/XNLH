// Code generated; DO NOT EDIT. Source SHA256: 2723b32349bccc2882bfb13e5bafb447ebb51eaecdb7e3e6daceef4f94fca9ab
package serve

import "encoding/json"

const repositoryProfileJSON = "{\"schema_version\":1,\"valid\":true,\"status\":\"available\",\"configuration_source\":\"repository_profile\",\"runtime_verified\":false,\"definition\":{\"profile_id\":\"live_hl\",\"model_id\":\"dual_mode_1h\",\"model_version\":\"v2.0\",\"clock_policy\":\"fixed_utc\",\"definition_sha256\":\"2723b32349bccc2882bfb13e5bafb447ebb51eaecdb7e3e6daceef4f94fca9ab\",\"production_param_hash\":\"bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85\",\"version\":\"BREAKOUT_V20\",\"factor\":\"dual_mode_1h\",\"factor_display\":\"momentum_breakout\",\"factor_params\":{\"hold_hours\":3,\"wick_threshold\":0.38,\"body_threshold\":0.55,\"enable_sweep\":false},\"risk_params\":{\"fixed_sl\":0.03,\"trailing_sl\":0.015,\"be_threshold\":0.015,\"be_buffer\":0.002,\"take_profit\":0.08,\"max_hold_hours\":3,\"max_positions\":5},\"leverage\":2.0,\"breaker\":{\"max_consecutive_losses\":6,\"cooldown_hours\":12,\"max_drawdown_pct\":10.0,\"max_daily_loss_pct\":5.0}},\"runtime\":{\"status\":\"unverified\",\"asof\":null,\"process_build_id\":null},\"version\":\"BREAKOUT_V20\",\"factor\":\"dual_mode_1h\",\"factor_display\":\"momentum_breakout\",\"factor_params\":{\"hold_hours\":3,\"wick_threshold\":0.38,\"body_threshold\":0.55,\"enable_sweep\":false},\"risk_params\":{\"fixed_sl\":0.03,\"trailing_sl\":0.015,\"be_threshold\":0.015,\"be_buffer\":0.002,\"take_profit\":0.08,\"max_hold_hours\":3,\"max_positions\":5},\"leverage\":2.0,\"breaker\":{\"max_consecutive_losses\":6,\"cooldown_hours\":12,\"max_drawdown_pct\":10.0,\"max_daily_loss_pct\":5.0},\"max_positions\":5,\"symbols\":[],\"exchange\":\"hyperliquid\",\"exchange_badge\":\"Hyperliquid L1\",\"account_address\":\"\"}"

const profileMaxDrawdownPct = 10.0
const profileConsecutiveLosses = 6
const profileDailyLossPct = 5.0

func repositoryEngineConfig(account string) (map[string]interface{}, error) {
	var value map[string]interface{}
	if err := json.Unmarshal([]byte(repositoryProfileJSON), &value); err != nil {
		return nil, err
	}
	value["account_address"] = account
	return value, nil
}
