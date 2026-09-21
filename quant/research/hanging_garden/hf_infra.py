#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
空中花园 (HF Line) 采集基础设施运维工具
=======================================
v1 数据底座: HL l2Book 快照流 (5s/轮, 9 标的, ~216 权重/分 ≈ 交易所限额 18%)

职责:
  plan   — 打印预算数学 / 标的集 / 磁盘估算 (无网络)
  smoke  — 短时真实采集冒烟 (进程内直调已加固的 MarketCollector, 无 shell)
  status — 分片清单 / 体量 / 新鲜度 / 磁盘水位判定
  guard  — 磁盘水位巡检 (cron-able, 超限 exit 1)

铁律:
  - 采集器复用 quant.scripts.market_collector (R01/R09 加固版: RequestBudget
    含重试计费 / market_calendar 会话单源 / 小时 gzip 分片 / TTL / 坏分片回滚)
  - 数据目录独立命名空间 (hf_l2/), TTL 14 天滚动, 严禁写入生产 alpha_os/hyperliquid_1h
  - 预算上限 480 权重/分为采集器内置硬顶, 本配置以标的数自然约束在 ~216

用法:
  python hf_infra.py plan
  python hf_infra.py smoke --minutes 3
  python hf_infra.py status [--data-dir DIR]
  python hf_infra.py guard [--disk-watermark 75]
"""
import argparse
import os
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_QUANT_DIR = _HERE.parent.parent
_PROJECT_DIR = _QUANT_DIR.parent
for _p in (_QUANT_DIR, _PROJECT_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

# ===== v1 配置 (单一事实源) =====
SYMBOLS = [
    # 美股流动性头部 (us_stocks_hft_scan.json: spread_bps 升序, cov>=0.95, vol>5M)
    'SNDK', 'ORCL', 'MRVL', 'GOOGL', 'INTC',
    # 韩股会话覆盖 (凛冬堡 KR 线共用观测)
    'SMSN', 'SKHX', 'DRAM', 'SKHY',
]
LEVELS = 20                # l2Book 档位 (2026-09-21: 5→20; WS 默认即 20 档, 旧值系自截断)
INTERVAL_S = 5.0           # 每轮节拍 (采集器内置下限 5s)
TTL_DAYS = 14              # 分片滚动窗口
WEIGHT_PER_SNAP = 2        # HL l2Book 官方权重
BUDGET_CAP = 480           # 采集器内置滚动分钟硬顶 (权重)
EXCHANGE_LIMIT = 1200      # HL 单 IP 每分钟总权重
DEFAULT_DATA_DIR = '/opt/xnlh/data/hf_l2'   # 云端
LOCAL_DATA_DIR = str(_HERE / 'data' / 'hf_l2')
DISK_WATERMARK_PCT = 75    # 分区占用水位 (超限 = guard 失败, 需停采清理)


def _budget_math():
    per_round = len(SYMBOLS) * WEIGHT_PER_SNAP
    rounds_per_min = 60.0 / INTERVAL_S
    ideal = per_round * rounds_per_min
    return per_round, rounds_per_min, ideal


def cmd_plan(_args):
    per_round, rpm, ideal = _budget_math()
    effective = min(ideal, BUDGET_CAP)
    duty = effective / ideal if ideal else 1.0
    snaps_day = int(len(SYMBOLS) * 86400 / INTERVAL_S * duty)
    print('=== 空中花园采集预算 (v1) ===')
    print(f'标的 ({len(SYMBOLS)}): {", ".join(SYMBOLS)}')
    print(f'节拍: {INTERVAL_S}s/轮 x {len(SYMBOLS)} 标的 | 每快照权重 {WEIGHT_PER_SNAP}')
    print(f'理想负载: {per_round} 权重/轮 x {rpm:.1f} 轮/分 = {ideal:.0f} 权重/分')
    print(f'有效负载: {effective:.0f} 权重/分 (采集器硬顶 {BUDGET_CAP}) = 交易所限额 {EXCHANGE_LIMIT} 的 {effective/EXCHANGE_LIMIT:.0%}')
    print(f'余量: 交易引擎 + 回填 + 重试可分享 {EXCHANGE_LIMIT - effective:.0f} 权重/分')
    est_day_mb = snaps_day * 0.25 / 1024  # ~250B/snapshot gz 经验值
    print(f'磁盘估算: ~{snaps_day:,} 快照/天 ≈ {est_day_mb:.0f} MB/天 | TTL {TTL_DAYS} 天稳态 ≈ {est_day_mb*TTL_DAYS/1024:.1f} GB')
    print(f'数据目录: 云端 {DEFAULT_DATA_DIR} | 本地 {LOCAL_DATA_DIR}')
    print('守卫: TTL 滚动 + guard 磁盘水位 (cron) + RequestBudget 含重试计费')
    return 0


def _resolve_data_dir(args):
    return args.data_dir or (DEFAULT_DATA_DIR if os.path.exists('/opt/xnlh') else LOCAL_DATA_DIR)


def cmd_status(args):
    data_dir = Path(_resolve_data_dir(args))
    if not data_dir.exists():
        print(f'[status] 数据目录不存在: {data_dir}')
        return 1
    total_files, total_bytes, latest = 0, 0, 0.0
    per_sym = {}
    for sym_dir in sorted(data_dir.iterdir()):
        if not sym_dir.is_dir():
            continue
        shards = sorted(sym_dir.glob('*.jsonl.gz'))
        size = sum(f.stat().st_size for f in shards)
        newest = max((f.stat().st_mtime for f in shards), default=0.0)
        latest = max(latest, newest)
        per_sym[sym_dir.name] = (len(shards), size, newest)
        total_files += len(shards)
        total_bytes += size
    age_min = (time.time() - latest) / 60 if latest else None
    print(f'=== 空中花园采集状态 | {data_dir} ===')
    for sym, (n, size, newest) in sorted(per_sym.items()):
        age = (time.time() - newest) / 60 if newest else -1
        print(f'  {sym:<8} 分片 {n:>5} | {size/1024:>8.0f} KB | 最新分片 {age:>7.1f} 分钟前')
    tail = f'合计: {total_files} 分片 | {total_bytes/1024/1024:.1f} MB'
    if age_min is not None:
        tail += f' | 全局最新 {age_min:.1f} 分钟前'
    print(tail)
    st = os.statvfs(str(data_dir))
    disk_used_pct = 100.0 * (1 - st.f_bavail / st.f_blocks)
    print(f'分区占用: {disk_used_pct:.0f}% (水位 {DISK_WATERMARK_PCT}%)')
    ok = age_min is not None and age_min < 15 and disk_used_pct < DISK_WATERMARK_PCT
    print(f'[{"PASS" if ok else "FAIL"}] 新鲜度 ≤15min 且磁盘低于水位')
    return 0 if ok else 1


def cmd_guard(args):
    st = os.statvfs(str(_resolve_data_dir(args)))
    used_pct = 100.0 * (1 - st.f_bavail / st.f_blocks)
    if used_pct >= args.disk_watermark:
        print(f'[guard] FAIL: 分区占用 {used_pct:.0f}% ≥ 水位 {args.disk_watermark}% — 请停采或清 TTL')
        return 1
    print(f'[guard] OK: 分区占用 {used_pct:.0f}% < {args.disk_watermark}%')
    return 0


def cmd_smoke(args):
    """进程内直调 MarketCollector.run(duration_s) — 无 shell, 复用采集器自带进程锁。"""
    from quant.scripts.market_collector import MarketCollector, acquire_process_lock
    data_dir = Path(_resolve_data_dir(args))
    duration_s = max(1, args.minutes * 60)
    lock_path = data_dir / 'market_collector.lock'
    print(f'[smoke] {duration_s}s 真实采集 → {data_dir} ({len(SYMBOLS)} 标的 x {LEVELS} 档 x {INTERVAL_S}s)')
    lock_file = acquire_process_lock(lock_path)
    try:
        collector = MarketCollector(
            symbols=SYMBOLS, levels=LEVELS, interval_s=INTERVAL_S,
            data_dir=data_dir, ttl_days=TTL_DAYS, dry_run=False)
        collector.run(duration_s=duration_s)
    finally:
        if lock_file:
            lock_file.close()
    print('[smoke] 完成 — 用 `status` 查看分片')
    return 0


def main():
    ap = argparse.ArgumentParser(description='空中花园采集基础设施运维')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('plan')
    s_smoke = sub.add_parser('smoke')
    s_smoke.add_argument('--minutes', type=int, default=3)
    s_smoke.add_argument('--data-dir', type=str, default=None)
    s_status = sub.add_parser('status')
    s_status.add_argument('--data-dir', type=str, default=None)
    s_guard = sub.add_parser('guard')
    s_guard.add_argument('--disk-watermark', type=int, default=DISK_WATERMARK_PCT)
    s_guard.add_argument('--data-dir', type=str, default=None)
    args = ap.parse_args()
    return {'plan': cmd_plan, 'smoke': cmd_smoke, 'status': cmd_status, 'guard': cmd_guard}[args.cmd](args)


if __name__ == '__main__':
    sys.exit(main())
