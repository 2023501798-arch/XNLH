package ops

import (
	"database/sql"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"

	_ "modernc.org/sqlite"
	"xnlh/ops/pkg/config"
)

// SyncOptions 同步参数
type SyncOptions struct {
	DBType string // "trading", "alpha", "universe", "all" (默认 "trading")
	Backup bool   // 是否在替换前备份本地旧库至 backup/server-<ts>/
}

type syncTarget struct {
	Name       string
	RemotePath string
	LocalPath  string
}

// RunSync 执行云端生产数据库拉取与快照镜像
func RunSync(cfg *config.Config, opts SyncOptions) (int, error) {
	root := cfg.ProjectRoot
	dbType := strings.ToLower(strings.TrimSpace(opts.DBType))
	if dbType == "" {
		dbType = "trading"
	}

	allTargets := map[string]syncTarget{
		"trading": {
			Name:       "trading_log.db",
			RemotePath: "/opt/xnlh/data/trading_log.db",
			LocalPath:  cfg.TradingDBPath,
		},
		"alpha": {
			Name:       "alpha_os.db",
			RemotePath: "/opt/xnlh/data/alpha_os.db",
			LocalPath:  cfg.AlphaOSDBPath,
		},
		"universe": {
			Name:       "universe.db",
			RemotePath: "/opt/xnlh/quant/universe/universe.db",
			LocalPath:  filepath.Join(root, "quant", "universe", "universe.db"),
		},
	}

	var targets []syncTarget
	if dbType == "all" {
		targets = append(targets, allTargets["trading"], allTargets["alpha"], allTargets["universe"])
	} else if t, ok := allTargets[dbType]; ok {
		targets = append(targets, t)
	} else {
		return 1, fmt.Errorf("未知数据库类型: %s (可选: trading, alpha, universe, all)", dbType)
	}

	// Selected trading/alpha paths are shared with readers. Never turn an
	// incomplete Config into an implicit write to the process working directory.
	for _, target := range targets {
		if strings.TrimSpace(target.LocalPath) == "" || strings.IndexByte(target.LocalPath, 0) >= 0 {
			return 1, fmt.Errorf("同步目标 %s 的本地路径无效", target.Name)
		}
	}

	fmt.Printf("=== XNLH 云端数据库同步 (共 %d 个目标) ===\n", len(targets))

	// 1. 探测 SSH 代理
	runner := NewSSHRunner()
	if !runner.PickProxy() {
		return 2, fmt.Errorf("代理探测失败")
	}

	// 2. 准备备份目录 (若需要)
	var backupDir string
	if opts.Backup {
		ts := time.Now().UTC().Format("20060102-150405")
		backupDir = filepath.Join(root, "backup", fmt.Sprintf("server-%s", ts))
		if err := os.MkdirAll(backupDir, 0755); err != nil {
			return 1, fmt.Errorf("创建本地备份目录失败: %w", err)
		}
		fmt.Printf("  [Backup] 本地历史备份目录: %s\n", backupDir)
	}

	// 3. 逐一拉取
	for _, tgt := range targets {
		fmt.Printf("\n--> 处理目标: %s\n", tgt.Name)

		// 3.1 远端执行 sqlite3 .backup 产生事务强一致快照
		remoteTmp := fmt.Sprintf("/tmp/sync_%s_%d.db", strings.TrimSuffix(tgt.Name, ".db"), time.Now().UnixNano())
		backupCmd := fmt.Sprintf("sqlite3 %s \".backup '%s'\"", tgt.RemotePath, remoteTmp)
		fmt.Printf("  [Snapshot] 远端生成事务一致性快照: %s...\n", remoteTmp)
		if _, err := runner.RunSSH(backupCmd); err != nil {
			return 1, fmt.Errorf("远端快照生成失败 (%s): %w", tgt.Name, err)
		}

		// 3.2 拉取至本地临时文件
		localTmp, err := os.CreateTemp("", fmt.Sprintf("xnlh_sync_%s_*.db", strings.TrimSuffix(tgt.Name, ".db")))
		if err != nil {
			runner.RunSSH(fmt.Sprintf("rm -f %s", remoteTmp))
			return 1, fmt.Errorf("创建本地临时文件失败: %w", err)
		}
		localTmpPath := localTmp.Name()
		localTmp.Close()

		fmt.Printf("  [Transfer] 压缩下载至本地临时文件...\n")
		// 复制到本地临时文件：需要通过 RunSCP 下载 (注意：RunSCP 是 local -> remote，这里是反向，所以调用自定义下载)
		if err := runSCPDownload(runner, remoteTmp, localTmpPath); err != nil {
			os.Remove(localTmpPath)
			runner.RunSSH(fmt.Sprintf("rm -f %s", remoteTmp))
			return 1, fmt.Errorf("下载快照失败 (%s): %w", tgt.Name, err)
		}

		// 3.3 立即清理远端临时文件
		runner.RunSSH(fmt.Sprintf("rm -f %s", remoteTmp))

		// 3.4 本地 SQLite 完整性核验
		fmt.Printf("  [Verify] 本地执行 PRAGMA integrity_check...\n")
		if err := VerifySQLiteIntegrity(localTmpPath); err != nil {
			os.Remove(localTmpPath)
			return 1, fmt.Errorf("快照完整性核验失败 (%s): %w", tgt.Name, err)
		}

		// 3.5 若指定 --backup 且本地已有文件，先备份原本地库
		if opts.Backup && fileExists(tgt.LocalPath) {
			bakFile := filepath.Join(backupDir, tgt.Name)
			if err := copyFile(tgt.LocalPath, bakFile); err != nil {
				fmt.Printf("  [WARN] 备份本地旧文件失败: %v\n", err)
			} else {
				fmt.Printf("  [OK] 本地旧文件已备份 -> %s\n", bakFile)
			}
		}

		// 3.6 确保目标本地目录存在并原子替换
		if err := os.MkdirAll(filepath.Dir(tgt.LocalPath), 0755); err != nil {
			os.Remove(localTmpPath)
			return 1, fmt.Errorf("创建本地目标目录失败: %w", err)
		}

		// 跨分区或权限问题时，安全移动或复制替换
		if err := replaceLocalFile(localTmpPath, tgt.LocalPath); err != nil {
			os.Remove(localTmpPath)
			return 1, fmt.Errorf("替换本地数据库失败 (%s): %w", tgt.Name, err)
		}

		fi, _ := os.Stat(tgt.LocalPath)
		fmt.Printf("  [SUCCESS] 已安全同步至 %s (大小: %.2f MB)\n", tgt.LocalPath, float64(fi.Size())/(1024*1024))
	}

	fmt.Println("\n=== 同步全部完成 ===")
	return 0, nil
}

// runSCPDownload 从云端下载文件到本地
func runSCPDownload(runner *SSHRunner, remoteSource, localDest string) error {
	args := []string{
		"-C",
		"-O",
		"-i", runner.KeyPath,
		"-P", runner.Port,
		"-o", "BatchMode=yes",
		"-o", "ServerAliveInterval=15",
		"-o", "ServerAliveCountMax=6",
	}
	if runner.ProxyCmd != "" {
		args = append(args, "-o", fmt.Sprintf("ProxyCommand=%s", runner.ProxyCmd))
	}
	args = append(args, fmt.Sprintf("%s:%s", runner.Host, remoteSource), localDest)

	cmd := exec.Command("scp", args...)
	out, err := cmd.CombinedOutput()
	if err != nil {
		return fmt.Errorf("scp download exit %v: %s", err, strings.TrimSpace(string(out)))
	}
	return nil
}

// VerifySQLiteIntegrity 只读检查 SQLite 数据库完整性
func VerifySQLiteIntegrity(dbPath string) error {
	dsn := fmt.Sprintf("file:%s?mode=ro", filepath.ToSlash(dbPath))
	db, err := sql.Open("sqlite", dsn)
	if err != nil {
		return err
	}
	defer db.Close()

	var res string
	row := db.QueryRow("PRAGMA integrity_check(1);")
	if err := row.Scan(&res); err != nil {
		return fmt.Errorf("query integrity_check 失败: %w", err)
	}

	if res != "ok" {
		return fmt.Errorf("integrity_check 返回异常: %s", res)
	}
	return nil
}

func fileExists(p string) bool {
	fi, err := os.Stat(p)
	return err == nil && !fi.IsDir()
}

func copyFile(src, dst string) error {
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer in.Close()

	out, err := os.Create(dst)
	if err != nil {
		return err
	}
	defer out.Close()

	_, err = io.Copy(out, in)
	return err
}

func replaceLocalFile(src, dst string) error {
	// 尝试直接 Rename (同文件系统原子操作)
	if err := os.Rename(src, dst); err == nil {
		return nil
	}
	// 跨文件系统时回退为 Copy + Remove
	if err := copyFile(src, dst); err != nil {
		return err
	}
	os.Remove(src)
	return nil
}
