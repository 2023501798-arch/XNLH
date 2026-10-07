package hyperliquid

import (
	"strings"
)

// CrossExchangeAliases 跨交易所标的代码别名映射 (对齐 Python quant/hl/symbols.py 与 Rust hl-client)
var CrossExchangeAliases = map[string]string{
	"SMSN":        "SAMSUNG",
	"XYZ-SMSN":    "SAMSUNG",
	"XYZ:SMSN":    "SAMSUNG",
	"SAMSUNGUSDT": "SAMSUNG",
	"SMSNUSDT":    "SAMSUNG",
	"SKHX":        "SKHYNIX",
	"XYZ-SKHX":    "SKHYNIX",
	"XYZ:SKHX":    "SKHYNIX",
	"SKHYNIXUSDT": "SKHYNIX",
}

// NormalizeSymbol 将任意外部/内部标的代码归一化为规范资产名称
// 规则:
//  1. 大写化与去空格
//  2. 剥离 :USDT 或 USDT 后缀
//  3. 剥离 DEX 命名空间前缀 (如 "xyz:", "flx:", "io:")
//  4. 剥离 HIP-2 "XYZ-" 前缀
//  5. 应用权威别名映射 (如 SMSN -> SAMSUNG, SKHX -> SKHYNIX)
func NormalizeSymbol(sym string) string {
	s := strings.ToUpper(strings.TrimSpace(sym))
	if s == "" {
		return ""
	}

	// 优先检查完全匹配的权威别名
	if canonical, ok := CrossExchangeAliases[s]; ok {
		return canonical
	}

	s = strings.TrimSuffix(s, ":USDT")
	s = strings.TrimSuffix(s, "USDT")

	if idx := strings.LastIndex(s, ":"); idx >= 0 {
		s = s[idx+1:]
	}

	s = strings.TrimPrefix(s, "XYZ-")
	s = strings.TrimSuffix(s, "USDT")

	if canonical, ok := CrossExchangeAliases[s]; ok {
		return canonical
	}

	return s
}

// IsSameAsset 判定两个标的代号是否代表同一种底层资产
func IsSameAsset(symA, symB string) bool {
	return NormalizeSymbol(symA) == NormalizeSymbol(symB)
}

// ToAPICoin 将内部标的转换为 Hyperliquid 交易所 Info/Exchange API 期望的 coin 字段
// 规则对齐 Rust hl-client/src/client.rs 中的 resolve_hl_api_coin:
//  - SAMSUNG / SMSN / XYZ-SMSN -> "xyz:SMSN"
//  - SKHYNIX / SKHX / XYZ-SKHX -> "xyz:SKHX"
//  - BTC, ETH, SOL 等主网主流币保持裸名
//  - 其余股票 Perp (含 XYZ- 前缀或裸名) 统一加 "xyz:" 前缀
func ToAPICoin(sym string) string {
	trimmed := strings.TrimSpace(sym)
	upper := strings.ToUpper(trimmed)
	if upper == "SAMSUNG" || upper == "SMSN" || upper == "XYZ-SMSN" {
		return "xyz:SMSN"
	}
	if upper == "SKHYNIX" || upper == "SKHX" || upper == "XYZ-SKHX" {
		return "xyz:SKHX"
	}
	if strings.HasPrefix(upper, "XYZ-") {
		tail := strings.TrimPrefix(upper, "XYZ-")
		return "xyz:" + tail
	}
	if strings.Contains(trimmed, ":") {
		return trimmed
	}
	if upper == "BTC" || upper == "ETH" || upper == "SOL" {
		return upper
	}
	return "xyz:" + upper
}

// NormalizeCloid 将任意格式的 ClientOrderId 归一化为纯 32 位十六进制字符串
// 去除 "0x" 前缀、破折号并转小写，消除对账中格式不一致导致的虚假不匹配
func NormalizeCloid(cloid string) string {
	c := strings.ToLower(strings.TrimSpace(cloid))
	c = strings.TrimPrefix(c, "0x")
	c = strings.ReplaceAll(c, "-", "")
	return c
}
