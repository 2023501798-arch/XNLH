"""
面板静态资源双源镜像自动同步工具 (Python Flask ↔ Go 静态资产)
============================================================
背景:
  系统历史原因导致面板存在两套同源静态副本:
    1. Python 现役服务: quant/dashboard/
    2. Go 外测镜像:     quant-go/pkg/serve/assets/
  两端 templates/terminal_v6.html, static/js/panel.js, static/css/panel.css
  必须保持 SHA256 100% 逐字节一致。本工具实现一键安全双向同步与防腐比对。

用法:
  python quant/scripts/sync_assets.py         # 自动将最新修改的一端同步至另一端
  python quant/scripts/sync_assets.py --check # 只读检查同源性 (退出码 0 为一致, 1 为漂移)
"""
import hashlib
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY_DIR = ROOT / 'quant' / 'dashboard'
GO_DIR = ROOT / 'quant-go' / 'pkg' / 'serve' / 'assets'

ASSET_PAIRS = [
    ('templates/terminal_v6.html', 'templates/terminal_v6.html'),
    ('static/js/panel.js', 'static/js/panel.js'),
    ('static/css/panel.css', 'static/css/panel.css'),
]


def sha256_file(path: Path) -> str:
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def check_assets(verbose=True) -> bool:
    all_matched = True
    for rel_py, rel_go in ASSET_PAIRS:
        f_py = PY_DIR / rel_py
        f_go = GO_DIR / rel_go
        if not f_py.exists() or not f_go.exists():
            if verbose:
                print(f"[MISSING] {rel_py}: py_exists={f_py.exists()}, go_exists={f_go.exists()}")
            all_matched = False
            continue
        h_py = sha256_file(f_py)
        h_go = sha256_file(f_go)
        if h_py != h_go:
            if verbose:
                print(f"[DRIFT] {rel_py}: py={h_py[:12]} != go={h_go[:12]}")
            all_matched = False
        else:
            if verbose:
                print(f"[MATCH] {rel_py}: {h_py[:12]}")
    return all_matched


def sync_assets():
    print(f"正在同步面板前端资产 (Python: {PY_DIR.relative_to(ROOT)} ↔ Go: {GO_DIR.relative_to(ROOT)})")
    synced_count = 0
    for rel_py, rel_go in ASSET_PAIRS:
        f_py = PY_DIR / rel_py
        f_go = GO_DIR / rel_go
        if not f_py.exists() and not f_go.exists():
            continue
        if not f_py.exists():
            f_py.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f_go, f_py)
            print(f"  [CREATE] {rel_py} (从 Go 端补全)")
            synced_count += 1
            continue
        if not f_go.exists():
            f_go.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f_py, f_go)
            print(f"  [CREATE] {rel_go} (从 Python 端补全)")
            synced_count += 1
            continue

        h_py = sha256_file(f_py)
        h_go = sha256_file(f_go)
        if h_py == h_go:
            continue

        mtime_py = f_py.stat().st_mtime
        mtime_go = f_go.stat().st_mtime

        if mtime_py >= mtime_go:
            shutil.copy2(f_py, f_go)
            print(f"  [SYNC -> GO] {rel_py} (Python 较新: {sha256_file(f_go)[:12]})")
        else:
            shutil.copy2(f_go, f_py)
            print(f"  [SYNC -> PY] {rel_go} (Go 较新: {sha256_file(f_py)[:12]})")
        synced_count += 1

    if synced_count == 0:
        print("  所有前端资产均已 100% 同步对齐，无需操作。")
    else:
        print(f"  同步完成: 已对齐 {synced_count} 个文件。")


if __name__ == '__main__':
    if '--check' in sys.argv:
        ok = check_assets(verbose=True)
        sys.exit(0 if ok else 1)
    sync_assets()
