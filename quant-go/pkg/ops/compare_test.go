package ops

import (
	"testing"

	"xnlh/ops/pkg/db"
)

func TestNormalizeSymbol(t *testing.T) {
	cases := []struct {
		input    string
		expected string
	}{
		{"ARM", "ARM"},
		{"XYZ-ARM", "ARM"},
		{"ARMUSDT", "ARM"},
		{"XYZ-NBISUSDT", "NBIS"},
		{"XYZ-KORU:USDT", "KORU"},
		{"  sndk  ", "SNDK"},
		{"binance:BTCUSDT", "BINANCE:BTCUSDT"},
	}

	for _, c := range cases {
		got := NormalizeSymbol(c.input)
		if got != c.expected {
			t.Errorf("NormalizeSymbol(%q) = %q, expected %q", c.input, got, c.expected)
		}
	}
}

func TestParseDirection(t *testing.T) {
	cases := []struct {
		input    string
		expected int
	}{
		{"LONG", 1},
		{"long", 1},
		{"1", 1},
		{"+1", 1},
		{"BUY", 1},
		{"SHORT", -1},
		{"short", -1},
		{"-1", -1},
		{"SELL", -1},
		{"UNKNOWN", 0},
		{"", 0},
	}

	for _, c := range cases {
		got := ParseDirection(c.input)
		if got != c.expected {
			t.Errorf("ParseDirection(%q) = %d, expected %d", c.input, got, c.expected)
		}
	}
}

func TestMatchTrades_PerfectMatch(t *testing.T) {
	live := []db.TradeRecord{
		{
			TradeID:    "T_ARM",
			Symbol:     "ARM",
			Direction:  "SHORT",
			EntryTime:  "2026-09-24 16:00:00",
			ExitTime:   "2026-09-24 16:44:16",
			EntryPrice: 307.82,
			ExitPrice:  317.06,
			PnL:        -9.57,
			PnLPct:     -0.0302,
			ExitType:   "exchange_sl",
		},
	}

	bt := []BacktestTrade{
		{
			Symbol:      "ARM",
			Direction:   -1,
			EntryTime:   "2026-09-24T16:00:00Z",
			ExitTime:    "2026-09-24T17:00:00Z",
			EntryPrice:  307.80,
			ExitPrice:   317.62,
			GrossPnLPct: -0.0318,
			NetPnLPct:   -0.0319,
			ExitReason:  "fixed_sl",
			BarsHeld:    1,
		},
	}

	comps, failures := MatchTrades(live, bt, 120.0, 0.02)
	if len(failures) != 0 {
		t.Fatalf("预期完美对齐，得到 failures: %v", failures)
	}
	if len(comps) != 1 {
		t.Fatalf("预期 1 笔比对记录，得到 %d", len(comps))
	}
	if comps[0].Status != MatchStatusOK {
		t.Errorf("预期状态为 MATCH, 得到 %s", comps[0].Status)
	}
	if comps[0].TimeDiffSec != 0 {
		t.Errorf("预期时差为 0s, 得到 %.1fs", comps[0].TimeDiffSec)
	}
}

func TestMatchTrades_PriceDrift(t *testing.T) {
	live := []db.TradeRecord{
		{
			TradeID:    "T_DRIFT",
			Symbol:     "ARM",
			Direction:  "SHORT",
			EntryTime:  "2026-09-24 16:00:00",
			ExitTime:   "2026-09-24 16:44:16",
			EntryPrice: 307.82,
			ExitPrice:  350.00, // 剧烈偏离
			PnL:        -20.0,
			PnLPct:     -0.10,
		},
	}

	bt := []BacktestTrade{
		{
			Symbol:     "ARM",
			Direction:  -1,
			EntryTime:  "2026-09-24T16:00:00Z",
			ExitTime:   "2026-09-24T17:00:00Z",
			EntryPrice: 307.80,
			ExitPrice:  317.62,
			NetPnLPct:  -0.0319,
		},
	}

	comps, failures := MatchTrades(live, bt, 120.0, 0.02)
	if len(failures) == 0 {
		t.Fatal("预期价格漂移产生 failure，但未报错")
	}
	if len(comps) != 1 || comps[0].Status != MatchStatusPriceDrift {
		t.Errorf("预期状态 PRICE_DRIFT, 得到 %+v", comps)
	}
}

func TestMatchTrades_TimeDrift(t *testing.T) {
	live := []db.TradeRecord{
		{
			TradeID:    "T_LATE",
			Symbol:     "ARM",
			Direction:  "SHORT",
			EntryTime:  "2026-09-24 16:10:00", // 延迟 10 分钟 (超 120s 容差)
			ExitTime:   "2026-09-24 17:00:00",
			EntryPrice: 307.80,
			ExitPrice:  317.60,
		},
	}

	bt := []BacktestTrade{
		{
			Symbol:     "ARM",
			Direction:  -1,
			EntryTime:  "2026-09-24T16:00:00Z",
			ExitTime:   "2026-09-24T17:00:00Z",
			EntryPrice: 307.80,
			ExitPrice:  317.60,
		},
	}

	comps, failures := MatchTrades(live, bt, 120.0, 0.02)
	if len(failures) == 0 {
		t.Fatal("预期超时产生 failure，但未报错")
	}
	if len(comps) != 1 || comps[0].Status != MatchStatusUnmatched {
		t.Errorf("预期超时未匹配 UNMATCHED, 得到 %+v", comps)
	}
}

func TestMatchTrades_BijectiveNoDoubleCount(t *testing.T) {
	// 2 笔实盘单，但回测只有 1 笔
	live := []db.TradeRecord{
		{
			TradeID:    "T1",
			Symbol:     "NBIS",
			Direction:  "LONG",
			EntryTime:  "2026-09-24 17:00:00",
			ExitTime:   "2026-09-24 20:00:00",
			EntryPrice: 247.70,
			ExitPrice:  243.53,
		},
		{
			TradeID:    "T2",
			Symbol:     "NBIS",
			Direction:  "LONG",
			EntryTime:  "2026-09-24 17:00:10",
			ExitTime:   "2026-09-24 20:00:00",
			EntryPrice: 247.70,
			ExitPrice:  243.53,
		},
	}

	bt := []BacktestTrade{
		{
			Symbol:     "NBIS",
			Direction:  1,
			EntryTime:  "2026-09-24T17:00:00Z",
			ExitTime:   "2026-09-24T20:00:00Z",
			EntryPrice: 247.73,
			ExitPrice:  243.12,
		},
	}

	comps, failures := MatchTrades(live, bt, 120.0, 0.02)
	if len(failures) == 0 {
		t.Fatal("第 2 笔应当因回测单已被消耗而无法匹配报错")
	}
	if comps[0].Status != MatchStatusOK {
		t.Errorf("T1 应成功匹配, 得到 %s", comps[0].Status)
	}
	if comps[1].Status != MatchStatusUnmatched {
		t.Errorf("T2 应判定为 UNMATCHED, 得到 %s", comps[1].Status)
	}
}

func TestMatchTrades_Empty(t *testing.T) {
	_, f1 := MatchTrades(nil, []BacktestTrade{{}}, 120, 0.02)
	if len(f1) == 0 {
		t.Error("空实盘应报错")
	}

	_, f2 := MatchTrades([]db.TradeRecord{{}}, nil, 120, 0.02)
	if len(f2) == 0 {
		t.Error("空回测应报错")
	}
}
