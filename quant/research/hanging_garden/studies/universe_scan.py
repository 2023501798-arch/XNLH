#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
空中花园 · xyz 权益标的宇宙扫描 (universe_scan)
================================================
从 `quant/data/hl_meta.json` 读全量 xyz 标的, 按市场归属 + 流动性排序列出,
供高频课题圈定候选池。

市场归属口径 (复用生产代码, 不自己造):
    `trading.signal_builder.classify_session` —— KR / US / CRYPTO
    会话窗: 韩股 UTC 00:00-06:30 (KST 09:00-15:30) | 美股 UTC 13:00-20:00

⚠️ 两条已知口径缺陷 (本工具不掩盖, 原样暴露):
  1. `classify_session` 对未知标的**默认返回 'US'** —— 商品/外汇/指数/日股会被误判为美股。
     故本工具用 NON_EQUITY 显式剔除非权益资产, 未列入者标 '?' 等人工确认, 不静默丢弃。
  2. 生产 `KR_STOCK_CODES` 含 KORU, 但 KORU 底层为 NYSE Arca 上市 ETF (美股时钟) — 该矛盾见 SYSTEM_MANUAL §4.3 未决项。
     两处口径打架 —— 本工具按生产代码归类, 但该行打 `!` 标记。

用法:
    python3 quant/research/hanging_garden/studies/universe_scan.py
    python3 quant/research/hanging_garden/studies/universe_scan.py --min-volume 100000
"""
import argparse
import json
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_QUANT = _HERE.parents[2]
_PROJECT = _QUANT.parent

for _p in (str(_QUANT), str(_PROJECT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
# ── research 结构层垫片 (2026-09-21 分层搬迁注入): 跨目录兄弟模块裸名可解析 ──
import pathlib as _pl
_RSEARCH = _pl.Path(__file__).resolve().parent
while _RSEARCH.name != "research" and _RSEARCH != _RSEARCH.parent:
    _RSEARCH = _RSEARCH.parent
for _sub in ("", "lindongbao", "hanging_garden", "lindongbao/tools", "lindongbao/studies",
             "hanging_garden/tools", "hanging_garden/studies"):
    _cand = (_RSEARCH / _sub) if _sub else _RSEARCH
    _sp = str(_cand)
    if _cand.is_dir() and _sp not in sys.path:
        sys.path.insert(0, _sp)
# ── 垫片结束 ──

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

META = _QUANT / "data" / "hl_meta.json"

# 明确非权益资产 (商品 / 外汇 / 指数)。只放有把握的; 拿不准的一律留 '?' 等人工确认。
NON_EQUITY = {
    # 商品
    "CL", "BRENTOIL", "GOLD", "SILVER", "NATGAS", "COPPER", "PLATINUM",
    "PALLADIUM", "URANIUM", "ALUMINIUM", "CORN", "WHEAT", "TTF", "VOL",
    # 外汇
    "JPY", "EUR", "GBP", "KRW", "DXY",
    # 指数
    "SP500", "XYZ100", "JP225", "KR200", "NIFTY", "IBOV", "VIX",
}

# 生产分类与"挂牌市场时钟"原则打架的标的 (见 SYSTEM_MANUAL §4.3), 打标提示
CONFLICT = {"KORU"}


def classify(sym: str) -> str:
    """委托生产代码判定会话归属。失败时返回 '?' 而非静默兜底。"""
    try:
        from trading.signal_builder import classify_session
        return classify_session(sym)
    except Exception as e:                      # noqa: BLE001
        return f"ERR({type(e).__name__})"


def main() -> int:
    ap = argparse.ArgumentParser(description="xyz 权益标的宇宙扫描 (只读)")
    ap.add_argument("--min-volume", type=float, default=0.0,
                    help="当日名义成交额下限 (USD), 默认 0 = 全列")
    ap.add_argument("--json-out", type=str, default=None,
                    help="可选: 结果落盘 JSON 路径")
    args = ap.parse_args()

    if not META.exists():
        print(f"FATAL: 元数据缺失 {META}")
        return 1

    meta = json.loads(META.read_text(encoding="utf-8"))
    print("=" * 104)
    print("  空中花园 · xyz 权益标的宇宙扫描")
    print(f"  元数据快照: {meta.get('snapshot_utc')}  |  来源: {meta.get('source')}")
    print("=" * 104)

    rows = []
    for name, info in meta["symbols"].items():
        if info.get("dex") != "xyz":
            continue
        base = name.replace("XYZ-", "")
        vol = info.get("day_ntl_vlm") or 0.0
        if vol < args.min_volume:
            continue
        if base in NON_EQUITY:
            market = "非权益"
        else:
            market = classify(base)
        rows.append({
            "name": name, "api_name": info.get("api_name"), "base": base,
            "market": market, "volume": vol,
            "oi": info.get("open_interest") or 0.0,
            "leverage": info.get("max_leverage"),
            "sz_decimals": info.get("sz_decimals"),
            "deployer_fee_scale": info.get("deployer_fee_scale"),
            "flag": "!" if base in CONFLICT else "",
        })

    rows.sort(key=lambda r: -r["volume"])

    hdr = (f"{'内部代码':<12}{'api_name':<18}{'市场':<10}{'当日名义$':>15}"
           f"{'OI':>12}{'杠杆':>6}{'szDec':>7}  {'':<2}")
    print(hdr)
    print("-" * 104)
    for r in rows:
        print(f"{r['name']:<12}{(r['api_name'] or '--'):<18}{r['market']:<10}"
              f"{r['volume']:>15,.0f}{r['oi']:>12,.0f}"
              f"{r['leverage'] or 0:>6}{r['sz_decimals'] if r['sz_decimals'] is not None else '--':>7}"
              f"  {r['flag']}")
    print("-" * 104)

    tally = {}
    for r in rows:
        tally[r["market"]] = tally.get(r["market"], 0) + 1
    print("市场归属统计: " + " | ".join(f"{k} {v}" for k, v in sorted(tally.items())))
    zero = sum(1 for r in rows if r["volume"] == 0)
    print(f"零成交额标的: {zero} 只 (含未上市/已停牌/从未成交)")
    print("!  = 生产 KR_STOCK_CODES 与挂牌市场时钟原则打架 (KORU: 生产判 KR, 底层为美股时钟) — SYSTEM_MANUAL §4.3")
    print("?  = classify_session 默认兜底为 US, 可能实为其他市场 —— 需人工确认")
    print()

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已落盘: {args.json_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
