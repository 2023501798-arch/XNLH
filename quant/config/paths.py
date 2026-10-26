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
def _resolve_db_alpha_os() -> str:
    # 测试隔离期间不使用全局内存镜像，保持测试私有目录不变量
    shm_dir = os.environ.get('XNLH_SHM_DATA_DIR')
    if shm_dir and not os.environ.get('XNLH_TEST_ISOLATION'):
        shm_p = Path(shm_dir) / 'alpha_os.db'
        try:
            if shm_p.exists() and shm_p.stat().st_size > 1024:
                return str(shm_p)
        except OSError:
            pass
    return str(DATA_DIR / 'alpha_os.db')

DB_ALPHA_OS = _resolve_db_alpha_os()
DB_MARKET_DUCKDB = str(DATA_DIR / 'market_data.duckdb')

# 4. 日志、报告与锁文件路径
LOGS_DIR = str(QUANT_DIR / 'logs')
REPORTS_DIR = str(QUANT_DIR / 'reports')
LOCKS_DIR = str(QUANT_DIR)

# 仅声明路径；父目录由实际写入入口创建，导入/只读查询不产生文件副作用。


def get_db_path(db_name: str = 'alpha_os.db') -> str:
    """获取指定数据库的绝对路径。若配置了只读内存镜像且非测试隔离模式，优先返回内存镜像路径。"""
    shm_dir = os.environ.get('XNLH_SHM_DATA_DIR')
    if shm_dir and not os.environ.get('XNLH_TEST_ISOLATION'):
        shm_p = Path(shm_dir) / db_name
        try:
            if shm_p.exists() and shm_p.stat().st_size > 1024:
                return str(shm_p)
        except OSError:
            pass
    return str(DATA_DIR / db_name)


if __name__ == '__main__':
    print("XNLH Paths Configuration:")
    print(f"  PROJECT_ROOT: {PROJECT_ROOT}")
    print(f"  QUANT_DIR:    {QUANT_DIR}")
    print(f"  DATA_DIR:     {DATA_DIR}")
    print(f"  DB_ALPHA_OS:  {DB_ALPHA_OS}")
