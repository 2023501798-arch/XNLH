"""
归档旧 SMC 系统，保留活跃文件
"""
import shutil
from pathlib import Path

quant = Path(r'D:\XNLH\quant')
archive = quant / 'archive_smc'

# 活跃文件（不移动）
KEEP = {
    'engine_sltp.py',
    'shadow_trader.py',
    'shadow_trader_cloud.py',
    'shadow_config.py',
    'risk_report.py',
    'QUANT_SYSTEM_REPORT.md',
    'do_archive.py',
    'archive_smc',
    '__init__.py',
    '.venv',
    '__pycache__',
    '.claude',
    'dashboard',  # frontend 需要特殊处理
}

def should_keep(name):
    return name in KEEP

def move_item(src, dst_dir):
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / src.name
    if dst.exists():
        if src.is_dir():
            shutil.rmtree(dst)
        else:
            dst.unlink()
    shutil.move(str(src), str(dst))
    print(f"  -> {src.name}")

# 1. 移动顶层 .py 文件
print("=== 归档顶层文件 ===")
for f in quant.glob('*.py'):
    if should_keep(f.name):
        print(f"  [保留] {f.name}")
        continue
    move_item(f, archive)

# 2. 移动顶层 .md 文件（除活跃的）
print("\n=== 归档 .md 文件 ===")
for f in quant.glob('*.md'):
    if should_keep(f.name):
        print(f"  [保留] {f.name}")
        continue
    move_item(f, archive)

# 3. 移动 engine/ 目录
print("\n=== 归档 engine/ ===")
engine_dir = quant / 'engine'
if engine_dir.exists():
    move_item(engine_dir, archive)

# 4. 移动 trader/ 目录
print("\n=== 归档 trader/ ===")
trader_dir = quant / 'trader'
if trader_dir.exists():
    move_item(trader_dir, archive)

# 5. 移动 data/ 目录
print("\n=== 归档 data/ ===")
data_dir = quant / 'data'
if data_dir.exists():
    move_item(data_dir, archive)

# 6. 移动 research/ 目录
print("\n=== 归档 research/ ===")
research_dir = quant / 'research'
if research_dir.exists():
    move_item(research_dir, archive)

# 7. 移动 tests/ 目录
print("\n=== 归档 tests/ ===")
tests_dir = quant / 'tests'
if tests_dir.exists():
    move_item(tests_dir, archive)

# 8. 移动 backtest_*.py
print("\n=== 归档 backtest_*.py ===")
for f in quant.glob('backtest_*.py'):
    move_item(f, archive)

# 9. 移动工具脚本
print("\n=== 归档工具脚本 ===")
for name in ['check_db.py', 'check_signals.py', 'fetch_1min.py', 'signal_dist.py']:
    f = quant / name
    if f.exists():
        move_item(f, archive)

# 10. 移动 dashboard
print("\n=== 归档 dashboard/ ===")
dashboard_dir = quant / 'dashboard'
if dashboard_dir.exists():
    move_item(dashboard_dir, archive)

# 验证
print("\n" + "=" * 50)
print("归档完成。剩余活跃文件：")
print("=" * 50)
for f in sorted(quant.iterdir()):
    if f.name.startswith('.'):
        continue
    if f.is_file():
        print(f"  {f.name}")
    elif f.is_dir() and f.name != 'archive_smc':
        print(f"  {f.name}/")

print("\n归档内容：")
for f in sorted(archive.iterdir()):
    if f.is_file():
        print(f"  {f.name}")
    elif f.is_dir():
        count = len(list(f.rglob('*')))
        print(f"  {f.name}/ ({count} items)")
