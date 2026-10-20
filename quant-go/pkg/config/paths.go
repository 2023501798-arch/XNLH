package config

import (
	"bufio"
	"fmt"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

// Config 保存外测运维环境配置 (集中管理)
type Config struct {
	// 基础与数据路径 (保持向下兼容)
	AccountAddress string `json:"account_address"`
	DataDir        string `json:"data_dir"`
	TradingDBPath  string `json:"trading_db_path"`
	AlphaOSDBPath  string `json:"alpha_os_db_path"`
	UniverseDBPath string `json:"universe_db_path"`
	ProjectRoot    string `json:"project_root"`

	// 云端主机与 SSH 访问
	CloudHost  string `json:"cloud_host"`   // 默认 admin@8.219.7.110
	SSHPort    string `json:"ssh_port"`     // 默认 2222
	SSHUser    string `json:"ssh_user"`     // 默认 admin
	SSHKeyPath string `json:"ssh_key_path"` // 默认 ~/.ssh/xnlh-new

	// 交易所与网络
	HyperliquidAPI string `json:"hyperliquid_api"` // 默认 https://api.hyperliquid.xyz/info
	ProxyEndpoint  string `json:"proxy_endpoint"`  // 可选指定，为空则走自动探测

	// 超时与重试
	Timeout time.Duration `json:"timeout"` // 默认 10s
	Retry   int           `json:"retry"`   // 默认 2

	// 部署路径与服务列表
	RemoteRoot string   `json:"remote_root"` // 默认 /opt/xnlh
	Services   []string `json:"services"`    // 默认 3 大受管服务

	// 输出偏好
	OutputFormat string `json:"output_format"`
}

// LoadOptions 配置加载选项 (CLI flag 覆盖)
type LoadOptions struct {
	ConfigFile     string
	AccountAddress string
	Timeout        time.Duration
	OutputFormat   string
}

// ConfigIssue 配置诊断条目
type ConfigIssue struct {
	Level   string `json:"level"` // OK, WARN, CRIT
	Key     string `json:"key"`
	Value   string `json:"value"`
	Message string `json:"message"`
}

// LoadConfig 自动解析配置与路径 (向下兼容默认调用)
func LoadConfig() (*Config, error) {
	return LoadConfigWithOptions(LoadOptions{})
}

// LoadConfigWithOptions 支持指定配置文件与参数覆盖
func LoadConfigWithOptions(opts LoadOptions) (*Config, error) {
	projectRoot := resolveProjectRoot()

	// 配置文件探测
	envMap := make(map[string]string)
	configFiles := []string{
		opts.ConfigFile,
		filepath.Join(projectRoot, ".env"),
		".env",
		"../.env",
		"/opt/xnlh/.env",
		"/mnt/d/XNLH/.env",
	}
	for _, p := range configFiles {
		if p == "" {
			continue
		}
		if _, err := os.Stat(p); err == nil {
			loadEnvFile(p, envMap)
		}
	}

	// 配置文件同样可选择数据目录；显式选择不能因缺库被旧目录覆盖。
	dataDir, explicitDataDir, err := resolveConfiguredDataDir(envMap)
	if err != nil {
		return nil, err
	}

	// 1. 钱包地址解析: CLI flag > 环境变量 > .env > 空
	address := opts.AccountAddress
	if address == "" {
		address = resolveAccountAddress(envMap)
	}

	// 2. 数据库路径解析
	tradingDB := filepath.Join(dataDir, "trading_log.db")
	if _, err := os.Stat(tradingDB); err != nil && !explicitDataDir {
		cand := filepath.Join(filepath.Dir(dataDir), "quant", "data", "trading_log.db")
		if _, errCand := os.Stat(cand); errCand == nil {
			tradingDB = cand
		}
	}
	alphaOSDB := filepath.Join(dataDir, "alpha_os.db")
	universeDB := filepath.Join(projectRoot, "quant", "universe", "universe.db")
	if _, err := os.Stat(universeDB); err != nil {
		universeDB = filepath.Join(dataDir, "universe.db")
	}

	// 3. SSH 与云端主机
	cloudHost := getEnvOrMap("XNLH_CLOUD_HOST", envMap, "admin@8.219.7.110")
	sshPort := getEnvOrMap("XNLH_SSH_PORT", envMap, "2222")
	sshUser := "admin"
	if strings.Contains(cloudHost, "@") {
		parts := strings.SplitN(cloudHost, "@", 2)
		sshUser = parts[0]
	}
	sshKeyPath := getEnvOrMap("XNLH_SSH_KEY", envMap, resolveDefaultSSHKey())

	// 4. API 与网络
	hlAPI := getEnvOrMap("HL_API_URL", envMap, "https://api.hyperliquid.xyz/info")
	proxy := getEnvOrMap("XNLH_PROXY", envMap, "")

	// 5. 超时控制
	timeout := 10 * time.Second
	if opts.Timeout > 0 {
		timeout = opts.Timeout
	} else if tStr := getEnvOrMap("XNLH_TIMEOUT", envMap, ""); tStr != "" {
		if d, err := time.ParseDuration(tStr); err == nil && d > 0 {
			timeout = d
		}
	}

	retry := 2
	if rStr := getEnvOrMap("XNLH_RETRY", envMap, ""); rStr != "" {
		if r, err := strconv.Atoi(rStr); err == nil && r >= 0 {
			retry = r
		}
	}

	remoteRoot := getEnvOrMap("XNLH_REMOTE_ROOT", envMap, "/opt/xnlh")
	outputFmt := opts.OutputFormat
	if outputFmt == "" {
		outputFmt = getEnvOrMap("XNLH_OUTPUT", envMap, "table")
	}

	return &Config{
		AccountAddress: strings.TrimSpace(address),
		DataDir:        dataDir,
		TradingDBPath:  tradingDB,
		AlphaOSDBPath:  alphaOSDB,
		UniverseDBPath: universeDB,
		ProjectRoot:    projectRoot,
		CloudHost:      cloudHost,
		SSHPort:        sshPort,
		SSHUser:        sshUser,
		SSHKeyPath:     sshKeyPath,
		HyperliquidAPI: hlAPI,
		ProxyEndpoint:  proxy,
		Timeout:        timeout,
		Retry:          retry,
		RemoteRoot:     remoteRoot,
		Services:       []string{"xnlh-real", "xnlh-dashboard", "xnlh-market-collector"},
		OutputFormat:   outputFmt,
	}, nil
}

// Masked 返回脱敏后的安全副本 (供 config show 使用)
func (c *Config) Masked() *Config {
	cpy := *c
	if len(cpy.AccountAddress) > 10 {
		cpy.AccountAddress = cpy.AccountAddress[:6] + "..." + cpy.AccountAddress[len(cpy.AccountAddress)-4:]
	}
	return &cpy
}

// Validate 对当前配置做只读诊断
func (c *Config) Validate() []ConfigIssue {
	var issues []ConfigIssue

	// 1. 钱包地址合规性
	if c.AccountAddress == "" {
		issues = append(issues, ConfigIssue{
			Level:   "WARN",
			Key:     "AccountAddress",
			Value:   "(未配置)",
			Message: "未配置 HL 账户地址，链上审计命令 (account/probe) 将无法运行",
		})
	} else if !strings.HasPrefix(c.AccountAddress, "0x") || len(c.AccountAddress) != 42 {
		issues = append(issues, ConfigIssue{
			Level:   "CRIT",
			Key:     "AccountAddress",
			Value:   c.Masked().AccountAddress,
			Message: "地址格式非标准 42 位 EVM 公钥 (0x...)",
		})
	} else {
		issues = append(issues, ConfigIssue{
			Level:   "OK",
			Key:     "AccountAddress",
			Value:   c.Masked().AccountAddress,
			Message: "地址格式正确",
		})
	}

	// 2. 本地数据库检查
	if _, err := os.Stat(c.TradingDBPath); err == nil {
		issues = append(issues, ConfigIssue{
			Level:   "OK",
			Key:     "TradingDBPath",
			Value:   c.TradingDBPath,
			Message: "文件存在且可访问",
		})
	} else {
		issues = append(issues, ConfigIssue{
			Level:   "WARN",
			Key:     "TradingDBPath",
			Value:   c.TradingDBPath,
			Message: "本地 trading_log.db 不存在 (可执行 xnlh-ctl sync 拉取镜像)",
		})
	}

	// 3. SSH 密钥检查
	expandedKey := expandHome(c.SSHKeyPath)
	if _, err := os.Stat(expandedKey); err == nil {
		issues = append(issues, ConfigIssue{
			Level:   "OK",
			Key:     "SSHKeyPath",
			Value:   c.SSHKeyPath,
			Message: "私钥文件就绪",
		})
	} else {
		issues = append(issues, ConfigIssue{
			Level:   "WARN",
			Key:     "SSHKeyPath",
			Value:   c.SSHKeyPath,
			Message: "本地私钥不存在，可能无法免密连接云端",
		})
	}

	// 4. API 连通目标
	issues = append(issues, ConfigIssue{
		Level:   "OK",
		Key:     "CloudHost",
		Value:   fmt.Sprintf("%s:%s", c.CloudHost, c.SSHPort),
		Message: "生产机连接目标",
	})
	issues = append(issues, ConfigIssue{
		Level:   "OK",
		Key:     "HyperliquidAPI",
		Value:   c.HyperliquidAPI,
		Message: "官方只读 Info API",
	})

	return issues
}

func getEnvOrMap(key string, envMap map[string]string, defaultVal string) string {
	if val := strings.TrimSpace(os.Getenv(key)); val != "" {
		return val
	}
	if val, ok := envMap[key]; ok && strings.TrimSpace(val) != "" {
		return strings.TrimSpace(val)
	}
	return defaultVal
}

func resolveDefaultSSHKey() string {
	candidates := []string{
		"~/.ssh/xnlh-new",
		"/home/man_shan_ji/.ssh/xnlh-new",
		"~/.ssh/id_rsa",
	}
	for _, c := range candidates {
		exp := expandHome(c)
		if _, err := os.Stat(exp); err == nil {
			return c
		}
	}
	return "~/.ssh/xnlh-new"
}

func expandHome(path string) string {
	if strings.HasPrefix(path, "~/") {
		home, err := os.UserHomeDir()
		if err == nil {
			return filepath.Join(home, path[2:])
		}
	}
	return path
}

func resolveAccountAddress(envMap map[string]string) string {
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
		if val, ok := envMap[k]; ok && strings.TrimSpace(val) != "" {
			return strings.TrimSpace(val)
		}
	}
	return ""
}

// resolveConfiguredDataDir preserves automatic discovery only when no directory
// was configured. Resolving a path must not initialize a directory or database.
func resolveConfiguredDataDir(envMap map[string]string) (string, bool, error) {
	value, explicit := os.LookupEnv("XNLH_DATA_DIR")
	if !explicit {
		value, explicit = envMap["XNLH_DATA_DIR"]
	}
	if !explicit {
		return resolveDataDir(), false, nil
	}
	value = strings.TrimSpace(value)
	if value == "" || strings.IndexByte(value, 0) >= 0 {
		return "", true, fmt.Errorf("XNLH_DATA_DIR 必须是非空且不含 NUL 的目录路径")
	}
	dir, err := filepath.Abs(value)
	if err != nil {
		return "", true, fmt.Errorf("解析 XNLH_DATA_DIR %q 失败: %w", value, err)
	}
	info, err := os.Stat(dir)
	if err != nil && !os.IsNotExist(err) {
		return "", true, fmt.Errorf("检查 XNLH_DATA_DIR %q 失败: %w", dir, err)
	}
	if err == nil && !info.IsDir() {
		return "", true, fmt.Errorf("XNLH_DATA_DIR %q 不是目录", dir)
	}
	return dir, true, nil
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

func loadEnvFile(filePath string, envMap map[string]string) {
	f, err := os.Open(filePath)
	if err != nil {
		return
	}
	defer f.Close()

	scanner := bufio.NewScanner(f)
	for scanner.Scan() {
		line := strings.TrimSpace(scanner.Text())
		if strings.HasPrefix(line, "#") || !strings.Contains(line, "=") {
			continue
		}
		parts := strings.SplitN(line, "=", 2)
		k := strings.TrimSpace(parts[0])
		v := strings.TrimSpace(parts[1])
		v = strings.Trim(v, `"'`)
		if _, exists := envMap[k]; !exists {
			envMap[k] = v
		}
	}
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
