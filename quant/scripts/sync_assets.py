"""
面板静态资源双源镜像同步工具 (Python Flask ↔ Go 静态资产)
============================================================
背景契约:
  系统历史原因导致面板存在两套同源静态副本:
    1. Python 现役服务: quant/dashboard/
    2. Go 外测镜像:     quant-go/pkg/serve/assets/
  两端 templates/terminal_v6.html, static/js/panel.js, static/css/panel.css
  必须保持 SHA256 100% 逐字节一致。

安全防腐约束:
  1. 严禁基于文件修改时间 (mtime) 隐式双向覆盖：文件系统时间戳极易因 Git checkout、
     编辑器保存或临时 touch 发生意外倒挂，导致陈旧代码反向覆盖最新正确代码。
  2. 同步必须显式指定单向基准 (--to-go 或 --to-py)。
  3. 严禁缺失静默逃逸：任一文件在两端均缺失或源端缺失时，必须显式报错并以非零码退出，
     绝不可假报“全部同步成功”。

用法:
  python quant/scripts/sync_assets.py --check               # 只读比对两端同源性 (0: 一致, 1: 漂移/缺失)
  python quant/scripts/sync_assets.py --to-go (或 --from-py) # 以 Python 为权威源，单向覆盖同步至 Go 镜像
  python quant/scripts/sync_assets.py --to-py (或 --from-go) # 以 Go 为权威源，单向覆盖同步至 Python 现役服务
"""
from __future__ import annotations

import argparse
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
    """计算单个文件的 SHA256 十六进制摘要。"""
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def check_assets(py_dir: Path = PY_DIR, go_dir: Path = GO_DIR, verbose: bool = True) -> bool:
    """
    检查所有资产文件在 Python 与 Go 两端的同源性。
    若任一文件在任一端缺失，或哈希不一致，均判定为不通过并返回 False。
    """
    all_matched = True
    for rel_py, rel_go in ASSET_PAIRS:
        f_py = py_dir / rel_py
        f_go = go_dir / rel_go

        # 边界防御: 严格排查两端文件缺失状态
        if not f_py.exists() and not f_go.exists():
            if verbose:
                print(f"  [MISSING_BOTH] {rel_py}: Python 与 Go 两端文件均缺失！")
            all_matched = False
            continue
        if not f_py.exists():
            if verbose:
                print(f"  [MISSING_PY]   {rel_py}: Python 端缺失 (Go 存在)")
            all_matched = False
            continue
        if not f_go.exists():
            if verbose:
                print(f"  [MISSING_GO]   {rel_go}: Go 端缺失 (Python 存在)")
            all_matched = False
            continue

        h_py = sha256_file(f_py)
        h_go = sha256_file(f_go)
        if h_py != h_go:
            if verbose:
                print(f"  [DRIFT]        {rel_py}: py={h_py[:12]} != go={h_go[:12]}")
            all_matched = False
        else:
            if verbose:
                print(f"  [MATCH]        {rel_py}: {h_py[:12]}")

    return all_matched


def sync_assets(
    direction: str,
    py_dir: Path = PY_DIR,
    go_dir: Path = GO_DIR,
    asset_pairs: list[tuple[str, str]] = ASSET_PAIRS,
    verbose: bool = True,
) -> tuple[bool, int, list[str]]:
    """
    按显式指定的单向基准执行同步。

    参数:
      direction: 'to-go' (Python -> Go) 或 'to-py' (Go -> Python)
      py_dir: Python 前端基路径
      go_dir: Go 镜像基路径
      asset_pairs: 待同步文件对相对路径清单
      verbose: 是否打印详细执行过程

    返回:
      (ok: bool, synced_count: int, errors: list[str])
    """
    if direction == 'to-go':
        src_dir, dst_dir = py_dir, go_dir
        src_name, dst_name = "Python", "Go"
    elif direction == 'to-py':
        src_dir, dst_dir = go_dir, py_dir
        src_name, dst_name = "Go", "Python"
    else:
        raise ValueError(f"无效的同步方向: {direction} (仅允许 'to-go' 或 'to-py')")

    if verbose:
        print(f"正在同步面板前端资产: 基准源 [{src_name}] -> 目标镜像 [{dst_name}]")

    synced_count = 0
    errors: list[str] = []

    for rel_py, rel_go in asset_pairs:
        rel_src = rel_py if direction == 'to-go' else rel_go
        rel_dst = rel_go if direction == 'to-go' else rel_py
        f_src = src_dir / rel_src
        f_dst = dst_dir / rel_dst

        # 边界防御 1: 两端均缺失，属于配置/代码丢失严重事故，决不能假装成功
        if not f_src.exists() and not f_dst.exists():
            err = f"两端均缺失文件: {rel_src} (源端 {src_name} 与目标端 {dst_name} 均不存在)"
            errors.append(err)
            if verbose:
                print(f"  [ERROR] {err}")
            continue

        # 边界防御 2: 作为基准的源端文件不存在，严禁清空目标端或静默忽略
        if not f_src.exists():
            err = f"源端缺失文件: {rel_src} ({src_name} 路径不存在，无法作为同步基准)"
            errors.append(err)
            if verbose:
                print(f"  [ERROR] {err}")
            continue

        h_src = sha256_file(f_src)

        # 目标端已存在且内容一致时跳过复制
        if f_dst.exists():
            h_dst = sha256_file(f_dst)
            if h_src == h_dst:
                if verbose:
                    print(f"  [IDENTICAL] {rel_src} (已对齐 {h_src[:12]})")
                continue

        # 执行覆盖复制并验证写入完整性
        f_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f_src, f_dst)
        h_dst_after = sha256_file(f_dst)
        if h_dst_after != h_src:
            err = f"写入完整性校验失败: {rel_dst} (写入哈希 {h_dst_after[:12]} != 源哈希 {h_src[:12]})"
            errors.append(err)
            if verbose:
                print(f"  [ERROR] {err}")
            continue

        synced_count += 1
        if verbose:
            print(f"  [SYNC -> {dst_name}] {rel_src} ({h_dst_after[:12]})")

    ok = len(errors) == 0
    if verbose:
        if not ok:
            print(f"🚨 同步异常终止: 发生 {len(errors)} 项错误，目标状态未完全一致。")
        elif synced_count == 0:
            print("  所有前端资产已保持 100% 同步，无需执行写入。")
        else:
            print(f"  同步完成: 已对齐 {synced_count} 个文件至 [{dst_name}]。")

    return ok, synced_count, errors


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="面板静态资源双源镜像同步工具 (Python Flask ↔ Go 静态资产)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
注意:
  为防止编辑器保存、Git 变基等导致的 mtime 倒挂误覆盖正确代码，已彻底移除基于 mtime 的隐式判断。
  日常更新 Python 面板后同步至 Go:
    python quant/scripts/sync_assets.py --to-go
  比对两端同源性:
    python quant/scripts/sync_assets.py --check
""",
    )

    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        '--check',
        action='store_true',
        help="只读检查两端同源性 (退出码 0: 一致, 1: 漂移/缺失)",
    )
    mode_group.add_argument(
        '--to-go',
        '--from-py',
        dest='to_go',
        action='store_true',
        help="以 Python (quant/dashboard/) 为基准，单向同步至 Go 镜像",
    )
    mode_group.add_argument(
        '--to-py',
        '--from-go',
        dest='to_py',
        action='store_true',
        help="以 Go (quant-go/pkg/serve/assets/) 为基准，单向同步至 Python 现役服务",
    )
    parser.add_argument(
        '--direction',
        choices=['to-go', 'to-py'],
        help="指定同步方向 ('to-go' 或 'to-py')",
    )

    args = parser.parse_args(argv)

    # 兼容 --direction 传参
    if args.direction == 'to-go':
        if args.to_py:
            parser.error("参数冲突: 不能同时指定 --to-py 与 --direction=to-go")
        args.to_go = True
    elif args.direction == 'to-py':
        if args.to_go:
            parser.error("参数冲突: 不能同时指定 --to-go 与 --direction=to-py")
        args.to_py = True

    # 严格防御: 禁止无参数隐式盲跑
    if not (args.check or args.to_go or args.to_py):
        parser.error(
            "必须显式指定操作模式: --check (只读检查)、--to-go (以 Python 为准同步至 Go) 或 --to-py (以 Go 为准同步至 Python)。\n"
            "   禁止基于文件时间戳 (mtime) 隐式猜测同步方向。"
        )

    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.check:
        ok = check_assets(verbose=True)
        return 0 if ok else 1

    direction = 'to-go' if args.to_go else 'to-py'
    ok, _, _ = sync_assets(direction=direction, verbose=True)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
