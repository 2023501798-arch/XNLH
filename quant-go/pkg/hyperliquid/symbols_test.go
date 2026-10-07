package hyperliquid

import (
	"testing"
)

func TestNormalizeSymbol(t *testing.T) {
	cases := []struct {
		input    string
		expected string
	}{
		{"BTC", "BTC"},
		{"btc", "BTC"},
		{"BTC:USDT", "BTC"},
		{"BTCUSDT", "BTC"},
		{"XYZ-AMD", "AMD"},
		{"xyz:AMD", "AMD"},
		{"xyz-bot", "BOT"},
		{"XYZ-SMSN", "SAMSUNG"},
		{"SMSN", "SAMSUNG"},
		{"xyz:SMSN", "SAMSUNG"},
		{"samsung", "SAMSUNG"},
		{"SAMSUNGUSDT", "SAMSUNG"},
		{"XYZ-SKHX", "SKHYNIX"},
		{"skhx", "SKHYNIX"},
		{"xyz:SKHX", "SKHYNIX"},
		{"", ""},
	}

	for _, c := range cases {
		actual := NormalizeSymbol(c.input)
		if actual != c.expected {
			t.Errorf("NormalizeSymbol(%q) = %q, 期望 %q", c.input, actual, c.expected)
		}
	}
}

func TestIsSameAsset(t *testing.T) {
	if !IsSameAsset("XYZ-SMSN", "SAMSUNG") {
		t.Errorf("期望 XYZ-SMSN 与 SAMSUNG 判定为相同资产")
	}
	if !IsSameAsset("xyz:SMSN", "SMSN") {
		t.Errorf("期望 xyz:SMSN 与 SMSN 判定为相同资产")
	}
	if !IsSameAsset("XYZ-AMD", "amd") {
		t.Errorf("期望 XYZ-AMD 与 amd 判定为相同资产")
	}
	if IsSameAsset("AMD", "INTC") {
		t.Errorf("不同标的不得判定为相同资产")
	}
}

func TestToAPICoin(t *testing.T) {
	cases := []struct {
		input    string
		expected string
	}{
		{"BTC", "BTC"},
		{"eth", "ETH"},
		{"SOL", "SOL"},
		{"AMD", "xyz:AMD"},
		{"XYZ-AMD", "xyz:AMD"},
		{"SAMSUNG", "xyz:SMSN"},
		{"SMSN", "xyz:SMSN"},
		{"XYZ-SMSN", "xyz:SMSN"},
		{"SKHYNIX", "xyz:SKHX"},
		{"SKHX", "xyz:SKHX"},
		{"xyz:CUSTOM", "xyz:CUSTOM"},
	}

	for _, c := range cases {
		actual := ToAPICoin(c.input)
		if actual != c.expected {
			t.Errorf("ToAPICoin(%q) = %q, 期望 %q", c.input, actual, c.expected)
		}
	}
}

func TestNormalizeCloid(t *testing.T) {
	cases := []struct {
		input    string
		expected string
	}{
		{"0x1234abcd", "1234abcd"},
		{"1234ABCD", "1234abcd"},
		{"68b9cb97-d0e1-4b3f-8c9e-1a2b3c4d5e6f", "68b9cb97d0e14b3f8c9e1a2b3c4d5e6f"},
		{"0x68B9CB97-D0E1-4B3F-8C9E-1A2B3C4D5E6F", "68b9cb97d0e14b3f8c9e1a2b3c4d5e6f"},
	}

	for _, c := range cases {
		actual := NormalizeCloid(c.input)
		if actual != c.expected {
			t.Errorf("NormalizeCloid(%q) = %q, 期望 %q", c.input, actual, c.expected)
		}
	}
}
