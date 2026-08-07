#!/usr/bin/env python3
"""
sweep_temp_scripts.py — 临时脚本自动归档工具
================================================
扫描 scripts/ 目录下 _ 前缀的 .py 文件, 修改时间超过 7 天的移入 scripts/archive_YYYYMMDD/。
扫描 research/ 目录下 test_*.py 文件, 修改时间超过 30 天的移入 research/archive/。
输出清理报告。

用法: python scripts/sweep_temp_scripts.py [--dry-run]
"""
import os
import shutil
import time
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(BASE_DIR, 'scripts')
RESEARCH_DIR = os.path.join(BASE_DIR, 'research')

SCRIPTS_MAX_AGE_DAYS = 7
RESEARCH_MAX_AGE_DAYS = 30


def get_file_age_days(filepath):
    """返回文件最后修改时间距今天数。"""
    mtime = os.path.getmtime(filepath)
    return (time.time() - mtime) / 86400


def sweep_scripts_dir(dry_run=False):
    """扫描 scripts/ 下 _ 前缀 .py 文件, 超龄的移入 archive。"""
    moved = []
    if not os.path.isdir(SCRIPTS_DIR):
        return moved

    for fname in os.listdir(SCRIPTS_DIR):
        if not fname.startswith('_') or not fname.endswith('.py'):
            continue
        fpath = os.path.join(SCRIPTS_DIR, fname)
        if not os.path.isfile(fpath):
            continue

        age = get_file_age_days(fpath)
        if age < SCRIPTS_MAX_AGE_DAYS:
            continue

        archive_name = f'archive_{datetime.now().strftime("%Y%m%d")}'
        archive_dir = os.path.join(SCRIPTS_DIR, archive_name)
        os.makedirs(archive_dir, exist_ok=True)

        dst = os.path.join(archive_dir, fname)
        if dry_run:
            print(f'  [DRY-RUN] Would move: scripts/{fname} → scripts/{archive_name}/{fname} (age: {age:.0f}d)')
        else:
            shutil.move(fpath, dst)
            print(f'  [MOVED] scripts/{fname} → scripts/{archive_name}/{fname} (age: {age:.0f}d)')
        moved.append(fname)

    return moved


def sweep_research_dir(dry_run=False):
    """扫描 research/ 下 test_*.py 文件, 超龄的移入 research/archive/。"""
    moved = []
    if not os.path.isdir(RESEARCH_DIR):
        return moved

    archive_dir = os.path.join(RESEARCH_DIR, 'archive')
    os.makedirs(archive_dir, exist_ok=True)

    for fname in os.listdir(RESEARCH_DIR):
        if not fname.startswith('test_') or not fname.endswith('.py'):
            continue
        fpath = os.path.join(RESEARCH_DIR, fname)
        if not os.path.isfile(fpath):
            continue

        age = get_file_age_days(fpath)
        if age < RESEARCH_MAX_AGE_DAYS:
            continue

        dst = os.path.join(archive_dir, fname)
        if dry_run:
            print(f'  [DRY-RUN] Would move: research/{fname} → research/archive/{fname} (age: {age:.0f}d)')
        else:
            shutil.move(fpath, dst)
            print(f'  [MOVED] research/{fname} → research/archive/{fname} (age: {age:.0f}d)')
        moved.append(fname)

    return moved


def main():
    import sys
    dry_run = '--dry-run' in sys.argv

    print('=' * 60)
    print('XNLH 临时脚本归档工具')
    print(f'模式: {"DRY-RUN (不实际移动)" if dry_run else "EXECUTE"}')
    print(f'Scripts/ 阈值: {SCRIPTS_MAX_AGE_DAYS} 天')
    print(f'Research/ 阈值: {RESEARCH_MAX_AGE_DAYS} 天')
    print('=' * 60)
    print()

    print('[1/2] 扫描 scripts/ ...')
    scripts_moved = sweep_scripts_dir(dry_run)
    if not scripts_moved:
        print('  无需归档的文件。')
    print()

    print('[2/2] 扫描 research/ ...')
    research_moved = sweep_research_dir(dry_run)
    if not research_moved:
        print('  无需归档的文件。')
    print()

    total = len(scripts_moved) + len(research_moved)
    print('=' * 60)
    print(f'清理报告: 共 {"归档" if not dry_run else "标记"} {total} 个文件')
    print(f'  scripts/:  {len(scripts_moved)}')
    print(f'  research/: {len(research_moved)}')
    print('=' * 60)


if __name__ == '__main__':
    main()
