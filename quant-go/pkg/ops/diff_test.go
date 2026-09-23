package ops

import (
	"testing"

	"xnlh/ops/pkg/db"
)

func TestParseRemoteSnapshot(t *testing.T) {
	raw := `
---TABLES---
trades:15
equity:100
position_snapshots:50
signals:80
event_log:200
shadow_state:12

---EQUITY---
2026-09-23 12:00:00|799.09|799.09|1

---BREAKER---
1|daily_loss_limit_hit

---POSITIONS---
KORU|-10.0
NBIS|5.0

---SHADOW---
peak_equity|805.50
day_start_equity|795.00
daily_anchor_day|2026-09-23
consecutive_losses|0
alloc_BTC|0.25
`

	snap, err := ParseRemoteSnapshot(raw)
	if err != nil {
		t.Fatalf("ParseRemoteSnapshot 失败: %v", err)
	}

	// 1. Tables
	if snap.TableCounts["trades"] != 15 || snap.TableCounts["equity"] != 100 {
		t.Errorf("TableCounts 解析异常: %+v", snap.TableCounts)
	}

	// 2. Equity
	if snap.LatestEquity == nil || snap.LatestEquity.Equity != 799.09 || snap.LatestEquity.Timestamp != "2026-09-23 12:00:00" {
		t.Errorf("LatestEquity 解析异常: %+v", snap.LatestEquity)
	}

	// 3. Breaker
	if !snap.BreakerStopped || snap.BreakerReason != "daily_loss_limit_hit" {
		t.Errorf("Breaker 解析异常: stopped=%v, reason=%s", snap.BreakerStopped, snap.BreakerReason)
	}

	// 4. Positions
	if len(snap.Positions) != 2 || snap.Positions["KORU"] != -10.0 || snap.Positions["NBIS"] != 5.0 {
		t.Errorf("Positions 解析异常: %+v", snap.Positions)
	}

	// 5. Shadow
	if snap.ShadowKeys["peak_equity"] != "805.50" || snap.ShadowKeys["alloc_BTC"] != "0.25" {
		t.Errorf("ShadowKeys 解析异常: %+v", snap.ShadowKeys)
	}
}

func TestComputeDiff_Synchronized(t *testing.T) {
	local := DBDataSnapshot{
		TableCounts: map[string]int64{
			"trades": 10, "equity": 50, "position_snapshots": 20,
			"signals": 15, "event_log": 30, "shadow_state": 5,
		},
		LatestEquity: &db.EquityRecord{
			Timestamp: "2026-09-23 12:00:00",
			Equity:    799.09,
		},
		BreakerStopped: false,
		Positions: map[string]float64{
			"ARM": 2.5,
		},
		ShadowKeys: map[string]string{
			"peak_equity": "800.0",
		},
	}

	remote := local // 完全一致

	report := ComputeDiff(local, remote)
	if !report.IsSynchronized {
		t.Error("完全相同的数据应该判定为 IsSynchronized=true")
	}
	if report.EquityDiff.EquityDelta != 0 || report.EquityDiff.LagMinutes != 0 {
		t.Errorf("EquityDiff 异常: %+v", report.EquityDiff)
	}
	if !report.BreakerDiff.Match {
		t.Error("BreakerDiff 应该匹配")
	}
	if len(report.PositionDiffs) != 1 || !report.PositionDiffs[0].Match {
		t.Errorf("PositionDiffs 异常: %+v", report.PositionDiffs)
	}
}

func TestComputeDiff_DriftedAndLagged(t *testing.T) {
	local := DBDataSnapshot{
		TableCounts: map[string]int64{
			"trades": 10, "equity": 50, "position_snapshots": 20,
			"signals": 15, "event_log": 30, "shadow_state": 5,
		},
		LatestEquity: &db.EquityRecord{
			Timestamp: "2026-09-23 10:00:00",
			Equity:    780.00,
		},
		BreakerStopped: false,
		Positions: map[string]float64{
			"ARM": 2.5,
		},
		ShadowKeys: map[string]string{
			"peak_equity": "790.0",
		},
	}

	remote := DBDataSnapshot{
		TableCounts: map[string]int64{
			"trades": 12, "equity": 55, "position_snapshots": 25, // 云端更多
			"signals": 15, "event_log": 30, "shadow_state": 5,
		},
		LatestEquity: &db.EquityRecord{
			Timestamp: "2026-09-23 12:00:00", // 云端更新 (相差 120 分钟)
			Equity:    799.09,
		},
		BreakerStopped: true, // 云端熔断了
		BreakerReason:  "manual_trip",
		Positions: map[string]float64{
			"ARM":  2.5,
			"KORU": -5.0, // 云端有多出来的持仓
		},
		ShadowKeys: map[string]string{
			"peak_equity": "800.0", // 漂移
		},
	}

	report := ComputeDiff(local, remote)
	if report.IsSynchronized {
		t.Error("存在差异的数据应该判定为 IsSynchronized=false")
	}

	// 检查滞后时间
	if report.EquityDiff.LagMinutes != 120.0 {
		t.Errorf("期望 LagMinutes 为 120.0, 得到 %f", report.EquityDiff.LagMinutes)
	}

	// 检查断路器
	if report.BreakerDiff.Match {
		t.Error("两端断路器状态不同，应该 match=false")
	}

	// 检查 trades 差值
	for _, td := range report.TableDiffs {
		if td.Table == "trades" && td.Delta != -2 {
			t.Errorf("trades Delta 应该为 -2, 得到 %d", td.Delta)
		}
	}

	// 检查持仓差异
	foundKoru := false
	for _, pd := range report.PositionDiffs {
		if pd.Symbol == "KORU" {
			foundKoru = true
			if pd.Match || pd.LocalSize != 0 || pd.RemoteSize != -5.0 {
				t.Errorf("KORU 持仓差分不符预期: %+v", pd)
			}
		}
	}
	if !foundKoru {
		t.Error("未能在 PositionDiffs 中找到 KORU")
	}
}
