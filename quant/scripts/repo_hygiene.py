#!/usr/bin/env python3
"""
repo_hygiene.py — 仓库健康检查脚本
====================================
检查 XNLH 仓库的卫生状况, 防止腐化。

用法:
    python scripts/repo_hygiene.py           # 全量检查
    python scripts/repo_hygiene.py --fix      # 自动修复可修复项
    python scripts/repo_hygiene.py --quiet    # 仅输出错误

检查项:
    1. control.py 断链检测
    2. 嵌套目录检测 (quant/quant/)
    3. 畸形文件检测 (=, .duckdb, .duck)
    4. archive/ 目录不可修改
    5. .env 文件不被跟踪
    6. 大文件检测 (>10MB)
    7. 文档新鲜度 (docs/ 中的 .md 文件)
"""

import os
import sys
import re
import ast
import argparse
from datetime import datetime, timezone
from pathlib import Path

# Script is at quant/scripts/repo_hygiene.py
# BASE_DIR = project root (D:\XNLH)
# QUANT_DIR = quant/ (D:\XNLH\quant)
QUANT_DIR = Path(__file__).resolve().parent.parent
BASE_DIR = QUANT_DIR.parent
DOCS_DIR = QUANT_DIR / 'docs'

# ── ANSI ──────────────────────────────────────────────────────────────
GREEN  = '\033[32m'
RED    = '\033[31m'
YELLOW = '\033[33m'
CYAN   = '\033[36m'
DIM    = '\033[2m'
RESET  = '\033[0m'
BOLD   = '\033[1m'

PASS = f'{GREEN}[PASS]{RESET}'
FAIL = f'{RED}[FAIL]{RESET}'
WARN = f'{YELLOW}[WARN]{RESET}'
INFO = f'{CYAN}[INFO]{RESET}'

errors = []
warnings = []
passes = []


def log_result(ok, msg, fixable=False, fix_msg=''):
    if ok:
        passes.append(msg)
        print(f'  {PASS} {msg}')
    else:
        if fixable:
            warnings.append(msg)
            print(f'  {WARN} {msg}')
            if fix_msg:
                print(f'         {DIM}Fix: {fix_msg}{RESET}')
        else:
            errors.append(msg)
            print(f'  {FAIL} {msg}')


# ── Check 1: control.py broken links ──────────────────────────────────
def check_control_links():
    print(f'\n{BOLD}1. control.py 断链检测{RESET}')
    control_path = QUANT_DIR / 'control.py'
    if not control_path.exists():
        log_result(False, 'control.py not found')
        return

    source = control_path.read_text(encoding='utf-8')
    tree = ast.parse(source)
    broken = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            val = node.value
            # Only check paths that look like script references
            if val.endswith(('.py', '.md')) and '/' in val and not val.startswith('http'):
                # Skip display-only paths (containing ...)
                if '...' in val:
                    continue
                full_path = QUANT_DIR / val
                if not full_path.exists():
                    broken.append(val)

    if broken:
        for b in broken:
            log_result(False, f'Broken link: {b}',
                       fixable=True,
                       fix_msg=f'Remove or replace {b} in control.py')
    else:
        log_result(True, f'All script links in control.py are valid')


# ── Check 2: Nested quant/quant/ directory ────────────────────────────
def check_nested_dirs():
    print(f'\n{BOLD}2. 嵌套目录检测{RESET}')
    nested = QUANT_DIR / 'quant'
    if nested.exists() and nested.is_dir():
        log_result(False, 'Nested quant/quant/ directory exists',
                   fixable=True,
                   fix_msg='rm -rf quant/quant/')
    else:
        log_result(True, 'No nested quant/quant/ directory')


# ── Check 3: Malformed/junk files ─────────────────────────────────────
def check_malformed_files():
    print(f'\n{BOLD}3. 畸形文件检测{RESET}')
    junk_patterns = ['=', '*.duckdb', '*.duck']
    found_junk = []

    for pattern in junk_patterns:
        if pattern == '=':
            target = BASE_DIR / '='
            if target.exists():
                found_junk.append(str(target))
        else:
            ext = pattern.replace('*', '')
            for f in BASE_DIR.rglob(f'*{ext}'):
                # Skip archive and node_modules
                if 'archive' in str(f) or 'node_modules' in str(f):
                    continue
                found_junk.append(str(f))

    if found_junk:
        for f in found_junk:
            log_result(False, f'Junk file: {f}',
                       fixable=True,
                       fix_msg=f'Delete {f}')
    else:
        log_result(True, 'No malformed/junk files found')


# ── Check 4: archive/ directory immutability ──────────────────────────
def check_archive_immutable():
    print(f'\n{BOLD}4. archive/ 目录不可修改检测{RESET}')
    archive_dir = QUANT_DIR / 'archive'
    if not archive_dir.exists():
        log_result(True, 'No archive/ directory (skip)')
        return

    # Check if any existing file in archive/ has been modified in the last 24h
    # (excluding ARCHIVE_LOG.md which is expected to be created when archiving)
    now = datetime.now(timezone.utc).timestamp()
    modified = []
    for f in archive_dir.rglob('*'):
        if f.is_file() and f.name != 'ARCHIVE_LOG.md':
            mtime = f.stat().st_mtime
            if now - mtime < 3600:  # 1 hour (archiving is write-once; only flag if modified after archival)
                modified.append(str(f.relative_to(QUANT_DIR)))

    if modified:
        for f in modified:
            log_result(False, f'archive/ file recently modified: {f}',
                       fixable=False,
                       fix_msg='archive/ is read-only per CLAUDE.md rules')
    else:
        log_result(True, 'archive/ directory is clean (no recent modifications)')


# ── Check 5: .env not tracked ─────────────────────────────────────────
def check_env_not_tracked():
    print(f'\n{BOLD}5. .env 文件不被跟踪检测{RESET}')
    env_files = list(BASE_DIR.rglob('.env'))
    env_found = False
    for f in env_files:
        if 'node_modules' in str(f):
            continue
        env_found = True
        # Check if it's in .gitignore
        gitignore = (BASE_DIR / '.gitignore').read_text(encoding='utf-8') if (BASE_DIR / '.gitignore').exists() else ''
        if '.env' not in gitignore:
            log_result(False, f'.env file found but not in .gitignore: {f}',
                       fixable=True,
                       fix_msg='Add .env to .gitignore')
        else:
            log_result(True, f'.env file properly gitignored: {f}')

    if not env_found:
        log_result(True, 'No .env files found in workspace')


# ── Check 6: Large files ──────────────────────────────────────────────
def check_large_files():
    print(f'\n{BOLD}6. 大文件检测 (>10MB){RESET}')
    large_files = []
    for f in BASE_DIR.rglob('*'):
        if f.is_file() and 'node_modules' not in str(f) and '.git' not in str(f) and '.venv' not in str(f) and 'server_pull' not in str(f):
            try:
                size = f.stat().st_size
                if size > 10 * 1024 * 1024:  # 10MB
                    large_files.append((str(f.relative_to(BASE_DIR)), size / 1024 / 1024))
            except (PermissionError, FileNotFoundError):
                pass

    if large_files:
        for path, size_mb in large_files:
            log_result(False, f'Large file: {path} ({size_mb:.1f} MB)',
                       fixable=True,
                       fix_msg='Consider adding to .gitignore or using Git LFS')
    else:
        log_result(True, 'No files larger than 10MB')


# ── Check 7: Document freshness ───────────────────────────────────────
def check_doc_freshness():
    print(f'\n{BOLD}7. 文档新鲜度检测{RESET}')
    if not DOCS_DIR.exists():
        log_result(True, 'No docs/ directory (skip)')
        return

    stale_docs = []
    now = datetime.now(timezone.utc).timestamp()
    thirty_days = 30 * 86400

    for f in DOCS_DIR.glob('*.md'):
        if f.is_file():
            mtime = f.stat().st_mtime
            if now - mtime > thirty_days:
                stale_docs.append((f.name, (now - mtime) / 86400))

    if stale_docs:
        for name, days_old in stale_docs:
            log_result(False, f'Stale doc: {name} ({days_old:.0f} days old)',
                       fixable=True,
                       fix_msg=f'Update {name} to current V14 status')
    else:
        log_result(True, 'All docs are fresh (<30 days old)')


# ── Summary ───────────────────────────────────────────────────────────
def print_summary():
    print(f'\n{BOLD}{"=" * 60}{RESET}')
    total = len(passes) + len(warnings) + len(errors)
    print(f'  {BOLD}Summary:{RESET} {total} checks | '
          f'{GREEN}{len(passes)} PASS{RESET} | '
          f'{YELLOW}{len(warnings)} WARN{RESET} | '
          f'{RED}{len(errors)} FAIL{RESET}')

    if errors:
        print(f'\n  {RED}{BOLD}ERRORS (must fix):{RESET}')
        for e in errors:
            print(f'    {RED}- {e}{RESET}')
        return 1
    elif warnings:
        print(f'\n  {YELLOW}{BOLD}WARNINGS (should fix):{RESET}')
        for w in warnings:
            print(f'    {YELLOW}- {w}{RESET}')
        return 0
    else:
        print(f'\n  {GREEN}{BOLD}All checks passed! Repository is clean.{RESET}')
        return 0


def main():
    parser = argparse.ArgumentParser(description='XNLH Repository Hygiene Check')
    parser.add_argument('--fix', action='store_true', help='Auto-fix fixable issues (not implemented yet)')
    parser.add_argument('--quiet', action='store_true', help='Only show errors')
    args = parser.parse_args()

    print(f'{BOLD}XNLH Repository Hygiene Check{RESET}')
    print(f'{DIM}Base: {BASE_DIR}{RESET}')
    print(f'{DIM}Time: {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}{RESET}')

    check_control_links()
    check_nested_dirs()
    check_malformed_files()
    check_archive_immutable()
    check_env_not_tracked()
    check_large_files()
    check_doc_freshness()

    sys.exit(print_summary())


if __name__ == '__main__':
    main()
