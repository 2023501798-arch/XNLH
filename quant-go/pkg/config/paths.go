package config

import (
	"bufio"
	"os"
	"path/filepath"
	"strings"
)

// Config 保存外测运维环境配置
type Config struct {
	AccountAddress string
	DataDir        string
	TradingDBPath  string
	AlphaOSDBPath  string
	ProjectRoot    string
}

// LoadConfig 自动解析配置与路径
func LoadConfig() (*Config, error) {
	projectRoot := resolveProjectRoot()
	dataDir := resolveDataDir()
	tradingDB := filepath.Join(dataDir, "trading_log.db")
	alphaOSDB := filepath.Join(dataDir, "alpha_os.db")

	if _, err := os.Stat(tradingDB); err != nil {
		cand := filepath.Join(filepath.Dir(dataDir), "quant", "data", "trading_log.db")
		if _, errCand := os.Stat(cand); errCand == nil {
			tradingDB = cand
		}
	}

	address := resolveAccountAddress()

	return &Config{
		AccountAddress: strings.TrimSpace(address),
		DataDir:        dataDir,
		TradingDBPath:  tradingDB,
		AlphaOSDBPath:  alphaOSDB,
		ProjectRoot:    projectRoot,
	}, nil
}

func resolveAccountAddress() string {
	keys := []string{
		"HL_MASTER_ADDRESS",
		"HL_ACCOUNT_ADDRESS",
		"HL_WALLET_ADDRESS",
		"WALLET_ADDRESS",
	}
	for _, k := range keys {
		if val := strings.TrimSpace(os.Getenv(k)); val != "" {
			return val
		}
	}

	envPaths := []string{
		".env",
		"../.env",
		"/opt/xnlh/.env",
		"/mnt/d/XNLH/.env",
		"D:\\XNLH\\.env",
	}
	for _, p := range envPaths {
		for _, k := range keys {
			if val := strings.TrimSpace(readEnvKey(p, k)); val != "" {
				return val
			}
		}
	}
	return ""
}

func resolveDataDir() string {
	if dir := os.Getenv("XNLH_DATA_DIR"); dir != "" {
		return dir
	}
	if stat, err := os.Stat("/opt/xnlh/data"); err == nil && stat.IsDir() {
		return "/opt/xnlh/data"
	}
	candidates := []string{
		"/mnt/d/XNLH/data",
		"D:\\XNLH\\data",
		"./data",
		"../data",
	}
	for _, c := range candidates {
		if stat, err := os.Stat(c); err == nil && stat.IsDir() {
			return c
		}
	}
	return "./data"
}

func readEnvKey(filePath, key string) string {
	f, err := os.Open(filePath)
	if err != nil {
		return ""
	}
	defer f.Close()

	scanner := bufio.NewScanner(f)
	for scanner.Scan() {
		line := strings.TrimSpace(scanner.Text())
		if strings.HasPrefix(line, "#") || !strings.Contains(line, "=") {
			continue
		}
		parts := strings.SplitN(line, "=", 2)
		if strings.TrimSpace(parts[0]) == key {
			val := strings.TrimSpace(parts[1])
			val = strings.Trim(val, `"'`)
			return val
		}
	}
	return ""
}

func resolveProjectRoot() string {
	if root := os.Getenv("XNLH_PROJECT_ROOT"); root != "" {
		return root
	}
	wd, err := os.Getwd()
	if err != nil {
		return "."
	}
	curr := wd
	for i := 0; i < 6; i++ {
		if fi, err := os.Stat(filepath.Join(curr, "quant")); err == nil && fi.IsDir() {
			return curr
		}
		parent := filepath.Dir(curr)
		if parent == curr {
			break
		}
		curr = parent
	}
	return wd
}
