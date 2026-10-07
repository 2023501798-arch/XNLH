package ops

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func findProjectRoot(t *testing.T) string {
	wd, err := os.Getwd()
	if err != nil {
		t.Fatalf("无法获取当前路径: %v", err)
	}
	dir := wd
	for i := 0; i < 5; i++ {
		if _, err := os.Stat(filepath.Join(dir, "quant")); err == nil {
			return dir
		}
		parent := filepath.Dir(dir)
		if parent == dir {
			break
		}
		dir = parent
	}
	t.Fatalf("未找到项目根目录 (含 quant/)，当前位于 %s", wd)
	return ""
}

func TestCollectManifest(t *testing.T) {
	root := findProjectRoot(t)
	plan, err := CollectManifest(root)
	if err != nil {
		t.Fatalf("CollectManifest 报错: %v", err)
	}

	// T-OPS-18 (2026-10-07): 71 → 70 — quant/run_real.py 已归档至
	// archive/legacy/ 并从静态登记清单移除。该计数是"Python deploy.py 与 Go
	// 清单 100% 同源"不变量的守门值, 改清单必须同步改这里, 否则 GO 门禁红。
	if len(plan) != 70 {
		t.Errorf("期望清单包含 70 个条目，实际得到 %d 个", len(plan))
	}

	// T-OPS-18: 归档文件绝不回路部署清单 (防复活)
	for _, it := range plan {
		if strings.Contains(it.LocalPath, "archive/") || strings.Contains(it.LocalPath, "legacy/") {
			t.Errorf("归档路径出现在部署清单中: %s", it.LocalPath)
		}
	}

	// T-OPS-18 (2026-10-07 新增): 清单里每个文件必须真实存在。
	// 这是本次事故的直接守门 — `862f1f1` 删了 quant/run_real.py 却漏改 Go 清单,
	// 直到这里才以 stat 失败的形式暴露 (GO 门禁红 + `xnlh-ctl deploy` 失效)。
	// 只查计数是不够的 (70 这个数字本身可能是"少一个也对"), 逐个 stat 才堵得住。
	for _, it := range plan {
		p := filepath.Join(root, filepath.FromSlash(it.LocalPath))
		if _, err := os.Stat(p); err != nil {
			t.Errorf("部署清单引用不存在的文件: %s (%v)", it.LocalPath, err)
		}
	}

	// 检查不可包含 .db 或 .env
	for _, it := range plan {
		if strings.HasSuffix(it.LocalPath, ".db") || strings.HasSuffix(it.LocalPath, ".env") {
			t.Errorf("非法敏感/数据文件出现在清单中: %s", it.LocalPath)
		}
	}

	// 检查关键核心文件存在性 (选股管线 + 看板 + 必要依赖)
	mustHave := []string{
		"quant/universe/run_daily.py",
		"quant/backtest/engine.py",
		"quant/backtest/presets.py",
		"quant/dashboard/app.py",
		"quant/dashboard/static/manifest.json",
		"quant/requirements.txt",
		"quant/data/hl_meta.json",
	}

	// 检查瘦身剔除的文件绝对不可出现 (4.4MB 视频、回测冗余、测试网脚本、core 框架)
	mustNotHave := []string{
		"quant/dashboard/static/video/wallpaper.mp4",
		"quant/scripts/_server_migrate.py",
		"quant/scripts/testnet_rehearsal_hl.py",
		"quant/scripts/deploy.py",
		"quant/core/rust_accel.py",
	}

	planMap := make(map[string]string)
	for _, it := range plan {
		planMap[it.LocalPath] = it.RemoteDir
	}

	for _, k := range mustHave {
		if _, ok := planMap[k]; !ok {
			t.Errorf("清单缺失关键文件: %s", k)
		}
	}
	for _, k := range mustNotHave {
		if _, ok := planMap[k]; ok {
			t.Errorf("已瘦身剔除的文件不应出现在清单中: %s", k)
		}
	}
}

func TestComputeMD5AndSHA256(t *testing.T) {
	tmp, err := os.CreateTemp("", "test_hash_*.txt")
	if err != nil {
		t.Fatalf("创建临时文件失败: %v", err)
	}
	defer os.Remove(tmp.Name())

	content := "hello xnlh deploy test"
	tmp.WriteString(content)
	tmp.Close()

	md5Val, err := ComputeMD5(tmp.Name())
	if err != nil {
		t.Fatalf("ComputeMD5 失败: %v", err)
	}
	if len(md5Val) != 32 {
		t.Errorf("MD5 长度不合规: %s", md5Val)
	}

	shaVal, err := ComputeSHA256(tmp.Name())
	if err != nil {
		t.Fatalf("ComputeSHA256 失败: %v", err)
	}
	if len(shaVal) != 64 {
		t.Errorf("SHA256 长度不合规: %s", shaVal)
	}
}

func TestPackManifestTarGz(t *testing.T) {
	root := findProjectRoot(t)
	// 取前 3 个项目测试打包
	// T-OPS-18 (2026-10-07): 原用 quant/run_real.py 作第三个样本, 该文件已归档至
	// archive/legacy/ — 本地不存在导致 PackManifestTarGz stat 失败 (GO 门禁红)。
	// 换成同目录的另一个真实文件, 保持"跨两个 RemoteDir"的覆盖意图。
	testItems := []DeployItem{
		{LocalPath: "quant/requirements.txt", RemoteDir: "quant/"},
		{LocalPath: "quant/hl/__init__.py", RemoteDir: "quant/hl/"},
	}

	tarPath, err := PackManifestTarGz(root, testItems)
	if err != nil {
		t.Fatalf("PackManifestTarGz 失败: %v", err)
	}
	defer os.Remove(tarPath)

	fi, err := os.Stat(tarPath)
	if err != nil || fi.Size() == 0 {
		t.Errorf("生成的 tar.gz 文件无效或大小为 0")
	}
}
