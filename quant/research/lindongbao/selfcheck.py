#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
凛冬堡 · 交付物自检 (selfcheck)
================================
验证本目录所有脚本**依赖链完整**，并检查跨目录依赖。

三类检查:
  ① 可导入模块 (带 `if __name__ == "__main__"` 保护) → 真 `import`
     —— **自动扫描目录**, 新增脚本自动纳入, 不再维护硬编码清单
  ② 顶层执行脚本 (无保护) → 仅语法编译检查 (`import` 会触发全量分析)
  ③ 跨目录依赖 → 空中花园 / 公共层 / 数据文件 是否存在

背景: 2026-09-13 research 根脚本大迁移 (18 件入凛冬堡, maker_execution_sim 入空中花园),
      旧 selfcheck 的 8 项硬编码清单已滞后于实际 27 个脚本 → 改为自动扫描。

用法:
  python quant/research/lindongbao/selfcheck.py
"""
import importlib
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent      # quant/research/lindongbao
_RESEARCH = _HERE.parent                     # quant/research
_QUANT_DIR = _RESEARCH.parent                # quant
_GARDEN = _RESEARCH / "hanging_garden"       # 空中花园 (2026-09-13 迁入 maker_execution_sim)
for _p in [str(_QUANT_DIR), str(_RESEARCH), str(_GARDEN), str(_HERE)]:
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 无 __main__ 保护的顶层执行脚本: import 会跑全量分析 → 只做编译检查
TOPLEVEL = ["db_probe", "factor_diagnostics", "oos_factor_check", "backtest_top3_1h"]
SKIP = {"selfcheck"}
# 已知死代码 (编译能过, 但 import 期即失败/不可运行) —— 仅提示, 不算失败
DEAD = {"backtest_top3_1h": "硬编码 Windows 路径 d:/XNLH/data/semiconductor_data.db (已不存在)"}


def guarded_modules():
    """扫描目录, 返回带 __main__ 保护的模块名 (自动适配新增/删除脚本)"""
    out = []
    for p in sorted(_HERE.glob("*.py")):
        if p.stem in SKIP or p.stem in TOPLEVEL:
            continue
        try:
            src = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if "__main__" in src:
            out.append(p.stem)
    return out


print("=" * 78)
print("凛冬堡 · 交付物自检")
print("=" * 78)

mods = guarded_modules()
bad = []
for m in mods:
    try:
        importlib.import_module(m)
        print(f"  ✅ {m}")
    except Exception as e:
        bad.append(m)
        print(f"  ❌ {m}: {type(e).__name__}: {e}")
print(f"\n  ① 可导入模块: {len(mods) - len(bad)}/{len(mods)}")

print("\n  ② 顶层执行脚本 (仅编译检查, 未 import):")
bad2 = []
for m in TOPLEVEL:
    f = _HERE / f"{m}.py"
    if not f.exists():
        print(f"     ⚠ {m}.py 不存在")
        continue
    try:
        compile(f.read_text(encoding="utf-8", errors="replace"), str(f), "exec")
        note = f"  ← {DEAD[m]}" if m in DEAD else ""
        print(f"     ✅ {m}{note}")
    except SyntaxError as e:
        bad2.append(m)
        print(f"     ❌ {m}: 语法错误 {e}")

print("\n  ③ 跨目录依赖:")
DEPS = [
    (_GARDEN / "maker_execution_sim.py", "空中花园 (standby_eval 依赖)"),
    (_RESEARCH / "factor_lab.py", "公共层"),
    (_RESEARCH / "regime_profiler.py", "公共层"),
    (_QUANT_DIR / "data" / "hyperliquid_1h.db", "数据 · HL 投研库"),
    (_QUANT_DIR / "data" / "alpha_os.db", "数据 · 生产同源"),
    (_QUANT_DIR / "data" / "universe_rolling_v2.json", "数据 · 生产池历史"),
]
deps_bad = 0
for p, note in DEPS:
    ok = p.exists()
    deps_bad += (not ok)
    print(f"     {'✅' if ok else '❌'} {p.name:<26} {note}")

print("\n  ④ 目录文件:")
files = sorted(p.name for p in _HERE.iterdir() if p.is_file())
print(f"     {len(files)} 个: " + ", ".join(files))

n_fail = len(bad) + len(bad2) + deps_bad
print(f"\n  汇总: 模块 {len(mods) - len(bad)}/{len(mods)} | "
      f"编译 {len(TOPLEVEL) - len(bad2)}/{len(TOPLEVEL)} | 依赖 {len(DEPS) - deps_bad}/{len(DEPS)}")
print("  " + ("✅ 交付物完整" if n_fail == 0 else f"❌ {n_fail} 项失败"))
sys.exit(1 if n_fail else 0)
