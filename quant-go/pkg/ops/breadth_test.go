package ops

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestFormatBreadthDashboard(t *testing.T) {
	// 1. 测试正常放行状态 (OFF)
	reason := "市场健康"
	pNormal := &BreadthGatePayload{
		AsOf:       "2026-09-24 06:00:00",
		Day:        "2026-09-24",
		NElig:      70,
		BNow:       0.6286,
		BRef7d:     0.8143,
		DropPP:     -18.6,
		NewTrigger: false,
		State:      "OFF",
		NeedsHuman: false,
		Reason:     &reason,
	}

	outNormal := FormatBreadthDashboard(pNormal, "测试数据库")
	if !strings.Contains(outNormal, "【OFF】") {
		t.Errorf("期望包含 【OFF】，得到:\n%s", outNormal)
	}
	if !strings.Contains(outNormal, "62.9%") {
		t.Errorf("期望包含 62.9%%，得到:\n%s", outNormal)
	}
	if !strings.Contains(outNormal, "81.4%") {
		t.Errorf("期望包含 81.4%%，得到:\n%s", outNormal)
	}
	if !strings.Contains(outNormal, "-18.6pp") {
		t.Errorf("期望包含 -18.6pp，得到:\n%s", outNormal)
	}

	// 2. 测试急坠拦截状态 (ON)
	pTriggered := &BreadthGatePayload{
		AsOf:       "2026-09-10 06:00:00",
		Day:        "2026-09-10",
		NElig:      52,
		BNow:       0.5000,
		BRef7d:     0.6730,
		DropPP:     -17.3,
		NewTrigger: true,
		State:      "ON",
		NeedsHuman: false,
	}

	outTriggered := FormatBreadthDashboard(pTriggered, "云端生产机")
	if !strings.Contains(outTriggered, "【ON】") {
		t.Errorf("期望包含 【ON】，得到:\n%s", outTriggered)
	}
	if !strings.Contains(outTriggered, "50.0%") {
		t.Errorf("期望包含 50.0%%，得到:\n%s", outTriggered)
	}

	// 3. JSON 互转验证
	raw := `{"asof":"2026-09-24 06:00:00","day":"2026-09-24","n_elig":70,"b_now":0.6286,"b_ref_7d":0.8143,"drop_pp":-18.6,"new_trigger":false,"state":"OFF","cycle":null,"needs_human":false,"reason":null}`
	var parsed BreadthGatePayload
	if err := json.Unmarshal([]byte(raw), &parsed); err != nil {
		t.Fatalf("JSON 解析失败: %v", err)
	}
	if parsed.State != "OFF" || parsed.NElig != 70 {
		t.Errorf("字段解析不匹配: state=%s, n_elig=%d", parsed.State, parsed.NElig)
	}
}
