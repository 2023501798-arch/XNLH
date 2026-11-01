package ops

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"
)

// WorkspaceOptions only selects local inputs; it never loads account/SSH configuration.
type WorkspaceOptions struct{ Root, Python, DataDir, TargetDir string }
type WorkspaceItem struct {
	ID     string `json:"id"`
	Name   string `json:"name"`
	Status string `json:"status"`
	Path   string `json:"path,omitempty"`
	Detail string `json:"detail"`
	Action string `json:"action,omitempty"`
}
type WorkspaceReport struct {
	Scope            string          `json:"scope"`
	CheckedAtUTC     string          `json:"checked_at_utc"`
	Root             string          `json:"root"`
	Ready            bool            `json:"ready"`
	FinancialChecked bool            `json:"financial_checked"`
	BuildVerified    bool            `json:"build_verified"`
	Items            []WorkspaceItem `json:"items"`
}

// InspectWorkspace checks presence and dependency metadata, not database contents or build provenance.
// It performs no installation, linking, directory creation, network request or credential loading.
func InspectWorkspace(ctx context.Context, opts WorkspaceOptions) (WorkspaceReport, error) {
	root, err := workspaceRoot(opts.Root)
	if err != nil {
		return WorkspaceReport{}, err
	}
	report := WorkspaceReport{Scope: "local_workspace", CheckedAtUTC: time.Now().UTC().Format("2006-01-02 15:04:05"), Root: root, Ready: true, Items: []WorkspaceItem{}}
	add := func(item WorkspaceItem) {
		report.Items = append(report.Items, item)
		if item.Status == "FAIL" {
			report.Ready = false
		}
	}
	for _, name := range []string{"go", "cargo", "rustc"} {
		path, err := exec.LookPath(name)
		item := WorkspaceItem{ID: "tool." + name, Name: name + " 工具", Status: "OK", Path: path, Detail: "已找到可执行文件（未运行或下载工具链）"}
		if err != nil {
			item.Status = "FAIL"
			item.Detail = "PATH 中没有可用工具"
			item.Action = "安装/选择项目已有的 " + name + " 工具链，再检查 PATH"
		}
		add(item)
	}
	py := opts.Python
	if py == "" {
		py = os.Getenv("VIRTUAL_ENV")
		if py != "" {
			py = filepath.Join(py, "bin", "python")
		} else {
			py = "python"
			if _, err := exec.LookPath(py); err != nil {
				py = "python3"
			}
		}
	}
	if strings.ContainsRune(py, filepath.Separator) && !filepath.IsAbs(py) {
		py = filepath.Join(root, py)
	}
	runtime, err := workspacePythonMetadata(ctx, py, root)
	pythonItem := WorkspaceItem{ID: "python.runtime", Name: "Python 解释器", Status: "OK", Path: py}
	if err != nil {
		pythonItem.Status = "FAIL"
		pythonItem.Detail = err.Error()
		pythonItem.Action = "用 --python 显式选择项目虚拟环境的解释器"
	} else {
		pythonItem.Path = runtime.Executable
		pythonItem.Detail = "Python " + runtime.Version + "；隔离模式读取依赖元数据，不导入项目"
	}
	add(pythonItem)
	reqPath := filepath.Join(root, "quant", "requirements.txt")
	dependencyItem := WorkspaceItem{ID: "python.dependencies", Name: "Python 依赖", Path: reqPath, Status: "FAIL", Action: shellWord(py) + " -m pip install -r " + shellWord(reqPath) + "（人工确认后执行）"}
	if err != nil {
		dependencyItem.Detail = "解释器未通过，未验证依赖"
	} else {
		dependencyItem.Status, dependencyItem.Detail = workspaceDependencies(reqPath, runtime.Distributions)
		if dependencyItem.Status == "OK" {
			dependencyItem.Action = ""
		}
	}
	add(dependencyItem)
	data := opts.DataDir
	if data == "" {
		data = os.Getenv("XNLH_DATA_DIR")
	}
	if data == "" {
		data = filepath.Join(root, "data")
	}
	data = workspacePath(root, data)
	target := opts.TargetDir
	if target != "" {
		target = workspacePath(root, target)
	} else if configured := os.Getenv("CARGO_TARGET_DIR"); configured != "" {
		target = workspacePath(filepath.Join(root, "quant-rs"), configured)
	} else {
		target = filepath.Join(root, "quant-rs", "target")
	}
	for _, asset := range []struct {
		id, name, path       string
		executable, optional bool
	}{
		{"data.trading", "交易库文件", filepath.Join(data, "trading_log.db"), false, false},
		{"data.alpha", "引擎行情库文件", filepath.Join(data, "alpha_os.db"), false, false},
		{"data.history", "选股历史库文件", filepath.Join(data, "hyperliquid_1h.db"), false, false},
		{"data.universe", "选股宇宙库文件", filepath.Join(root, "quant", "universe", "universe.db"), false, false},
		{"artifact.ops", "Rust ops 产物", filepath.Join(target, "release", "xnlh-ops"), true, false},
		{"artifact.backtest", "Rust 回测产物", filepath.Join(target, "release", "backtest-cli"), true, false},
		{"artifact.real", "Rust real 产物", filepath.Join(target, "release", "xnlh-real"), true, true},
	} {
		item := workspaceFile(asset.id, asset.name, asset.path, asset.executable)
		if item.Status == "FAIL" {
			if asset.executable {
				item.Action = "核对 --target-dir/CARGO_TARGET_DIR 与 cargo 配置；在 quant-rs 中按需要构建对应 release 产物"
			} else {
				item.Action = "显式选择已有离线数据目录（--data-dir）；宇宙库沿当前工作区 quant/universe/universe.db；工具不会建库或建立软链"
			}
			if asset.optional {
				item.Status = "WARN"
				item.Detail += "；不阻断本地门禁输入准备，发布前另行构建核验"
			}
		}
		add(item)
	}
	return report, nil
}

func workspaceRoot(selected string) (string, error) {
	if selected != "" {
		root, err := filepath.Abs(selected)
		if err != nil {
			return "", err
		}
		if !workspaceRootMarkers(root) {
			return "", fmt.Errorf("--root %s 缺少 quant-go/go.mod、quant-rs/Cargo.toml 或 contracts/manifest.json", root)
		}
		return root, nil
	}
	root, err := os.Getwd()
	if err != nil {
		return "", err
	}
	for {
		if workspaceRootMarkers(root) {
			return root, nil
		}
		parent := filepath.Dir(root)
		if parent == root {
			return "", fmt.Errorf("当前目录不在 XNLH 工作区内，请用 --root 指定项目")
		}
		root = parent
	}
}
func workspaceRootMarkers(root string) bool {
	for _, p := range []string{"quant-go/go.mod", "quant-rs/Cargo.toml", "contracts/manifest.json"} {
		s, err := os.Stat(filepath.Join(root, p))
		if err != nil || !s.Mode().IsRegular() {
			return false
		}
	}
	return true
}
func workspacePath(root, path string) string {
	if filepath.IsAbs(path) {
		return filepath.Clean(path)
	}
	return filepath.Join(root, path)
}
func workspaceFile(id, name, path string, executable bool) WorkspaceItem {
	item := WorkspaceItem{ID: id, Name: name, Path: path, Status: "OK", Detail: "非空普通文件可见（只查元数据，未核内容/时效）"}
	st, err := os.Stat(path)
	switch {
	case err != nil:
		item.Status = "FAIL"
		item.Detail = "文件不可用：" + err.Error()
	case !st.Mode().IsRegular():
		item.Status = "FAIL"
		item.Detail = "路径不是普通文件"
	case st.Size() == 0:
		item.Status = "FAIL"
		item.Detail = "文件为 0 字节"
	case executable && st.Mode().Perm()&0111 == 0:
		item.Status = "FAIL"
		item.Detail = "产物没有执行权限"
	case executable:
		item.Detail = "可执行产物存在（未核对构建源码版本）"
	}
	return item
}
func shellWord(s string) string { return "'" + strings.ReplaceAll(s, "'", "'\"'\"'") + "'" }

type workspacePythonInfo struct {
	Executable    string              `json:"executable"`
	Version       string              `json:"version"`
	Distributions map[string][]string `json:"distributions"`
}

// -I -B -S avoids PYTHONPATH, bytecode writes, .pth hooks and sitecustomize.
// Only stdlib metadata readers inspect installed package records; project/dependency code is not imported.
const workspacePythonProbe = `import importlib.metadata as md
import json, os, platform, re, sys, sysconfig
prefix = os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))
venv_config = os.path.join(prefix, 'pyvenv.cfg')
paths = []
if os.path.isfile(venv_config):
    paths = [os.path.join(prefix, 'lib', 'python%d.%d' % sys.version_info[:2], 'site-packages'), os.path.join(prefix, 'lib64', 'python%d.%d' % sys.version_info[:2], 'site-packages')]
    with open(venv_config, encoding='utf-8') as f:
        include_system = any(key.strip().lower() == 'include-system-site-packages' and value.strip().lower() == 'true' for key, sep, value in (line.partition('=') for line in f) if sep)
    if include_system:
        paths += [sysconfig.get_path('purelib', vars={'base': sys.base_prefix, 'platbase': sys.base_exec_prefix}), sysconfig.get_path('platlib', vars={'base': sys.base_prefix, 'platbase': sys.base_exec_prefix})]
else:
    paths = [sysconfig.get_path('purelib'), sysconfig.get_path('platlib')]
versions = {}
for distribution in md.distributions(path=list(dict.fromkeys(paths))):
    name = re.sub(r'[-_.]+', '-', distribution.metadata.get('Name', '').lower())
    if name:
        values = versions.setdefault(name, [])
        if distribution.version not in values:
            values.append(distribution.version)
print(json.dumps({'executable': sys.executable, 'version': platform.python_version(), 'distributions': versions}))
`

func workspacePythonMetadata(ctx context.Context, python, root string) (workspacePythonInfo, error) {
	var info workspacePythonInfo
	// Bound a broken interpreter while also honoring a shorter caller deadline.
	probeCtx, cancel := context.WithTimeout(ctx, 5*time.Second)
	defer cancel()
	cmd := exec.CommandContext(probeCtx, python, "-I", "-B", "-S", "-c", workspacePythonProbe)
	cmd.Dir = root
	cmd.WaitDelay = 100 * time.Millisecond
	out, err := cmd.Output()
	if err != nil {
		if probeCtx.Err() != nil {
			return info, fmt.Errorf("解释器检查中止：%w", probeCtx.Err())
		}
		return info, fmt.Errorf("解释器无法执行：%w", err)
	}
	if err = json.Unmarshal(out, &info); err != nil {
		return info, fmt.Errorf("解释器未返回有效检查结果")
	}
	if info.Executable == "" || !regexp.MustCompile(`^3\.[0-9]+\.[0-9]+([a-zA-Z0-9.+-]*)$`).MatchString(info.Version) || info.Distributions == nil {
		return info, fmt.Errorf("解释器结果缺失或不是 Python 3")
	}
	return info, nil
}
func workspaceDependencies(path string, versions map[string][]string) (string, string) {
	data, err := os.ReadFile(path)
	if err != nil {
		return "FAIL", "无法读取依赖清单：" + err.Error()
	}
	pinned := regexp.MustCompile(`^([A-Za-z0-9][A-Za-z0-9._-]*)==([^[:space:];]+)$`)
	var issues []string
	count := 0
	for n, line := range strings.Split(string(data), "\n") {
		line = strings.TrimSpace(strings.SplitN(line, "#", 2)[0])
		if line == "" {
			continue
		}
		fields := pinned.FindStringSubmatch(line)
		if fields == nil {
			issues = append(issues, fmt.Sprintf("第%d行不是受支持的固定版本声明，请人工核对", n+1))
			continue
		}
		count++
		name := strings.ToLower(fields[1])
		name = regexp.MustCompile(`[-_.]+`).ReplaceAllString(name, "-")
		actual := versions[name]
		if len(actual) != 1 || actual[0] != fields[2] {
			issues = append(issues, fields[1]+" 需要 "+fields[2]+"，实际 "+fmt.Sprint(actual))
		}
	}
	if count == 0 {
		issues = append(issues, "没有可核对的固定版本依赖")
	}
	if len(issues) > 0 {
		sort.Strings(issues)
		return "FAIL", strings.Join(issues, "；")
	}
	return "OK", fmt.Sprintf("%d 项固定版本元数据吻合（未执行导入/测试）", count)
}
