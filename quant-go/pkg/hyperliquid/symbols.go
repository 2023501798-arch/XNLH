package hyperliquid

import (
	"strings"
)

// CrossExchangeAliases is a compatibility view derived from the shared rules.
// Identity comparisons use immutable generated rules, not this exported map.
var CrossExchangeAliases = func() map[string]string {
	result := map[string]string{}
	for _, rule := range assetAliasRules {
		for _, alias := range rule.Aliases {
			result[alias] = rule.Canonical
		}
		result[assetLegacyPrefix+rule.Native] = rule.Canonical
		result[strings.ToUpper(assetDefaultDEX)+":"+rule.Native] = rule.Canonical
	}
	return result
}()

func NormalizeSymbol(sym string) string { return canonicalSymbol(sym) }

// IsSameAsset compares instruments, not just ticker labels.
func IsSameAsset(a, b string) bool {
	left, err := ResolveInstrument(a, nil)
	if err != nil {
		return false
	}
	right, err := ResolveInstrument(b, nil)
	return err == nil && left == right
}

// ToAPICoin 将内部标的转换为 Hyperliquid 交易所 Info/Exchange API 期望的 coin 字段
// 规则对齐 Rust hl-client/src/client.rs 中的 resolve_hl_api_coin:
//   - SAMSUNG / SMSN / XYZ-SMSN -> "xyz:SMSN"
//   - SKHYNIX / SKHX / XYZ-SKHX -> "xyz:SKHX"
//   - BTC, ETH, SOL 等主网主流币保持裸名
//   - 其余股票 Perp (含 XYZ- 前缀或裸名) 统一加 "xyz:" 前缀
func ToAPICoin(sym string) string {
	trimmed := strings.TrimSpace(sym)
	upper := strings.ToUpper(trimmed)
	if native, ok := forwardAlias(upper); ok {
		return assetDefaultDEX + ":" + native
	}
	if strings.HasPrefix(upper, "XYZ-") {
		tail := strings.TrimPrefix(upper, "XYZ-")
		return "xyz:" + tail
	}
	if strings.Contains(trimmed, ":") {
		return trimmed
	}
	if mainRoute(upper) {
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
