#!/usr/bin/env python3
"""Rust 契约静态审计 —— 把 `quant/docs/RUST_ENGINE_CONTRACT.md` 的 10 条契约
变成可自动执行的检查，接入门禁后每次提交都会被盯住。

设计原则
--------
1. **只报疑似，不下判决** —— 正则有误报可能；输出供人工复核，不自动改代码。
2. **退出码语义** —— 有 ERROR 级违规 → 退出码 1（CI 可拦截）；仅 WARN → 0。
3. **规则即契约** —— 每条规则显式标注契约 ID，违规输出可直接回溯到契约条文。

用法
----
    python3 quant/scripts/rust_contract_audit.py            # 全量扫描
    python3 quant/scripts/rust_contract_audit.py --strict   # WARN 也当失败

豁免约定（2026-09-21 补充）
--------
经人工复核确认为"设计本意 / 非契约目标域"的命中，在**同一行**加注释：
    pub cloid: Option<String>, // @contract-exempt:C-03 交易所回执只读 DTO, cloid 可缺失
含 `@contract-exempt` 的行整体跳过（豁免理由必须写在标记里，可追溯）。
禁止用豁免掩盖真问题 —— 每处豁免都要能在 RUST_ENGINE_CONTRACT.md 的对账表里对上号。
"""
import argparse
import os
import re
import sys
from typing import List, NamedTuple

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(os.path.dirname(_HERE))
RUST_ROOT = os.path.join(_ROOT, 'quant-rs')


class Rule(NamedTuple):
    cid: str          # 契约 ID
    level: str        # ERROR | WARN
    pattern: str      # 正则
    message: str      # 违规说明
    fix: str          # 期望做法
    # 可选: 对命中行做二次判定。输入为 re.Match, 返回 True 才计为违规。
    # 用于"正则无法表达"的合法性例外 (如字段名已带单位后缀)。
    verify: object = None


def _ts_field_named_without_unit(m: re.Match) -> bool:
    """C-05: 仅当字段名**未**带单位后缀 (_ms/_ns/_s) 时才判违规。

    此前正则 `\\w*(?:time|ts)\\w*\\s*:\\s*i64(?!_)` 会把合规的 `time_ms: i64`
    也报出来 (2026-09-21 首次实跑实测的误报)。
    """
    name = m.group('name') or ''
    return not name.endswith(('_ms', '_ns', '_s'))


# ── 规则集（每条对应契约文档的一节）────────────────────────────────────────
RULES: List[Rule] = [
    # C-03 订单与幂等
    Rule('C-03', 'ERROR', r'\bcloid\s*:\s*Option<',
         '订单 cloid 声明为 Option —— 契约要求必填',
         'client_order_id: ClientOrderId（无 Option）'),
    Rule('C-03', 'WARN', r'\bpub\s+cloid\s*:\s*Option<',
         'C-03 同上（pub 字段，影响跨 crate 契约）',
         '同上'),
    Rule('C-03', 'ERROR', r'\bpub\s+status\s*:\s*String',
         '订单/撤单状态用裸 String —— Python"只看信封 status"缺陷会重现',
         'OrderStatus / CancelOutcome 三态 enum'),
    Rule('C-03', 'WARN', r'\bcancel_all_orders\b|\b按\s*coin\s*扫描',
         '疑似按 coin 扫描撤单 —— 契约要求按 ClientOrderId 精确撤销',
         'cancel(client_order_id)'),
    # C-08 幂等键确定性
    Rule('C-08', 'ERROR', r'\bUuid::new_v4\(\)',
         '订单路径出现随机 Uuid —— 契约要求确定性派生',
         'ClientOrderId::derive(trade_id, purpose, attempt)'),
    Rule('C-08', 'ERROR', r'\buuid4\(\)',
         '同上（等价写法）',
         '同上'),
    Rule('C-08', 'WARN', r'\bnow\(\)\s*\.timestamp|\bSystemTime::now\(\)',
         '疑似用当前时间参与幂等键 —— 跨进程不稳定',
         '业务键派生，禁止时间戳'),
    # C-05 时间
    Rule('C-05', 'ERROR', r'\bNaiveDateTime\b',
         '领域层出现 NaiveDateTime —— 契约要求全局 DateTime<Utc>',
         'chrono::DateTime<Utc>'),
    Rule('C-05', 'WARN', r'\bpub\s+(?P<name>\w*(?:time|ts)\w*)\s*:\s*i64\b',
         '整数时间戳字段未带单位后缀 —— 秒/毫秒混淆风险（P0-5 同源）',
         'open_time_ms / end_time_ns（名字显式带单位）',
         verify=_ts_field_named_without_unit),
    # C-06 精度
    Rule('C-06', 'WARN', r'\.floor\(\)|\.round\(\)|\.ceil\(\)',
         '浮点取整 —— 契约要求定点/整数域运算且单一实现',
         'round_size / round_price（AssetMeta + 定点）'),
    # C-07 缺失值语义
    Rule('C-07', 'WARN', r'\bpub\s+(?:price|px|entry_price|limit_px|mark_px)\s*:\s*f64',
         '价格字段用裸 f64 —— 契约要求 Price newtype（构造期校验有限且 > 0）',
         'Price（禁止 0/NaN 兼表缺失）'),
    Rule('C-07', 'WARN', r'\bpub\s+(?:qty|sz|quantity|size)\s*:\s*f64',
         '数量字段用裸 f64 —— 契约要求 Quantity newtype',
         'Quantity'),
    Rule('C-07', 'WARN', r'\bpub\s+(?:side|direction)\s*:\s*String',
         '方向字段用裸 String —— 契约要求 enum（穷尽 match，禁止默认值兜底）',
         'enum Side { Buy, Sell }（未知方向必须编译期不可表达）'),
    # C-10 可观测性
    Rule('C-10', 'ERROR', r'let\s+_\s*=\s*(?:send_alert|alert|notify)',
         '丢弃告警结果 —— 契约要求失败必须被处理',
         'if let Err(e) = send_alert(..) { /* 落盘 + 升级 */ }'),
    # C-02 安全门（Rust 侧若出现同名模式）
    Rule('C-02', 'WARN', r'fn\s+check_gate\w*\([^)]*\)\s*->\s*Option<',
         '安全门返回 Option —— 契约要求 Result<_, GateError>',
         'Result<GateDecision, GateError>'),
]

# 排除路径（构建产物 / 第三方）
SKIP_DIRS = {'target', '.git', 'node_modules'}

# ── 契约作用域 ────────────────────────────────────────────────────────────
# 实盘路径（live）：契约**强制**，违规为 ERROR。
# 回测孪生（backtest）：契约**不适用** —— 它的验收标准是"与 Python 基线逐位一致"，
#   改动其类型/结构会破坏对账（compare_equity_curves / compare_rolling_rust_py）。
#   这些位置命中规则时降级为 INFO，仅作记录，不阻塞 CI。
LIVE_SCOPE_PREFIXES = (
    'crates/hl-client/',
    'crates/live-core/',      # 建议新建：实盘专用领域类型（与回测 quant-core 分离）
    'crates/live-engine/',
    'crates/engine/',
    # T-75: 生产实盘二进制。上面三个 live-* 目录从未创建,
    # 导致 xnlh-real 整个被判为回测孪生域而豁免 —— 生产引擎改风控/信号常量无人看守。
    'bins/xnlh-real/',
)


def scope_of(rel_path: str) -> str:
    """判定相对路径属于哪个契约作用域。

    注意: rel_path 形如 `quant-rs/crates/hl-client/src/models.rs` —— 必须先剥离
    仓库前缀，否则前缀匹配恒失败（曾导致实盘域违规被误归入回测域而豁免）。
    """
    p = rel_path
    for repo_prefix in ('quant-rs/', './'):
        if p.startswith(repo_prefix):
            p = p[len(repo_prefix):]
            break
    for pref in LIVE_SCOPE_PREFIXES:
        if p.startswith(pref):
            return 'live'
    return 'backtest'


def iter_rust_files():
    for dirpath, dirnames, filenames in os.walk(RUST_ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if fn.endswith('.rs'):
                yield os.path.join(dirpath, fn)


def _print_group(title, findings, note):
    if not findings:
        print(f'\n{title}: 无')
        return
    by_cid = {}
    for rule, rel, lineno, snippet in findings:
        by_cid.setdefault(rule.cid, []).append((rule, rel, lineno, snippet))
    print(f'\n{title}  （{len(findings)} 处）')
    print(f'  {note}')
    for cid in sorted(by_cid):
        items = by_cid[cid]
        lvl = 'ERROR' if any(r.level == 'ERROR' for r, *_ in items) else 'WARN'
        print(f'\n  【{cid}】{lvl}  ({len(items)} 处)')
        for rule, rel, lineno, snippet in items:
            print(f'    {rel}:{lineno}  {rule.message}')
            print(f'        {snippet}')
            print(f'        → {rule.fix}')


def audit(strict=False):
    live, backtest = [], []
    for path in iter_rust_files():
        rel = os.path.relpath(path, _ROOT).replace(os.sep, '/')
        bucket = live if scope_of(rel) == 'live' else backtest
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as fh:
                lines = fh.readlines()
        except OSError:
            continue
        for lineno, line in enumerate(lines, 1):
            stripped = line.strip()
            # 跳过注释行（规则不应在注释里误报）
            if stripped.startswith('//') or stripped.startswith('*'):
                continue
            # 人工复核后的豁免行（理由必须写在标记里, 见文件头"豁免约定"）
            if '@contract-exempt' in line:
                continue
            for rule in RULES:
                m = re.search(rule.pattern, line)
                if not m:
                    continue
                if rule.verify is not None and not rule.verify(m):
                    continue
                bucket.append((rule, rel, lineno, stripped[:100]))

    print('=' * 92)
    print('  Rust 契约审计（T-72 验收门禁）')
    print('  基准: quant/docs/RUST_ENGINE_CONTRACT.md')
    print('=' * 92)
    _print_group('■ 实盘域 (hl-client / live-core / engine) —— 契约强制',
                 live, '以下为**必须修复**项，违反即验收不通过')
    _print_group('□ 回测孪生域 (quant-core / sltp-engine / portfolio-engine / bins) —— 契约不适用',
                 backtest,
                 '验收标准是与 Python 基线逐位一致；改其类型会破坏对账 → 仅记录，不阻塞')

    live_err = sum(1 for r, *_ in live if r.level == 'ERROR')
    live_warn = len(live) - live_err
    print('\n' + '=' * 92)
    print(f'  汇总: 实盘域 ERROR {live_err} / WARN {live_warn}   ｜   '
          f'回测域记录 {len(backtest)} 处（豁免）')
    print('  说明: 正则有误报可能 —— 请人工复核后按契约修正 (不自动改代码)')
    print('=' * 92)

    if live_err or (strict and live_warn):
        return 1
    return 0


def main():
    ap = argparse.ArgumentParser(description='Rust 契约静态审计（T-72 验收门禁）')
    ap.add_argument('--strict', action='store_true', help='WARN 也视为失败')
    args = ap.parse_args()
    return audit(strict=args.strict)


if __name__ == '__main__':
    sys.exit(main())
