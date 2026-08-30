"""
XNLH 统一路径与环境配置解析器 (Path & Environment Resolver)
=========================================================
自动识别运行环境 (Windows 本地开发 vs Linux 云端生产)，
提供全局统一、跨平台的单一数据源与路径常量，彻底消除硬编码路径。
"""

import os
from pathlib import Path

# 1. 项目根目录计算 (从当前文件向上推导两级: quant/config/paths.py -> quant -> root)
CURRENT_FILE_DIR = Path(__file__).resolve().parent
QUANT_DIR = CURRENT_FILE_DIR.parent
PROJECT_ROOT = QUANT_DIR.parent

def _has_valid_db(p: Path) -> bool:
    try:
        return p.exists() and any(f.is_file() and f.stat().st_size > 1024 for f in p.glob('*.db'))
    except Exception:
        return False

# 2. 核心数据目录 (优先环境变量 XNLH_DATA_DIR，其次探测实际包含有效 *.db (>1KB) 的真实数据路径)
_ENV_DATA_DIR = os.environ.get('XNLH_DATA_DIR')
if _ENV_DATA_DIR:
    DATA_DIR = Path(_ENV_DATA_DIR).resolve()
elif _has_valid_db(PROJECT_ROOT / 'data'):
    DATA_DIR = (PROJECT_ROOT / 'data').resolve()
elif _has_valid_db(QUANT_DIR / 'data'):
    DATA_DIR = (QUANT_DIR / 'data').resolve()
else:
    DATA_DIR = (PROJECT_ROOT / 'data').resolve()

# 3. 核心数据库与存储路径 (Single Source of Truth)
DB_ALPHA_OS = str(DATA_DIR / 'alpha_os.db')
DB_MARKET_DUCKDB = str(DATA_DIR / 'market_data.duckdb')

# 4. 日志、报告与锁文件路径
LOGS_DIR = str(QUANT_DIR / 'logs')
REPORTS_DIR = str(QUANT_DIR / 'reports')
LOCKS_DIR = str(QUANT_DIR)

# 确保基础目录存在
os.makedirs(str(DATA_DIR), exist_ok=True)
os.makedirs(LOGS_DIR, exist_ok=True)
os.makedirs(REPORTS_DIR, exist_ok=True)


def get_db_path(db_name: str = 'alpha_os.db') -> str:
    """获取指定数据库的绝对路径"""
    return str(DATA_DIR / db_name)


if __name__ == '__main__':
    print("XNLH Paths Configuration:")
    print(f"  PROJECT_ROOT: {PROJECT_ROOT}")
    print(f"  QUANT_DIR:    {QUANT_DIR}")
    print(f"  DATA_DIR:     {DATA_DIR}")
    print(f"  DB_ALPHA_OS:  {DB_ALPHA_OS}")
