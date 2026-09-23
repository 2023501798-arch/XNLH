package config

import (
	"os"
	"path/filepath"
	"testing"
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
		val := readEnvKey(envFile, tt.key)
		if val != tt.expected {
			t.Errorf("readEnvKey(%s) = %q, expected %q", tt.key, val, tt.expected)
		}
	}

	// 测试不存在的文件
	if val := readEnvKey(filepath.Join(tmpDir, "missing.env"), "KEY"); val != "" {
		t.Errorf("读取不存在文件应该返回空字符串，得到: %q", val)
	}
}

func TestResolveAccountAddress(t *testing.T) {
	// 保存原环境变量并恢复
	orig := os.Getenv("HL_MASTER_ADDRESS")
	defer os.Setenv("HL_MASTER_ADDRESS", orig)

	os.Setenv("HL_MASTER_ADDRESS", "0xTEST_MASTER_ADDR")
	addr := resolveAccountAddress()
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

func TestLoadConfig(t *testing.T) {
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
	os.Setenv("HL_MASTER_ADDRESS", "0xMOCK")

	cfg, err := LoadConfig()
	if err != nil {
		t.Fatalf("LoadConfig 失败: %v", err)
	}
	if cfg.AccountAddress != "0xMOCK" {
		t.Errorf("期望 AccountAddress 为 0xMOCK, 得到 %s", cfg.AccountAddress)
	}
	if cfg.DataDir != tmpDir {
		t.Errorf("期望 DataDir 为 %s, 得到 %s", tmpDir, cfg.DataDir)
	}
	if cfg.TradingDBPath != filepath.Join(tmpDir, "trading_log.db") {
		t.Errorf("TradingDBPath 不符合预期: %s", cfg.TradingDBPath)
	}
}
