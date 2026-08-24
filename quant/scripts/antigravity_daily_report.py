#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Antigravity 全系统状态与实盘深度审计日报
================================================================================
核心定位:
  每日收盘自动采集全量系统运行状态 (逐笔交易/持仓/数据新鲜度/进程心跳/日志告警),
  并调用 Antigravity 智能体 (models/antigravity-preview-05-2026, 100 RPD 专属配额)
  进行深度推理与风控审计, 彻底消除占位符, 最终将高质量研报直推 Telegram。

用法:
  python antigravity_daily_report.py                     # 报告今天(UTC)
  python antigravity_daily_report.py --date 2026-08-24   # 指定日期
  python antigravity_daily_report.py --dry-run           # 不发 TG, 打印到 stdout
  python antigravity_daily_report.py --no-llm            # 跳过 AI 审计, 发送纯确定性日报
"""
import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(_ROOT, 'quant'))

ANTIGRAVITY_MODEL = 'models/antigravity-preview-05-2026'
BACKUP_FAST_MODEL = 'gemini-3.6-flash'
LLM_TIMEOUT_SEC = 120.0


def _load_env_file():
    """轻量 .env 加载, 优先从环境变量和 /opt/xnlh/.env 获取。"""
    candidates = [
        os.path.join(_ROOT, '.env'),
        '/opt/xnlh/.env',
        os.path.expanduser('~/.xnlh_env'),
    ]
    for path in candidates:
        try:
            if not os.path.isfile(path):
                continue
            with open(path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith('#') or '=' not in line:
                        continue
                    k, _, v = line.partition('=')
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    if k and k not in os.environ:
                        os.environ[k] = v
        except Exception as e:
            print(f'  [env] skip {path}: {e}', flush=True)


def collect_full_system_evidence(date: str = None):
    """Step 1 — 采集全量系统运行与交易证据 (纯确定性 SQL & 文件只读)。"""
    from trading.daily_report import DailyReportGenerator
    from trading.db import get_connection

    if date is None:
        date = datetime.now(timezone.utc).strftime('%Y-%m-%d')

    gen = DailyReportGenerator()
    metrics = gen.generate_report(date)
    base_text = gen.format_report(metrics)

    # 1. 逐笔明细与当前持仓
    trade_list = []
    active_positions = []
    engine_liveness_min = 999.0

    try:
        with get_connection("trading_log.db") as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT symbol, entry_price, exit_price, pnl, pnl_pct, exit_type, entry_time, exit_time "
                "FROM trades WHERE (ts LIKE ? OR exit_time LIKE ?) AND exit_time IS NOT NULL AND pnl IS NOT NULL "
                "ORDER BY ts", (f"{date}%", f"{date}%")
            ).fetchall()
            trade_list = [dict(r) for r in rows]

            # 活跃仓位 (纯只读查询)
            pos_rows = conn.execute("SELECT * FROM shadow_positions").fetchall()
            active_positions = [dict(p) for p in pos_rows]

            # 引擎活性 (equity 最新时间差)
            eq_last = conn.execute("SELECT ts FROM equity ORDER BY rowid DESC LIMIT 1").fetchone()
            if eq_last and eq_last['ts']:
                last_dt = datetime.fromisoformat(str(eq_last['ts']).replace(' ', 'T'))
                if last_dt.tzinfo is None:
                    last_dt = last_dt.replace(tzinfo=timezone.utc)
                now_utc = datetime.now(timezone.utc)
                engine_liveness_min = max(0.0, (now_utc - last_dt).total_seconds() / 60.0)
    except Exception as e:
        print(f"  [audit] db read warning: {e}", flush=True)

    # 2. 扫描最近 200 行日志中的告警与报错 (纯只读)
    log_warnings = []
    log_candidates = [
        '/opt/xnlh/data/trading.log',
        os.path.join(_ROOT, 'data', 'trading.log'),
        os.path.join(_ROOT, 'trading.log'),
    ]
    for lp in log_candidates:
        if os.path.isfile(lp):
            try:
                with open(lp, 'r', encoding='utf-8', errors='ignore') as f:
                    lines = f.readlines()[-200:]
                    for line in lines:
                        if any(k in line for k in ['ERROR', 'CRITICAL', 'Traceback', 'Exception', 'Timeout', '429', '418']):
                            clean_l = line.strip()
                            if clean_l and clean_l not in log_warnings:
                                log_warnings.append(clean_l[:120])
            except Exception:
                pass
            break

    evidence = {
        "date": date,
        "metrics": metrics,
        "base_text": base_text,
        "trades": trade_list,
        "active_positions": active_positions,
        "engine_liveness_min": round(engine_liveness_min, 1),
        "log_warnings": log_warnings,
    }
    return evidence


def audit_with_antigravity(evidence: dict):
    """Step 2 — 智能体深度推理与系统审计 (只读评估, 严禁触碰实盘逻辑)。"""
    api_key = os.environ.get('GOOGLE_API_KEY', '')
    if not api_key:
        return None, 'GOOGLE_API_KEY 未配置 -> 纯确定性路径'

    try:
        from google import genai
    except ImportError as e:
        return None, f'google-genai 未安装 ({e}) -> 纯确定性路径'

    metrics = evidence["metrics"]
    trades = evidence["trades"]
    active_pos = evidence["active_positions"]
    liveness = evidence["engine_liveness_min"]
    log_warns = evidence["log_warnings"]

    prompt = f"""你是一名资深量化系统架构师与首席风控总监。
请根据以下今日实盘真实数据与系统体检证据，输出一份极度专业、结构清晰的【实盘与系统每日深度审计研报】（Markdown 格式）：

【账户与交易数据】
- 日期: {evidence['date']} UTC
- 账户总权益: {metrics.equity:.2f} USDT
- 今日总盈亏: {metrics.pnl:+.2f} USDT ({metrics.pnl_pct:+.2%})
- 成交总数: {metrics.trades} 笔 (胜: {metrics.wins}, 负: {metrics.losses}, 胜率: {metrics.win_rate:.0%})
- 盈亏比: {metrics.payoff_ratio:.2f} | 利润因子: {metrics.profit_factor:.2f}
- 单笔极值: 最大赢 +{metrics.max_win:.2f}U | 最大损 {metrics.max_loss:.2f}U
- 平均持仓: {metrics.avg_hold_hours:.1f} 小时
- 逐笔成交记录: {json.dumps(trades, ensure_ascii=False)}

【底层系统与运行体检】
- 引擎心跳活性: 最近一次写入于 {liveness} 分钟前 (≤10min 为正常活跃)
- 当前活跃持仓: {active_pos if active_pos else "当前 100% 空仓 (FLAT)"}
- 近200行系统日志告警: {len(log_warns)} 条 ({log_warns if log_warns else "零报错，日志纯净"})

【审计研报输出要求】
请直接输出 Markdown 内容，包含以下三个板块，严禁使用任何模棱两可的占位符（无0分、无空字典）：
1. 📈 【今日交易复盘】：对盈亏归因、各标的得失（如止损/止盈标的）及盈亏比质量做客观定性。
2. 🖥️ 【系统与底层体检】：分析执行质量、时序准确性、心跳与日志稳定性，指出是否存在系统或逻辑异常。
3. 🛡️ 【明日风控重点】：针对当前运行状态与标的池，给出一条最关键的监控建议。
总字数控制在 250 字以内，排版适合手机 Telegram 阅读。
"""

    client = genai.Client(api_key=api_key)

    # 1. 优先调用 Antigravity 智能体 (100 RPD 专用配额, 45秒流式熔断)
    print(f"  [audit] 正在连接 Antigravity 智能体 ({ANTIGRAVITY_MODEL})...", flush=True)
    t0 = time.time()
    try:
        stream = client.interactions.create(
            model=ANTIGRAVITY_MODEL,
            input=prompt,
            stream=True,
            timeout=45.0,
        )
        parts = []
        completed_interaction = None
        for ev in stream:
            d = getattr(ev, 'delta', None)
            if d is not None:
                t = getattr(d, 'text', None)
                if t:
                    parts.append(str(t))
            if type(ev).__name__ == 'InteractionCompletedEvent':
                completed_interaction = getattr(ev, 'interaction', None)
        
        text = ''.join(parts).strip()
        if not text and completed_interaction is not None:
            official = getattr(completed_interaction, 'output_text', None)
            if official and str(official).strip():
                text = str(official).strip()

        if text:
            dt = time.time() - t0
            return text, f'Antigravity Agent ({dt:.1f}s) OK'
    except Exception as e:
        print(f"  [audit] Antigravity 智能体忙碌 ({type(e).__name__}), 启用快速模型降级...", flush=True)

    # 2. 极速模型降级 (3.6-flash / 3.7-flash)
    for model_name in [BACKUP_FAST_MODEL, 'gemini-3.7-flash']:
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config={"max_output_tokens": 4096}
            )
            if resp and resp.text and len(resp.text.strip()) > 50:
                return resp.text.strip(), f'AI 审计 ({model_name}) OK'
        except Exception:
            continue

    return None, 'LLM 全部不可用 -> 纯确定性日报路径'


def main():
    ap = argparse.ArgumentParser(description='Antigravity 全系统深度审计日报')
    ap.add_argument('--date', default=None, help='UTC 日期 YYYY-MM-DD (默认今天)')
    ap.add_argument('--dry-run', action='store_true', help='不发 Telegram, 打印到 stdout')
    ap.add_argument('--no-llm', action='store_true', help='跳过 AI 深度审计, 直接发送纯确定性日报')
    args = ap.parse_args()

    _load_env_file()

    # Step 1 — 采集系统与交易证据
    evidence = collect_full_system_evidence(args.date)
    base_text = evidence["base_text"]

    # Step 2 — Antigravity 智能体深度审计
    audit_text, note = (None, '--no-llm 指定 -> 纯确定性路径') if args.no_llm \
        else audit_with_antigravity(evidence)

    # Step 3 — 拼装最终推文
    if audit_text:
        final_text = base_text + "\n\n🧠 <b>Antigravity 深度审计研报:</b>\n" + audit_text
    else:
        # 纯确定性兜底排版 (绝无 0 分占位符)
        liveness = evidence["engine_liveness_min"]
        active_pos = evidence["active_positions"]
        pos_str = "100% 空仓 (FLAT)" if not active_pos else ", ".join(p.get("symbol", "") for p in active_pos)
        warn_cnt = len(evidence["log_warnings"])
        sys_status_str = f"\n\n🖥️ <b>系统体检概况:</b>\n  当前持仓: {pos_str}\n  心跳活性: {liveness} min 前活跃\n  日志告警: {warn_cnt} 条异常"
        final_text = base_text + sys_status_str

    header = f'[mode: {"Antigravity" if audit_text else "deterministic"} | {note}]'
    print(header, flush=True)

    # Step 4 — 输出或推送
    if args.dry_run:
        print("\n" + "=" * 60)
        print(final_text)
        print("=" * 60)
        print('[dry-run] 未发送 Telegram')
        return 0

    from trading.alert import TelegramAlert
    ok = TelegramAlert().send(final_text)
    print(f'[telegram] send -> {"OK" if ok else "FAILED"}', flush=True)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())

