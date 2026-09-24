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
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent      # quant/research/lindongbao
_RESEARCH = _HERE.parent                     # quant/research
_QUANT_DIR = _RESEARCH.parent                # quant
_GARDEN = _RESEARCH / "hanging_garden"       # 空中花园 (2026-09-13 迁入 maker_execution_sim)
# 2026-09-21 结构分层: tools/ 现役工具 · studies/ 一次性结题研究 · 跨线模块在花园 tools/
_SUBDIRS = [_HERE, _HERE / "tools", _HERE / "studies",
            _GARDEN, _GARDEN / "tools", _GARDEN / "studies", _RESEARCH]
for _p in [str(_QUANT_DIR)] + [str(x) for x in reversed(_SUBDIRS)]:
    if _p in sys.path:
        sys.path.remove(_p)
    sys.path.insert(0, _p)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 无 __main__ 保护的顶层执行脚本: import 会跑全量分析 → 只做编译检查
# (2026-09-14: backtest_top3_1h 已作为死代码删除, 见 RESEARCH_TRIAGE §七)
TOPLEVEL = ["db_probe", "factor_diagnostics", "oos_factor_check"]
SKIP = {"selfcheck"}
# 已知死代码 (编译能过, 但 import 期即失败/不可运行) —— 仅提示, 不算失败
DEAD = {}


def _all_scripts():
    """按分层目录收集脚本 → (模块名, 所在子目录 Path)"""
    out = []
    for d in (_HERE, _HERE / "tools", _HERE / "studies"):
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.py")):
            out.append((p.stem, p))
    return out


def guarded_modules():
    """扫描分层目录, 返回带 `__main__` 保护的模块名 (自动适配新增/删除脚本)"""
    out = []
    for stem, p in _all_scripts():
        if stem in SKIP or stem in TOPLEVEL:
            continue
        try:
            src = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if "__main__" in src:
            out.append(stem)
    return out


def find_script(name):
    """在顶层与 tools/ studies/ 里找脚本 (迁移后路径不再唯一)"""
    for stem, p in _all_scripts():
        if stem == name:
            return p
    return _HERE / f"{name}.py"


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
    f = find_script(m)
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
    (_GARDEN / "tools" / "maker_execution_sim.py", "空中花园 tools/ (standby_eval 依赖)"),
    (_RESEARCH / "factor_lab.py", "公共层"),
    (_RESEARCH / "regime_profiler.py", "公共层"),
    (_QUANT_DIR / "data" / "hyperliquid_1h.db", "数据 · HL 投研路径 (软链, 见 ⑤)"),
    (_QUANT_DIR / "data" / "alpha_os.db", "数据 · 生产同源"),
    (_QUANT_DIR / "data" / "universe_rolling_v2.json", "数据 · 生产池历史"),
]
deps_bad = 0
for p, note in DEPS:
    ok = p.exists()
    deps_bad += (not ok)
    print(f"     {'✅' if ok else '❌'} {p.name:<26} {note}")

# ---------------------------------------------------------------- ⑤ 数据契约真判定
# 为什么必须有这一节: ③ 只验"路径存在", 而 2026-09-20 的路径收口把两个库软链成
# **同一个物理文件** —— ③ 照样两个 ✅, 但凛冬堡五关的「[5] 跨库复现」已经退化成
# 同库自比、恒通过。**存在性检查无法发现语义塌陷**, 所以这里做真判定。
print("\n  ⑤ 数据契约真判定 (非存在性):")
contract_bad = 0

hl_p = _QUANT_DIR / "data" / "hyperliquid_1h.db"
ao_p = _QUANT_DIR / "data" / "alpha_os.db"
try:
    same = (hl_p.exists() and ao_p.exists()
            and os.path.samefile(os.path.realpath(hl_p), os.path.realpath(ao_p)))
except OSError:
    same = False
if same:
    # 塌陷本身不再是缺陷 —— 缺陷是"塌陷了且无人处理"。五关第 [5] 关已实现
    # 自动降级 (库内流动性域复现), 所以这里只要求降级确实存在, 否则算失败。
    ffg = find_script("factor_five_gate").read_text(encoding="utf-8", errors="replace")
    if "流动性域复现" in ffg and "samefile" in ffg:
        print("     ⚠ 双库塌陷 (hyperliquid_1h.db = alpha_os.db 同一物理文件)")
        print("        ✅ factor_five_gate [5] 已实现自动降级 (库内流动性域复现) → 不阻断")
    else:
        contract_bad += 1
        print("     ❌ 双库塌陷, 且 factor_five_gate 的 [5] 未实现降级")
        print("        → 该关正在做同库自比的恒真判定, 结果不可信")
else:
    print("     ✅ 双库为不同物理文件 (跨库复现可用)")

try:
    from thresh_scan import list_symbols, production_universe  # noqa: E402
    wl = production_universe()
    if not wl:
        contract_bad += 1
        print("     ❌ 生产白名单源不可读 (universe/universe.db.symbols.base_asset)")
    else:
        pool = set(list_symbols(str(ao_p), 2000))
        stray = sorted(s for s in pool if s not in wl)
        if stray:
            contract_bad += 1
            print(f"     ❌ 现役池 {len(pool)} 只中 {len(stray)} 只不在白名单: {stray[:6]}")
        else:
            print(f"     ✅ 白名单 {len(wl)} 只可读 ∧ 现役池 {len(pool)} 只 ⊆ 白名单")
except Exception as e:                                        # noqa: BLE001
    contract_bad += 1
    print(f"     ❌ 白名单校验无法执行: {type(e).__name__}: {e}")

g_clean = _GARDEN / "data" / "l2_clean"
n_pq = len(list(g_clean.glob("sym=*/**/*.parquet"))) if g_clean.exists() else 0
if n_pq:
    print(f"     ✅ 空中花园 L2 clean 层就绪 ({n_pq} 个 Parquet 文件)")
else:
    print("     ⚠ 空中花园 L2 clean 层为空 —— 需跑 l2_etl.py (仅高频线受阻, 不计失败)")

print("\n  ④ 分层文件清点:")
for label, d in (("顶层 (入口+报告)", _HERE), ("tools/ 现役工具", _HERE / "tools"),
                 ("studies/ 结题研究", _HERE / "studies")):
    if not d.is_dir():
        print(f"     {label}: (不存在)")
        continue
    names = sorted(p.name for p in d.iterdir() if p.is_file())
    print(f"     {label}: {len(names)} 个")
    if label.startswith("顶层"):
        print("        " + ", ".join(names))
    else:
        print("        " + ", ".join(n[:-3] for n in names if n.endswith(".py")))

n_fail = len(bad) + len(bad2) + deps_bad + contract_bad
print(f"\n  汇总: 模块 {len(mods) - len(bad)}/{len(mods)} | "
      f"编译 {len(TOPLEVEL) - len(bad2)}/{len(TOPLEVEL)} | 依赖 {len(DEPS) - deps_bad}/{len(DEPS)} | "
      f"契约 {2 - min(contract_bad, 2)}/2")
print("  " + ("✅ 交付物完整" if n_fail == 0 else f"❌ {n_fail} 项失败"))
sys.exit(1 if n_fail else 0)
