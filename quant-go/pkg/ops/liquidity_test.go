package ops

import (
	"math"
	"testing"

	"xnlh/ops/pkg/hyperliquid"
)

func TestTopNotional(t *testing.T) {
	levels := []hyperliquid.L2Level{
		{Px: 100.0, Sz: 2.0}, // 200
		{Px: 99.0, Sz: 3.0},  // 297
		{Px: 98.0, Sz: 5.0},  // 490
		{Px: 97.0, Sz: 10.0}, // 970
	}

	totalTop2 := topNotional(levels, 2)
	if math.Abs(totalTop2-497.0) > 1e-6 {
		t.Errorf("前 2 档名义价值期望 497.0，实际得到: %f", totalTop2)
	}

	totalAll := topNotional(levels, 10)
	expectedAll := 200.0 + 297.0 + 490.0 + 970.0
	if math.Abs(totalAll-expectedAll) > 1e-6 {
		t.Errorf("全部档位名义价值期望 %f，实际得到: %f", expectedAll, totalAll)
	}
}

func TestEstimateSlippage(t *testing.T) {
	// 卖单：
	// 档1: 100.0, sz: 5.0 (名义价值 500)
	// 档2: 102.0, sz: 10.0 (名义价值 1020)
	asks := []hyperliquid.L2Level{
		{Px: 100.0, Sz: 5.0},
		{Px: 102.0, Sz: 10.0},
	}
	bestAsk := 100.0

	// 1. 吃 500 USD: 刚好在档1全部成交，均价 100.0，滑点应为 0%
	slip, ok := estimateSlippage(asks, bestAsk, 500.0)
	if !ok || math.Abs(slip) > 1e-6 {
		t.Errorf("吃 500 USD 期望滑点 0.0%%，实际得到 ok=%v, slip=%f", ok, slip)
	}

	// 2. 吃 1010 USD:
	// 档1 吃 500 USD (qty=5.0)
	// 档2 吃 510 USD (qty=510 / 102.0 = 5.0)
	// 总 qty = 10.0, 总 cost = 1010, VWAP = 101.0
	// 滑点 = (101.0 - 100.0) / 100.0 * 100% = 1.0%
	slip2, ok2 := estimateSlippage(asks, bestAsk, 1010.0)
	if !ok2 || math.Abs(slip2-1.0) > 1e-4 {
		t.Errorf("吃 1010 USD 期望滑点 1.0%%，实际得到 ok=%v, slip=%f", ok2, slip2)
	}

	// 3. 吃 2000 USD: 总深度仅 1520 USD，吃不满，应该返回 false
	_, ok3 := estimateSlippage(asks, bestAsk, 2000.0)
	if ok3 {
		t.Errorf("超出订单簿深度的吃单期望返回 false，实际返回了 true")
	}
}

func TestResolveCoin(t *testing.T) {
	metaMap := map[string]string{
		"ARM":  "xyz:ARM",
		"NBIS": "xyz:NBIS",
	}

	if coin := resolveCoin("BTC", metaMap); coin != "BTC" {
		t.Errorf("BTC 解析期望 BTC，得到: %s", coin)
	}

	if coin := resolveCoin("SAMSUNG", metaMap); coin != "xyz:SMSN" {
		t.Errorf("SAMSUNG 别名解析期望 xyz:SMSN，得到: %s", coin)
	}

	if coin := resolveCoin("ARM", metaMap); coin != "xyz:ARM" {
		t.Errorf("ARM 解析期望 xyz:ARM，得到: %s", coin)
	}

	if coin := resolveCoin("xyz:ORCL", metaMap); coin != "xyz:ORCL" {
		t.Errorf("带前缀标的解析期望原样返回，得到: %s", coin)
	}
}
