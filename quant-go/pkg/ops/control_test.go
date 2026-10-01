package ops

import (
	"strings"
	"testing"
	"time"

	"xnlh/ops/pkg/config"
)

func TestBuildTripSQL(t *testing.T) {
	now := time.Date(2026, 9, 23, 12, 0, 0, 0, time.UTC)

	// 1. 默认原因
	sqlDefault := BuildTripSQL("", now)
	if !strings.Contains(sqlDefault, "'manual_emergency_trip_by_ops'") {
		t.Errorf("默认原因未填充: %s", sqlDefault)
	}
	if !strings.Contains(sqlDefault, "'2026-09-23T12:00:00Z'") {
		t.Errorf("时间戳未格式化: %s", sqlDefault)
	}
	if !strings.Contains(sqlDefault, "kill_switch_stopped', '1'") {
		t.Errorf("kill_switch_stopped 未置 1: %s", sqlDefault)
	}

	// 2. 自定义原因与 SQL 转义
	sqlCustom := BuildTripSQL("ops didn't like risk", now)
	if !strings.Contains(sqlCustom, "ops didn''t like risk") {
		t.Errorf("单引号转义失败: %s", sqlCustom)
	}
}

func TestBuildUntripSQL(t *testing.T) {
	sql := BuildUntripSQL()
	if !strings.Contains(sql, "kill_switch_stopped', '0'") {
		t.Errorf("kill_switch_stopped 未置 0: %s", sql)
	}
	if strings.Contains(sql, "consecutive_losses") {
		t.Errorf("untrip 不得越权清零 consecutive_losses: %s", sql)
	}
}

func TestRunControl_NoConfirm(t *testing.T) {
	cfg := &config.Config{}

	// halt 缺 confirm 应本地直接拦截返回 1 (不发起实际网络连接)
	codeHalt, err := RunControl(cfg, ControlOptions{Action: ActionHalt, Confirm: false})
	if codeHalt != 1 || err != nil {
		t.Errorf("期望无 confirm 返回 1 且 err=nil, 得到: code=%d, err=%v", codeHalt, err)
	}

	codeTrip, err := RunControl(cfg, ControlOptions{Action: ActionTrip, Confirm: false})
	if codeTrip != 1 || err != nil {
		t.Errorf("期望无 confirm 返回 1 且 err=nil, 得到: code=%d, err=%v", codeTrip, err)
	}

	codeUntrip, err := RunControl(cfg, ControlOptions{Action: ActionUntrip, Confirm: false})
	if codeUntrip != 1 || err != nil {
		t.Errorf("期望无 confirm 返回 1 且 err=nil, 得到: code=%d, err=%v", codeUntrip, err)
	}
}
