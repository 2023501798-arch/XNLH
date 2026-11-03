package ops

import (
	"archive/tar"
	"compress/gzip"
	"context"
	"crypto/md5"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"
	"unicode"

	"xnlh/ops/pkg/config"
)

// DeployItem 表示单个部署条目 (本地相对路径 -> 远端目录)
type DeployItem struct {
	LocalPath string // 例: quant/backtest/__init__.py
	RemoteDir string // 例: quant/backtest/ (末尾带 /)
}

// DeployOptions 部署配置参数
type DeployOptions struct {
	DryRun        bool
	Binary        bool
	NoRestartReal bool
	NoRestart     bool
	InstallCron   bool
	AllowDirty    bool
}

const (
	DefaultHost       = "admin@8.219.7.110"
	DefaultPort       = "2222"
	DefaultRemoteRoot = "/opt/xnlh"
)

var (
	DefaultServices = []string{"xnlh-real", "xnlh-dashboard"}

	CronSelection   = "15 12 * * 2 cd /opt/xnlh && .venv/bin/python -m quant.universe.run_daily >> /opt/xnlh/data/logs/universe.log 2>&1"
	CronHeartbeat   = "*/5 * * * * cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data /opt/xnlh/bin/xnlh-ops heartbeat >> /opt/xnlh/data/logs/heartbeat.log 2>&1"
	CronBreadth     = "15 7 * * * cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data /opt/xnlh/bin/xnlh-ops breadth --refresh --write >> /opt/xnlh/data/logs/breadth_gate.log 2>&1"
	CronDoctor      = "30 * * * * cd /opt/xnlh && ./bin/xnlh-ops doctor >> /opt/xnlh/data/logs/doctor.log 2>&1"
	CronFills       = "0 13 * * * cd /opt/xnlh && ./bin/xnlh-ops fills --since-days 2 >> /opt/xnlh/data/logs/fills.log 2>&1"
	CronReport      = "0 21 * * * cd /opt/xnlh && ./bin/xnlh-ops report --push >> /opt/xnlh/data/logs/report.log 2>&1"
	CronSignals     = "10 21 * * * cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data ./bin/xnlh-ops signals --push >> /opt/xnlh/data/logs/signals.log 2>&1"
	CronPreflightAM = "45 0 * * * cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data ./bin/xnlh-ops preflight --push >> /opt/xnlh/data/logs/preflight.log 2>&1"
	CronPreflightPM = "45 12 * * * cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data ./bin/xnlh-ops preflight --push >> /opt/xnlh/data/logs/preflight.log 2>&1"

	CronManaged = []string{
		CronSelection,
		CronBreadth,
		CronHeartbeat,
		CronDoctor,
		CronFills,
		CronReport,
		CronSignals,
		CronPreflightAM,
		CronPreflightPM,
	}

	ProxyCandidates = []string{
		"nc -X 5 -x 127.0.0.1:7897 %h %p",
		"nc -X 5 -x 127.0.0.1:10808 %h %p",
	}
)

// CollectManifest 构建与 Python deploy.py 等价的部署清单；数量随在役文件变化。
func CollectManifest(projectRoot string) ([]DeployItem, error) {
	var rawItems []DeployItem

	// 1. 扫描 quant/trading/*.py
	tradingPy, err := globPyFiles(filepath.Join(projectRoot, "quant", "trading"))
	if err != nil {
		return nil, err
	}
	for _, p := range tradingPy {
		rel := filepath.ToSlash(p)
		rawItems = append(rawItems, DeployItem{LocalPath: rel, RemoteDir: "quant/trading/"})
	}

	// 2. 扫描 quant/trading/factors/*.py
	factorPy, err := globPyFiles(filepath.Join(projectRoot, "quant", "trading", "factors"))
	if err != nil {
		return nil, err
	}
	for _, p := range factorPy {
		rel := filepath.ToSlash(p)
		rawItems = append(rawItems, DeployItem{LocalPath: rel, RemoteDir: "quant/trading/factors/"})
	}

	// 3. 扫描 quant/config/*.py
	configPy, err := globPyFiles(filepath.Join(projectRoot, "quant", "config"))
	if err != nil {
		return nil, err
	}
	for _, p := range configPy {
		rel := filepath.ToSlash(p)
		rawItems = append(rawItems, DeployItem{LocalPath: rel, RemoteDir: "quant/config/"})
	}

	// 4. 扫描 quant/hl/*.py (排除 rotation_driver.py)
	hlPy, err := globPyFiles(filepath.Join(projectRoot, "quant", "hl"))
	if err != nil {
		return nil, err
	}
	for _, p := range hlPy {
		rel := filepath.ToSlash(p)
		if strings.HasSuffix(rel, "/rotation_driver.py") {
			continue
		}
		rawItems = append(rawItems, DeployItem{LocalPath: rel, RemoteDir: "quant/hl/"})
	}

	// 5. 静态登记清单
	// T-OPS-18 (2026-10-07): quant/run_real.py 已退役归档至 archive/legacy/
	// (Python 实盘引擎入口, 生产由 Rust xnlh-real 承担, import 引用 = 0)。
	// 该条目未同步移除曾导致 GO 门禁红 (TestPackManifestTarGz stat 失败) 与
	// `xnlh-ctl deploy --dry-run` 的 "[MISSING] quant/run_real.py"。
	staticEntries := []DeployItem{
		{LocalPath: "contracts/manifest.json", RemoteDir: "contracts/"},
		{LocalPath: "contracts/instrument-execution.rules.json", RemoteDir: "contracts/"},
		{LocalPath: "contracts/instrument-universe.rules.json", RemoteDir: "contracts/"},
		{LocalPath: "contracts/instrument-universe.cases.json", RemoteDir: "contracts/"},
		{LocalPath: "contracts/strategy-profiles.rules.json", RemoteDir: "contracts/"},
		{LocalPath: "contracts/strategy-profiles.cases.json", RemoteDir: "contracts/"},
		{LocalPath: "contracts/asset-identity.rules.json", RemoteDir: "contracts/"},
		{LocalPath: "contracts/asset-identity.cases.json", RemoteDir: "contracts/"},
		{LocalPath: "contracts/market-calendar.rules.json", RemoteDir: "contracts/"},
		{LocalPath: "contracts/market-calendar.sessions.json", RemoteDir: "contracts/"},
		{LocalPath: "quant/data/market_store.py", RemoteDir: "quant/data/"},
		{LocalPath: "quant/data/hl_meta.json", RemoteDir: "quant/data/"},
		{LocalPath: "quant/data/market_calendar.py", RemoteDir: "quant/data/"},
		{LocalPath: "quant/scripts/check_breadth.py", RemoteDir: "quant/scripts/"},
		{LocalPath: "quant/scripts/init_trading_db.py", RemoteDir: "quant/scripts/"},
		{LocalPath: "quant/scripts/backfill_hl_history.py", RemoteDir: "quant/scripts/"},
		{LocalPath: "quant/scripts/market_collector.py", RemoteDir: "quant/scripts/"},
		{LocalPath: "quant/dashboard/app.py", RemoteDir: "quant/dashboard/"},
		{LocalPath: "quant/dashboard/runtime_status.py", RemoteDir: "quant/dashboard/"},
		{LocalPath: "quant/dashboard/gunicorn.conf.py", RemoteDir: "quant/dashboard/"},
		{LocalPath: "quant/dashboard/templates/terminal_v6.html", RemoteDir: "quant/dashboard/templates/"},
		{LocalPath: "quant/dashboard/static/css/panel.css", RemoteDir: "quant/dashboard/static/css/"},
		{LocalPath: "quant/dashboard/static/js/panel.js", RemoteDir: "quant/dashboard/static/js/"},
		{LocalPath: "quant/dashboard/static/manifest.json", RemoteDir: "quant/dashboard/static/"},
		{LocalPath: "quant/dashboard/static/img/wallpaper.jpg", RemoteDir: "quant/dashboard/static/img/"},
		// 2026-09-24 瘦身: wallpaper.mp4 (4.4MB) 云端已就绪，永久排除出发布打包
		{LocalPath: "quant/universe/config.py", RemoteDir: "quant/universe/"},
		{LocalPath: "quant/universe/asset_score_v2.py", RemoteDir: "quant/universe/"},
		{LocalPath: "quant/universe/rolling_backtest.py", RemoteDir: "quant/universe/"},
		{LocalPath: "quant/universe/rolling_engine.py", RemoteDir: "quant/universe/"},
		{LocalPath: "quant/universe/catalog_pipeline.py", RemoteDir: "quant/universe/"},
		{LocalPath: "quant/universe/run_daily.py", RemoteDir: "quant/universe/"},
		{LocalPath: "quant/universe/data_refresh.py", RemoteDir: "quant/universe/"},
		{LocalPath: "quant/universe/db.py", RemoteDir: "quant/universe/"},
		{LocalPath: "quant/universe/context_features.py", RemoteDir: "quant/universe/"},
		{LocalPath: "quant/universe/quality_scorer.py", RemoteDir: "quant/universe/"},
		{LocalPath: "quant/universe/registry.py", RemoteDir: "quant/universe/"},
		{LocalPath: "quant/universe/momentum_selector.py", RemoteDir: "quant/universe/"}, // registry runtime dependency
		{LocalPath: "quant/universe/models.py", RemoteDir: "quant/universe/"},
		{LocalPath: "quant/universe/report.py", RemoteDir: "quant/universe/"},
		// 选股 rolling_engine 最小同源依赖 (排除纯回测研究脚本，彻底解除 core/ 上传)
		{LocalPath: "quant/backtest/__init__.py", RemoteDir: "quant/backtest/"},
		{LocalPath: "quant/backtest/engine.py", RemoteDir: "quant/backtest/"},
		{LocalPath: "quant/backtest/presets.py", RemoteDir: "quant/backtest/"},
		{LocalPath: "quant/backtest/strategy_profiles_generated.py", RemoteDir: "quant/backtest/"},
		{LocalPath: "quant/requirements.txt", RemoteDir: "quant/"},
	}
	rawItems = append(rawItems, staticEntries...)

	// 去重与排序 (对齐 Python sorted(set(FILES)))
	itemMap := make(map[string]DeployItem)
	for _, it := range rawItems {
		// 安全断言：严禁包含数据库或密钥
		if strings.HasSuffix(it.LocalPath, ".db") || strings.HasSuffix(it.LocalPath, ".env") {
			return nil, fmt.Errorf("release manifest 严禁包含 .db 或 .env: %s", it.LocalPath)
		}
		k := it.LocalPath + " -> " + it.RemoteDir
		itemMap[k] = it
	}

	var plan []DeployItem
	for _, it := range itemMap {
		plan = append(plan, it)
	}

	sort.Slice(plan, func(i, j int) bool {
		if plan[i].LocalPath == plan[j].LocalPath {
			return plan[i].RemoteDir < plan[j].RemoteDir
		}
		return plan[i].LocalPath < plan[j].LocalPath
	})

	return plan, nil
}

func globPyFiles(dir string) ([]string, error) {
	entries, err := os.ReadDir(dir)
	if err != nil {
		if os.IsNotExist(err) {
			return nil, nil
		}
		return nil, err
	}
	var out []string
	for _, e := range entries {
		if !e.IsDir() && strings.HasSuffix(e.Name(), ".py") {
			// 生成从 quant 所在根目录开始的相对路径
			parts := strings.Split(filepath.ToSlash(dir), "/quant/")
			if len(parts) >= 2 {
				rel := "quant/" + parts[len(parts)-1] + "/" + e.Name()
				out = append(out, rel)
			}
		}
	}
	sort.Strings(out)
	return out, nil
}

// CheckDirtyInputs 检查部署输入是否干净
func CheckDirtyInputs(root string, allowDirty bool, checkPaths ...string) error {
	args := []string{"status", "--porcelain", "--"}
	if len(checkPaths) == 0 {
		args = append(args, "quant", "quant-rs", "quant-go")
	} else {
		args = append(args, checkPaths...)
	}

	cmd := exec.Command("git", args...)
	cmd.Dir = root
	out, err := cmd.CombinedOutput()
	if err != nil {
		return fmt.Errorf("检查 git status 失败: %w (%s)", err, strings.TrimSpace(string(out)))
	}

	lines := strings.Split(strings.TrimSpace(string(out)), "\n")
	var dirty []string
	for _, l := range lines {
		l = strings.TrimSpace(l)
		if l != "" {
			dirty = append(dirty, l)
		}
	}

	if len(dirty) == 0 {
		fmt.Println("  [OK] 部署输入干净 (无未提交改动)")
		return nil
	}

	if allowDirty {
		fmt.Printf("  [WARN] 检出 %d 处未提交改动 (--allow-dirty 已放行):\n", len(dirty))
		for i, l := range dirty {
			if i >= 10 {
				fmt.Printf("    ... 及另外 %d 处\n", len(dirty)-10)
				break
			}
			fmt.Printf("    %s\n", l)
		}
		return nil
	}

	fmt.Printf("  [FAIL] 检出 %d 处未提交改动 (将随部署上线):\n", len(dirty))
	for i, l := range dirty {
		if i >= 15 {
			fmt.Printf("    ... 及另外 %d 处\n", len(dirty)-15)
			break
		}
		fmt.Printf("    %s\n", l)
	}
	return fmt.Errorf("拒绝部署：工作树不干净，请先提交或通过 --allow-dirty 显式放行")
}

// SSHRunner 统一管理 SSH/SCP 连接与代理配置
type SSHRunner struct {
	Host     string
	Port     string
	KeyPath  string
	ProxyCmd string
}

func NewSSHRunner() *SSHRunner {
	return NewSSHRunnerWithConfig(nil)
}

func NewSSHRunnerWithConfig(cfg *config.Config) *SSHRunner {
	host := ""
	key := ""
	port := ""
	if cfg != nil {
		host = cfg.CloudHost
		key = cfg.SSHKeyPath
		port = cfg.SSHPort
	}
	if host == "" {
		host = os.Getenv("XNLH_SSH_HOST")
	}
	if host == "" {
		host = DefaultHost
	}
	if port == "" {
		port = os.Getenv("XNLH_SSH_PORT")
	}
	if port == "" {
		port = DefaultPort
	}
	if key == "" {
		key = os.Getenv("XNLH_SSH_KEY")
	}
	if key == "" {
		home, _ := os.UserHomeDir()
		key = filepath.Join(home, ".ssh", "xnlh-new")
	}

	return &SSHRunner{
		Host:    host,
		Port:    port,
		KeyPath: key,
	}
}

// PickProxy 探测 7897 / 10808 等代理端口并返回有效命令
func (r *SSHRunner) PickProxy() bool {
	return r.PickProxyContext(context.Background())
}

// Reject malformed explicit targets rather than silently probing a default host.
func (r *SSHRunner) validateTarget() error {
	if r.Host == "" || strings.HasPrefix(r.Host, "-") || strings.IndexFunc(r.Host, func(c rune) bool { return unicode.IsSpace(c) || unicode.IsControl(c) }) >= 0 {
		return fmt.Errorf("invalid SSH host %q", r.Host)
	}
	port, err := strconv.Atoi(r.Port)
	if err != nil || port < 1 || port > 65535 || strings.IndexFunc(r.Port, func(c rune) bool { return c < '0' || c > '9' }) >= 0 {
		return fmt.Errorf("invalid SSH port %q for %q", r.Port, r.Host)
	}
	if r.KeyPath == "" || strings.IndexFunc(r.KeyPath, unicode.IsControl) >= 0 {
		return fmt.Errorf("invalid SSH key path for %q", r.Host)
	}
	return nil
}

// A diagnostic deadline must also bound proxy selection, not just HTTP requests.
func (r *SSHRunner) PickProxyContext(ctx context.Context) bool {
	r.ProxyCmd = ""
	if ctx.Err() != nil {
		return false
	}
	if err := r.validateTarget(); err != nil {
		fmt.Fprintf(os.Stderr, "SSH target rejected: %v\n", err)
		return false
	}
	var candidates []string
	if envProxy := os.Getenv("XNLH_SSH_PROXY"); envProxy != "" {
		candidates = append(candidates, envProxy)
	}
	candidates = append(candidates, ProxyCandidates...)

	for _, cand := range candidates {
		if ctx.Err() != nil {
			return false
		}
		if cand == "" {
			continue
		}
		cmdArgs := []string{
			"-i", r.KeyPath,
			"-p", r.Port,
			"-o", "BatchMode=yes",
			"-o", "ServerAliveInterval=15",
			"-o", "ServerAliveCountMax=6",
			"-o", fmt.Sprintf("ProxyCommand=%s", cand),
			"-o", "ConnectTimeout=8",
			r.Host,
			"echo pong",
		}
		cmd := exec.CommandContext(ctx, "ssh", cmdArgs...)
		cmd.WaitDelay = 250 * time.Millisecond
		out, err := cmd.Output()
		if ctx.Err() != nil {
			return false
		}
		if err == nil && strings.TrimSpace(string(out)) == "pong" {
			r.ProxyCmd = cand
			fmt.Fprintf(os.Stderr, "  [proxy] SSH 代理探测命中: %s\n", cand)
			return true
		}
	}

	fmt.Fprintln(os.Stderr, "!! SSH 代理候选 (7897/10808) 全部探测失败 — 中止")
	return false
}

func (r *SSHRunner) RunSSH(remoteCmd string) (string, error) {
	return r.RunSSHContext(context.Background(), remoteCmd)
}

func (r *SSHRunner) RunSSHContext(ctx context.Context, remoteCmd string) (string, error) {
	if err := ctx.Err(); err != nil {
		return "", fmt.Errorf("ssh %s:%s: %w", r.Host, r.Port, err)
	}
	if err := r.validateTarget(); err != nil {
		return "", err
	}
	args := []string{
		"-i", r.KeyPath,
		"-p", r.Port,
		"-o", "BatchMode=yes",
		"-o", "ServerAliveInterval=15",
		"-o", "ServerAliveCountMax=6",
	}
	if r.ProxyCmd != "" {
		args = append(args, "-o", fmt.Sprintf("ProxyCommand=%s", r.ProxyCmd))
	}
	args = append(args, r.Host, remoteCmd)

	cmd := exec.CommandContext(ctx, "ssh", args...)
	cmd.WaitDelay = 250 * time.Millisecond
	out, err := cmd.CombinedOutput()
	if ctx.Err() != nil {
		return string(out), fmt.Errorf("ssh %s:%s: %w", r.Host, r.Port, ctx.Err())
	}
	if err != nil {
		return string(out), fmt.Errorf("ssh %s:%s exit %w: %s", r.Host, r.Port, err, strings.TrimSpace(string(out)))
	}
	return strings.TrimSpace(string(out)), nil
}

func (r *SSHRunner) RunSCP(localPath, remoteDest string) error {
	args := []string{
		"-C",
		"-O", // 强制传统 SCP 协议
		"-i", r.KeyPath,
		"-P", r.Port,
		"-o", "BatchMode=yes",
		"-o", "ServerAliveInterval=15",
		"-o", "ServerAliveCountMax=6",
	}
	if r.ProxyCmd != "" {
		args = append(args, "-o", fmt.Sprintf("ProxyCommand=%s", r.ProxyCmd))
	}
	args = append(args, localPath, fmt.Sprintf("%s:%s", r.Host, remoteDest))

	cmd := exec.Command("scp", args...)
	out, err := cmd.CombinedOutput()
	if err != nil {
		return fmt.Errorf("scp exit %v: %s", err, strings.TrimSpace(string(out)))
	}
	return nil
}

// ComputeMD5 计算本地文件的 MD5
func ComputeMD5(path string) (string, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer f.Close()

	h := md5.New()
	if _, err := io.Copy(h, f); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

// ComputeSHA256 计算文件的 SHA256
func ComputeSHA256(path string) (string, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer f.Close()

	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

// PackManifestTarGz 将清单中的所有文件打包为单一临时 tar.gz
func PackManifestTarGz(projectRoot string, plan []DeployItem) (string, error) {
	tmpFile, err := os.CreateTemp("", "xnlh_inc_*.tar.gz")
	if err != nil {
		return "", err
	}
	defer tmpFile.Close()

	gw := gzip.NewWriter(tmpFile)
	defer gw.Close()
	tw := tar.NewWriter(gw)
	defer tw.Close()

	for _, item := range plan {
		fullPath := filepath.Join(projectRoot, filepath.FromSlash(item.LocalPath))
		fi, err := os.Stat(fullPath)
		if err != nil {
			return "", err
		}

		hdr, err := tar.FileInfoHeader(fi, "")
		if err != nil {
			return "", err
		}
		// 存储路径必须是相对项目根的规范斜杠路径
		hdr.Name = item.LocalPath

		if err := tw.WriteHeader(hdr); err != nil {
			return "", err
		}

		f, err := os.Open(fullPath)
		if err != nil {
			return "", err
		}
		_, copyErr := io.Copy(tw, f)
		f.Close()
		if copyErr != nil {
			return "", copyErr
		}
	}

	return tmpFile.Name(), nil
}

// DeployBinary 处理 Rust 二进制 (xnlh-real, xnlh-ops) 的留底部署
func DeployBinary(projectRoot string, runner *SSHRunner, opts DeployOptions) error {
	localBin := filepath.Join(projectRoot, "quant-rs", "target", "release", "xnlh-real")
	localOpsBin := filepath.Join(projectRoot, "quant-rs", "target", "release", "xnlh-ops")

	fmt.Println("=== Rust 二进制部署与留底校验 ===")

	// 1. 检查本地编译产物
	if _, err := os.Stat(localBin); os.IsNotExist(err) {
		return fmt.Errorf("本地 release 二进制不存在: %s (请先运行 cargo build --release)", localBin)
	}

	shaReal, err := ComputeSHA256(localBin)
	if err != nil {
		return fmt.Errorf("计算本地 xnlh-real sha256 失败: %w", err)
	}
	fmt.Printf("  [LOCAL] xnlh-real SHA256: %s\n", shaReal[:16])

	var hasOps bool
	var shaOps string
	if _, err := os.Stat(localOpsBin); err == nil {
		hasOps = true
		shaOps, _ = ComputeSHA256(localOpsBin)
		fmt.Printf("  [LOCAL] xnlh-ops  SHA256: %s\n", shaOps[:16])
	}

	if opts.DryRun {
		fmt.Println("  [DRY-RUN] 将执行远端旧二进制自动留底 (.bak-<old_sha>) 并原子替换")
		return nil
	}

	// 2. 建立目录
	if _, err := runner.RunSSH("mkdir -p /opt/xnlh/bin /opt/xnlh/backup"); err != nil {
		return fmt.Errorf("建立远端 bin/backup 目录失败: %w", err)
	}

	// 3. 处理 xnlh-real 留底与替换
	remoteOldSha, _ := runner.RunSSH("sha256sum /opt/xnlh/bin/xnlh-real 2>/dev/null | cut -d' ' -f1")
	remoteOldSha = strings.TrimSpace(remoteOldSha)
	if remoteOldSha != "" && len(remoteOldSha) >= 16 {
		bakPath := fmt.Sprintf("/opt/xnlh/bin/xnlh-real.bak-%s", remoteOldSha[:16])
		fmt.Printf("  [留底备份] 远端旧版 xnlh-real -> %s\n", bakPath)
		runner.RunSSH(fmt.Sprintf("cp -f /opt/xnlh/bin/xnlh-real %s", bakPath))
	}

	fmt.Println("  [Upload] 传输 xnlh-real 至 /opt/xnlh/bin/xnlh-real.tmp...")
	if err := runner.RunSCP(localBin, "/opt/xnlh/bin/xnlh-real.tmp"); err != nil {
		return fmt.Errorf("上传 xnlh-real 失败: %w", err)
	}

	// 校验远端 .tmp sha (替换前校验，保证原子替换产物 100% 完整)
	verifySha, err := runner.RunSSH("sha256sum /opt/xnlh/bin/xnlh-real.tmp | cut -d' ' -f1")
	if err != nil || strings.TrimSpace(verifySha) != shaReal {
		return fmt.Errorf("远端 xnlh-real.tmp SHA256 校验不匹配 (local=%s, remote=%s, err=%v)", shaReal[:16], strings.TrimSpace(verifySha), err)
	}
	fmt.Printf("  [OK] 远端 xnlh-real.tmp SHA256 校验强一致: %s\n", shaReal[:16])

	if _, err := runner.RunSSH("chmod +x /opt/xnlh/bin/xnlh-real.tmp && mv -f /opt/xnlh/bin/xnlh-real.tmp /opt/xnlh/bin/xnlh-real"); err != nil {
		return fmt.Errorf("替换 xnlh-real 失败: %w", err)
	}

	// 4. 处理 xnlh-ops 留底与替换 (若有)
	if hasOps {
		oldOpsSha, _ := runner.RunSSH("sha256sum /opt/xnlh/bin/xnlh-ops 2>/dev/null | cut -d' ' -f1")
		oldOpsSha = strings.TrimSpace(oldOpsSha)
		if oldOpsSha != "" && len(oldOpsSha) >= 16 {
			bakPath := fmt.Sprintf("/opt/xnlh/bin/xnlh-ops.bak-%s", oldOpsSha[:16])
			fmt.Printf("  [留底备份] 远端旧版 xnlh-ops -> %s\n", bakPath)
			runner.RunSSH(fmt.Sprintf("cp -f /opt/xnlh/bin/xnlh-ops %s", bakPath))
		}

		fmt.Println("  [Upload] 传输 xnlh-ops 至 /opt/xnlh/bin/xnlh-ops.tmp...")
		if err := runner.RunSCP(localOpsBin, "/opt/xnlh/bin/xnlh-ops.tmp"); err != nil {
			return fmt.Errorf("上传 xnlh-ops 失败: %w", err)
		}
		verifyOpsSha, err := runner.RunSSH("sha256sum /opt/xnlh/bin/xnlh-ops.tmp | cut -d' ' -f1")
		if err != nil || strings.TrimSpace(verifyOpsSha) != shaOps {
			return fmt.Errorf("远端 xnlh-ops.tmp SHA256 校验不匹配 (local=%s, remote=%s, err=%v)", shaOps[:16], strings.TrimSpace(verifyOpsSha), err)
		}
		if _, err := runner.RunSSH("chmod +x /opt/xnlh/bin/xnlh-ops.tmp && mv -f /opt/xnlh/bin/xnlh-ops.tmp /opt/xnlh/bin/xnlh-ops"); err != nil {
			return fmt.Errorf("替换 xnlh-ops 失败: %w", err)
		}
		fmt.Printf("  [OK] 远端 xnlh-ops SHA256 校验强一致: %s\n", shaOps[:16])
	}

	return nil
}

// RunDeploy 执行代码/二进制部署完整流程
func RunDeploy(cfg *config.Config, opts DeployOptions) (int, error) {
	root := cfg.ProjectRoot

	// 1. 构建与扫描清单
	plan, err := CollectManifest(root)
	if err != nil {
		fmt.Fprintf(os.Stderr, "!! 构建部署清单失败: %v\n", err)
		return 1, err
	}

	// 2. 本地断链核查 (只要有一个文件不存在，立即以 [MISSING] 拦截退出)
	fmt.Println("=== XNLH Deploy Plan ===")
	for _, it := range plan {
		fullPath := filepath.Join(root, filepath.FromSlash(it.LocalPath))
		if _, err := os.Stat(fullPath); os.IsNotExist(err) {
			fmt.Printf("  [MISSING] %s\n", it.LocalPath)
			return 1, fmt.Errorf("本地文件缺失: %s", it.LocalPath)
		}
		fmt.Printf("  upload %s -> %s/%s\n", it.LocalPath, DefaultRemoteRoot, it.RemoteDir)
	}

	fmt.Println("  server: rm __pycache__, restart xnlh-real + xnlh-dashboard")
	fmt.Printf("  verify: MD5 x%d\n", len(plan))

	if opts.DryRun {
		if opts.Binary {
			runner := NewSSHRunner()
			if err := DeployBinary(root, runner, opts); err != nil {
				return 1, err
			}
		}
		fmt.Println("(dry-run, 未执行)")
		return 0, nil
	}

	// 3. 脏树防护
	if err := CheckDirtyInputs(root, opts.AllowDirty); err != nil {
		fmt.Fprintf(os.Stderr, "!! %v\n", err)
		return 6, err
	}

	// 4. SSH 连通性与代理端口探测
	runner := NewSSHRunner()
	if !runner.PickProxy() {
		return 2, fmt.Errorf("代理探测失败")
	}

	// 5. 增量打包并上传解包
	tarPath, err := PackManifestTarGz(root, plan)
	if err != nil {
		fmt.Fprintf(os.Stderr, "!! 增量补丁打包失败: %v\n", err)
		return 1, err
	}
	defer os.Remove(tarPath)

	fi, _ := os.Stat(tarPath)
	fmt.Printf("  [增量打包] 打包 %d 个文件 -> %s (%d KB)\n", len(plan), tarPath, fi.Size()/1024)

	if err := runner.RunSCP(tarPath, "/tmp/xnlh_inc.tgz"); err != nil {
		fmt.Fprintf(os.Stderr, "!! 增量补丁包上传失败: %v\n", err)
		return 1, err
	}

	if _, err := runner.RunSSH(fmt.Sprintf("tar xzf /tmp/xnlh_inc.tgz -C %s && rm -f /tmp/xnlh_inc.tgz", DefaultRemoteRoot)); err != nil {
		fmt.Fprintf(os.Stderr, "!! 远端解包失败: %v\n", err)
		return 1, err
	}

	// 6. 前置 MD5 批量比对校验 (重启前 fail-closed 防护)
	fmt.Println("=== MD5 校验 ===")
	remoteMap := make(map[string]string)
	var remotePaths []string
	for _, it := range plan {
		remotePath := fmt.Sprintf("%s/%s%s", DefaultRemoteRoot, it.RemoteDir, filepath.Base(it.LocalPath))
		remotePaths = append(remotePaths, remotePath)
	}

	// 分块执行远端 md5sum
	chunkSize := 50
	for i := 0; i < len(remotePaths); i += chunkSize {
		end := i + chunkSize
		if end > len(remotePaths) {
			end = len(remotePaths)
		}
		chunk := remotePaths[i:end]
		cmd := fmt.Sprintf("md5sum %s 2>/dev/null || true", strings.Join(chunk, " "))
		out, err := runner.RunSSH(cmd)
		if err == nil {
			for _, line := range strings.Split(out, "\n") {
				parts := strings.Fields(line)
				if len(parts) >= 2 {
					remoteMap[parts[1]] = parts[0]
				}
			}
		}
	}

	for _, it := range plan {
		fullPath := filepath.Join(root, filepath.FromSlash(it.LocalPath))
		localMD5, err := ComputeMD5(fullPath)
		if err != nil {
			return 1, fmt.Errorf("读取本地 MD5 失败 %s: %w", it.LocalPath, err)
		}

		remotePath := fmt.Sprintf("%s/%s%s", DefaultRemoteRoot, it.RemoteDir, filepath.Base(it.LocalPath))
		remoteMD5, ok := remoteMap[remotePath]
		if !ok {
			// 单独重试一次
			singleOut, _ := runner.RunSSH(fmt.Sprintf("md5sum %s", remotePath))
			parts := strings.Fields(singleOut)
			if len(parts) >= 1 {
				remoteMD5 = parts[0]
			}
		}

		match := "OK"
		if remoteMD5 != localMD5 {
			match = "MISMATCH"
		}
		fmt.Printf("  [%s] %s\n", match, it.LocalPath)
		if match != "OK" {
			fmt.Printf("!! MD5 MISMATCH for %s: 本地=%s 远端=%s — 中止: 不重启服务 (fail-closed)\n", it.LocalPath, localMD5, remoteMD5)
			return 1, fmt.Errorf("MD5 不一致: %s", it.LocalPath)
		}
	}

	// 7. 清除 pycache
	runner.RunSSH(fmt.Sprintf("rm -rf %s/quant/trading/__pycache__ %s/quant/data/__pycache__", DefaultRemoteRoot, DefaultRemoteRoot))

	// 8. 二进制部署 (若指定 --binary)
	if opts.Binary {
		if err := DeployBinary(root, runner, opts); err != nil {
			fmt.Fprintf(os.Stderr, "!! 二进制部署失败: %v\n", err)
			return 1, err
		}
	}

	// 9. 更新 Crontab (若指定 --install-cron)
	if opts.InstallCron {
		fmt.Println("  [cron] 检查并更新远端 crontab 任务...")
		cronUpdateCmd := fmt.Sprintf("(crontab -l 2>/dev/null | grep -vF 'check_breadth.py' | grep -vF 'breadth'; echo '%s') | crontab -", CronBreadth)
		if _, err := runner.RunSSH(cronUpdateCmd); err != nil {
			fmt.Printf("!! 更新 crontab 失败: %v\n", err)
		} else {
			fmt.Println("  [cron] crontab 更新完成: 已配置每日 07:15 UTC 面包度拉新与落库")
		}
	}

	// 10. 服务重启
	services := append([]string{}, DefaultServices...)
	if opts.NoRestart {
		services = nil
		fmt.Println("  [--no-restart] 跳过全部服务重启")
	} else if opts.NoRestartReal {
		var filtered []string
		for _, s := range services {
			if s != "xnlh-real" {
				filtered = append(filtered, s)
			}
		}
		services = filtered
		fmt.Printf("  [--no-restart-real] 仅重启除 xnlh-real 外的服务: %s\n", strings.Join(services, ", "))
	}

	if len(services) > 0 {
		fmt.Printf("  [Restart] 正在重启服务: %s...\n", strings.Join(services, ", "))
		restartCmd := fmt.Sprintf("sudo systemctl restart %s", strings.Join(services, " "))
		if _, err := runner.RunSSH(restartCmd); err != nil {
			fmt.Fprintf(os.Stderr, "!! 服务重启异常: %v\n", err)
			return 1, err
		}
	}

	fmt.Println("=== 完成 ===")
	fmt.Println("RESULT: SUCCESS")
	fmt.Println("建议: tail -f /opt/xnlh/data/logs/trading.log 观察 1-2 个周期")
	return 0, nil
}
