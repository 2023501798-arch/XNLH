package config

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestReadEnvKey(t *testing.T) {
	tmpDir := t.TempDir()
	envFile := filepath.Join(tmpDir, ".env")

	content := `
# 这是一个注释
HL_MASTER_ADDRESS=0x1234567890abcdef
WALLET_ADDRESS="0xabcdef1234567890"
SPACED_KEY = 'single_quote_val'
INVALID_LINE_NO_EQUALS
EMPTY_VAL=
`
	if err := os.WriteFile(envFile, []byte(content), 0644); err != nil {
		t.Fatalf("写入测试 env 失败: %v", err)
	}

	envMap := make(map[string]string)
	loadEnvFile(envFile, envMap)

	tests := []struct {
		key      string
		expected string
	}{
		{"HL_MASTER_ADDRESS", "0x1234567890abcdef"},
		{"WALLET_ADDRESS", "0xabcdef1234567890"},
		{"SPACED_KEY", "single_quote_val"},
		{"EMPTY_VAL", ""},
		{"NON_EXISTENT", ""},
	}

	for _, tt := range tests {
		val := envMap[tt.key]
		if val != tt.expected {
			t.Errorf("envMap[%s] = %q, expected %q", tt.key, val, tt.expected)
		}
	}
}

func TestResolveAccountAddress(t *testing.T) {
	orig := os.Getenv("HL_MASTER_ADDRESS")
	defer os.Setenv("HL_MASTER_ADDRESS", orig)

	os.Setenv("HL_MASTER_ADDRESS", "0xTEST_MASTER_ADDR")
	addr := resolveAccountAddress(nil)
	if addr != "0xTEST_MASTER_ADDR" {
		t.Errorf("期望环境变量生效，得到: %s", addr)
	}
}

func TestResolveDataDir(t *testing.T) {
	tmpDir := t.TempDir()
	orig := os.Getenv("XNLH_DATA_DIR")
	defer os.Setenv("XNLH_DATA_DIR", orig)

	os.Setenv("XNLH_DATA_DIR", tmpDir)
	dir := resolveDataDir()
	if dir != tmpDir {
		t.Errorf("期望 XNLH_DATA_DIR 覆盖生效，得到: %s", dir)
	}
}

func TestResolveProjectRoot(t *testing.T) {
	tmpDir := t.TempDir()
	orig := os.Getenv("XNLH_PROJECT_ROOT")
	defer os.Setenv("XNLH_PROJECT_ROOT", orig)

	os.Setenv("XNLH_PROJECT_ROOT", tmpDir)
	root := resolveProjectRoot()
	if root != tmpDir {
		t.Errorf("期望 XNLH_PROJECT_ROOT 覆盖生效，得到: %s", root)
	}
}

func TestLoadConfigWithOptions(t *testing.T) {
	tmpDir := t.TempDir()
	origRoot := os.Getenv("XNLH_PROJECT_ROOT")
	origData := os.Getenv("XNLH_DATA_DIR")
	origAddr := os.Getenv("HL_MASTER_ADDRESS")
	defer func() {
		os.Setenv("XNLH_PROJECT_ROOT", origRoot)
		os.Setenv("XNLH_DATA_DIR", origData)
		os.Setenv("HL_MASTER_ADDRESS", origAddr)
	}()

	os.Setenv("XNLH_PROJECT_ROOT", tmpDir)
	os.Setenv("XNLH_DATA_DIR", tmpDir)
	os.Setenv("HL_MASTER_ADDRESS", "0x48DD016824F6977211e894ca89AAbFfEB529dD46")

	cfg, err := LoadConfigWithOptions(LoadOptions{
		Timeout:      5 * time.Second,
		OutputFormat: "json",
	})
	if err != nil {
		t.Fatalf("LoadConfigWithOptions 失败: %v", err)
	}

	if cfg.AccountAddress != "0x48DD016824F6977211e894ca89AAbFfEB529dD46" {
		t.Errorf("AccountAddress 解析不匹配: %s", cfg.AccountAddress)
	}
	if cfg.Timeout != 5*time.Second {
		t.Errorf("Timeout 覆盖不匹配: %v", cfg.Timeout)
	}
	if cfg.OutputFormat != "json" {
		t.Errorf("OutputFormat 覆盖不匹配: %s", cfg.OutputFormat)
	}
	if cfg.CloudHost != "admin@8.219.7.110" {
		t.Errorf("CloudHost 默认值错误: %s", cfg.CloudHost)
	}

	// 测试 Masked
	masked := cfg.Masked()
	if !strings.HasPrefix(masked.AccountAddress, "0x48DD") || !strings.HasSuffix(masked.AccountAddress, "dD46") || !strings.Contains(masked.AccountAddress, "...") {
		t.Errorf("Masked 地址异常: %s", masked.AccountAddress)
	}

	// 测试 Validate
	issues := cfg.Validate()
	if len(issues) == 0 {
		t.Errorf("Validate 应返回诊断条目")
	}
}
