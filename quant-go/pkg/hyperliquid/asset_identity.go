package hyperliquid

import (
	"fmt"
	"strings"
	"unicode"
)

// InstrumentID is the comparison key. Display labels alone cannot identify a DEX contract.
type InstrumentID struct {
	Venue  string
	DEX    string
	Native string
}

func mainRoute(s string) bool {
	for _, coin := range assetMainRouteSymbols {
		if s == coin {
			return true
		}
	}
	return false
}

func aliasPair(s string) (canonical, native string, ok bool) {
	for _, rule := range assetAliasRules {
		for _, alias := range rule.Aliases {
			if s == alias {
				return rule.Canonical, rule.Native, true
			}
		}
	}
	return "", "", false
}

func forwardAlias(s string) (string, bool) {
	for _, rule := range assetAliasRules {
		if s == rule.Canonical || s == rule.Native || s == assetLegacyPrefix+rule.Native {
			return rule.Native, true
		}
	}
	return "", false
}

func canonicalNative(s string) string {
	if canonical, _, ok := aliasPair(s); ok {
		return canonical
	}
	return s
}

func needsXYZNamespace(s string) bool {
	return mainRoute(s) || strings.HasPrefix(s, assetLegacyPrefix) || strings.HasSuffix(s, assetQuoteSuffix)
}

func canonicalSymbol(sym string) string {
	s := strings.ToUpper(strings.TrimSpace(sym))
	if s == "" {
		return ""
	}
	if head, tail, ok := strings.Cut(s, ":"); ok {
		if tail == assetQuoteSuffix && (mainRoute(head) || strings.HasPrefix(head, assetLegacyPrefix)) {
			return canonicalSymbol(head)
		}
		if head != strings.ToUpper(assetDefaultDEX) || strings.Contains(tail, ":") {
			return s
		}
		clean := canonicalNative(tail)
		if needsXYZNamespace(clean) {
			return strings.ToUpper(assetDefaultDEX) + ":" + clean
		}
		return clean
	}
	clean := canonicalNative(strings.TrimSuffix(strings.TrimPrefix(s, assetLegacyPrefix), assetQuoteSuffix))
	if strings.HasPrefix(s, assetLegacyPrefix) && needsXYZNamespace(clean) {
		return strings.ToUpper(assetDefaultDEX) + ":" + clean
	}
	return clean
}

// ResolveInstrument resolves legacy names; a non-nil sourceDEX is authoritative,
// including "" for the main DEX. Explicit wire/source contradictions are errors.
func ResolveInstrument(symbol string, sourceDEX *string) (InstrumentID, error) {
	s := strings.ToUpper(strings.TrimSpace(symbol))
	if s == "" {
		return InstrumentID{}, fmt.Errorf("empty instrument symbol")
	}
	native, dex := s, ""
	explicit, quoted, legacy := false, false, false
	if head, tail, ok := strings.Cut(s, ":"); ok {
		if head == "" || tail == "" {
			return InstrumentID{}, fmt.Errorf("empty instrument namespace/native in %q", symbol)
		}
		if tail == assetQuoteSuffix && (mainRoute(head) || strings.HasPrefix(head, assetLegacyPrefix)) {
			native = strings.TrimPrefix(head, assetLegacyPrefix)
			dex = assetMainDEX
			quoted = true
			if strings.HasPrefix(head, assetLegacyPrefix) {
				dex = assetDefaultDEX
			}
		} else {
			dex = strings.ToLower(head)
			native = tail
			explicit = true
		}
	} else if strings.HasPrefix(s, assetLegacyPrefix) {
		native = strings.TrimPrefix(s, assetLegacyPrefix)
		dex = assetDefaultDEX
		explicit = true
		legacy = true
	}
	if sourceDEX != nil {
		supplied := strings.ToLower(strings.TrimSpace(*sourceDEX))
		if supplied == "" {
			supplied = assetMainDEX
		}
		if (explicit || quoted) && dex != supplied {
			return InstrumentID{}, fmt.Errorf("symbol %q conflicts with source DEX %q", symbol, *sourceDEX)
		}
		dex = supplied
	}
	if dex == "" {
		plain := strings.TrimSuffix(native, assetQuoteSuffix)
		dex = assetDefaultDEX
		if mainRoute(plain) {
			dex = assetMainDEX
		}
	}
	// A wire/source native ticker is literal. Quote compatibility applies only to
	// legacy caller names, never by deleting substrings from exchange native IDs.
	if (sourceDEX == nil && !explicit) || legacy || quoted {
		native = strings.TrimSuffix(native, assetQuoteSuffix)
	}
	if dex == assetDefaultDEX {
		if _, name, ok := aliasPair(native); ok {
			native = name
		}
	}
	if native == "" || strings.ContainsAny(native, ":/") || strings.ContainsAny(dex, ":/") {
		return InstrumentID{}, fmt.Errorf("invalid instrument symbol %q / DEX %q", symbol, dex)
	}
	for _, v := range dex + native {
		if unicode.IsSpace(v) || unicode.IsControl(v) {
			return InstrumentID{}, fmt.Errorf("invalid instrument whitespace in %q", symbol)
		}
	}
	return InstrumentID{Venue: "hyperliquid", DEX: dex, Native: native}, nil
}

func (id InstrumentID) Symbol() string {
	if id.DEX == assetDefaultDEX {
		clean := canonicalNative(id.Native)
		if needsXYZNamespace(clean) {
			return strings.ToUpper(id.DEX) + ":" + id.Native
		}
		return clean
	}
	if id.DEX == assetMainDEX && mainRoute(id.Native) {
		return id.Native
	}
	return strings.ToUpper(id.DEX) + ":" + id.Native
}

// LedgerSymbols never adds bare/xyz aliases to a different DEX.
func (id InstrumentID) LedgerSymbols() []string {
	list := []string{id.Symbol()}
	if id.DEX == assetDefaultDEX && !needsXYZNamespace(id.Native) {
		list = append(list, id.Native, assetLegacyPrefix+id.Native, assetLegacyPrefix+id.Symbol(), assetDefaultDEX+":"+id.Native)
	}
	seen := map[string]bool{}
	result := []string{}
	for _, s := range list {
		if !seen[s] {
			seen[s] = true
			result = append(result, s)
		}
	}
	return result
}

func SymbolCandidates(symbol string) []string {
	id, err := ResolveInstrument(symbol, nil)
	if err != nil {
		return []string{symbol}
	}
	list := []string{symbol}
	for _, s := range id.LedgerSymbols() {
		if s != symbol {
			list = append(list, s)
		}
	}
	return list
}

// Exchange responses provide native names in an already-known DEX. Add that
// scope before interpreting legacy caller spellings such as XYZ-* or *USDT.
func resolveWireInstrument(coin, dex string) (InstrumentID, error) {
	if !strings.Contains(coin, ":") {
		namespace := dex
		if namespace == "" {
			namespace = assetMainDEX
		}
		coin = namespace + ":" + coin
	}
	return ResolveInstrument(coin, &dex)
}
