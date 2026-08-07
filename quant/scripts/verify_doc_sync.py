#!/usr/bin/env python3
"""
verify_doc_sync.py — 文档同步校验脚本
======================================
检查文档与代码的一致性:
1. CLAUDE.md 不包含硬编码参数值 (TP/SL/Trail/max_hold 后跟数字)
2. SYSTEM_MANUAL.md 中的参数值与 strategy_config.py 一致
3. LIVING_STATE.md 生成时间不超过 24 小时
4. docs/*.md 文件修改时间不超过 30 天

退出码: 0=全部通过, 1=有警告, 2=有错误

用法: python scripts/verify_doc_sync.py
"""
import os
import re
import sys
import time
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLAUDE_MD = os.path.join(BASE_DIR, '..', 'CLAUDE.md')
SYSTEM_MANUAL = os.path.join(BASE_DIR, 'docs', 'SYSTEM_MANUAL.md')
STRATEGY_CONFIG = os.path.join(BASE_DIR, 'trading', 'strategy_config.py')
LIVING_STATE = os.path.join(BASE_DIR, 'LIVING_STATE.md')
DOCS_DIR = os.path.join(BASE_DIR, 'docs')

WARNINGS = 0
ERRORS = 0


def warn(msg):
    global WARNINGS
    WARNINGS += 1
    print(f'  [WARN] {msg}')


def error(msg):
    global ERRORS
    ERRORS += 1
    print(f'  [ERROR] {msg}')


def ok(msg):
    print(f'  [OK]   {msg}')


def check_claude_no_hardcoded_params():
    """检查 CLAUDE.md 不包含硬编码参数值。"""
    print('\n[1/4] 检查 CLAUDE.md 硬编码参数...')
    if not os.path.exists(CLAUDE_MD):
        error(f'CLAUDE.md not found: {CLAUDE_MD}')
        return

    with open(CLAUDE_MD, 'r', encoding='utf-8') as f:
        content = f.read()

    # 检查 TP/SL/Trail/MaxHold 后跟数字百分比
    patterns = [
        (r'TP\s*=\s*\d', 'TP=数值'),
        (r'SL\s*=\s*\d', 'SL=数值'),
        (r'Trail\s*=\s*\d', 'Trail=数值'),
        (r'MaxHold\s*=\s*\d', 'MaxHold=数值'),
    ]

    found = False
    for pattern, label in patterns:
        matches = re.findall(pattern, content, re.IGNORECASE)
        if matches:
            warn(f'CLAUDE.md 中发现硬编码参数: {label} ({len(matches)} 处)')
            found = True

    if not found:
        ok('CLAUDE.md 无硬编码参数值')


def check_params_sync():
    """检查 SYSTEM_MANUAL.md 中的参数值与 strategy_config.py 一致。"""
    print('\n[2/4] 检查参数同步 (SYSTEM_MANUAL.md vs strategy_config.py)...')

    if not os.path.exists(SYSTEM_MANUAL):
        warn(f'SYSTEM_MANUAL.md not found: {SYSTEM_MANUAL}')
        return
    if not os.path.exists(STRATEGY_CONFIG):
        warn(f'strategy_config.py not found: {STRATEGY_CONFIG}')
        return

    with open(SYSTEM_MANUAL, 'r', encoding='utf-8') as f:
        manual = f.read()
    with open(STRATEGY_CONFIG, 'r', encoding='utf-8') as f:
        config = f.read()

    # 从 strategy_config.py 提取参数值
    param_patterns = {
        'take_profit': r"take_profit['\"]?\s*[:=]\s*([\d.]+)",
        'stop_loss': r"stop_loss['\"]?\s*[:=]\s*([\d.]+)",
        'trailing_stop': r"trailing['\"]?\s*[:=]\s*([\d.]+)",
        'max_hold_hours': r"max_hold_hours['\"]?\s*[:=]\s*(\d+)",
    }

    config_values = {}
    for name, pattern in param_patterns.items():
        m = re.search(pattern, config)
        if m:
            config_values[name] = m.group(1)

    if not config_values:
        ok('strategy_config.py 未找到标准参数 (可能格式不同, 跳过)')
        return

    # 检查 SYSTEM_MANUAL.md 中的值是否匹配
    all_match = True
    for name, val in config_values.items():
        # 在 manual 中查找对应参数值
        if name == 'take_profit':
            manual_pattern = r'TP\s*[|：:]\s*([\d.]+)%'
        elif name == 'stop_loss':
            manual_pattern = r'SL\s*[|：:]\s*([\d.]+)%'
        elif name == 'trailing_stop':
            manual_pattern = r'Trail\s*[|：:]\s*([\d.]+)%'
        elif name == 'max_hold_hours':
            manual_pattern = r'MaxHold\s*[|：:]\s*(\d+)h'
        else:
            continue

        m = re.search(manual_pattern, manual, re.IGNORECASE)
        if m:
            manual_val = m.group(1)
            # 参数在 config 中是小数 (0.05), manual 中是百分比 (5)
            if name in ('take_profit', 'stop_loss', 'trailing_stop'):
                try:
                    config_pct = float(val) * 100
                    manual_pct = float(manual_val)
                    if abs(config_pct - manual_pct) > 0.01:
                        warn(f'{name}: config={val} ({config_pct}%), manual={manual_val}% (不一致)')
                        all_match = False
                except ValueError:
                    pass
            else:
                # max_hold_hours 等非百分比参数直接比较
                if val != manual_val:
                    warn(f'{name}: config={val}, manual={manual_val} (不一致)')
                    all_match = False
        # 如果 manual 中没找到对应值, 不报错 (可能格式不同)

    if all_match:
        ok('参数同步检查通过')


def check_living_state_freshness():
    """检查 LIVING_STATE.md 生成时间不超过 24 小时。"""
    print('\n[3/4] 检查 LIVING_STATE.md 新鲜度...')

    if not os.path.exists(LIVING_STATE):
        warn('LIVING_STATE.md 不存在 (运行 generate_living_state.py 生成)')
        return

    age_hours = (time.time() - os.path.getmtime(LIVING_STATE)) / 3600
    if age_hours > 24:
        warn(f'LIVING_STATE.md 已过期 ({age_hours:.1f}h > 24h, 运行 generate_living_state.py 刷新)')
    else:
        ok(f'LIVING_STATE.md 新鲜 ({age_hours:.1f}h < 24h)')


def check_docs_freshness():
    """检查 docs/*.md 文件修改时间不超过 30 天。"""
    print('\n[4/4] 检查 docs/ 文档新鲜度...')

    if not os.path.isdir(DOCS_DIR):
        error('docs/ 目录不存在')
        return

    max_age_days = 30
    stale_files = []

    for fname in os.listdir(DOCS_DIR):
        if not fname.endswith('.md'):
            continue
        fpath = os.path.join(DOCS_DIR, fname)
        if not os.path.isfile(fpath):
            continue
        age_days = (time.time() - os.path.getmtime(fpath)) / 86400
        if age_days > max_age_days:
            stale_files.append((fname, age_days))

    if stale_files:
        for fname, age in stale_files:
            warn(f'docs/{fname} 已 {age:.0f} 天未更新 (> {max_age_days}d)')
    else:
        ok(f'docs/ 下所有 .md 文件在 {max_age_days} 天内更新过')


def main():
    print('=' * 60)
    print('XNLH 文档同步校验')
    print(f'时间: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
    print('=' * 60)

    check_claude_no_hardcoded_params()
    check_params_sync()
    check_living_state_freshness()
    check_docs_freshness()

    print('\n' + '=' * 60)
    print(f'结果: {ERRORS} 错误, {WARNINGS} 警告')
    if ERRORS > 0:
        print('退出码: 2 (有错误)')
        sys.exit(2)
    elif WARNINGS > 0:
        print('退出码: 1 (有警告)')
        sys.exit(1)
    else:
        print('退出码: 0 (全部通过)')
        sys.exit(0)


if __name__ == '__main__':
    main()
