"""清理服务器上不需要的文件"""
import subprocess
import sys

def run_cmd(cmd):
    """运行命令并返回结果"""
    result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    return result.returncode, result.stdout, result.stderr

def main():
    print("="*60)
    print("SERVER CLEANUP")
    print("="*60)

    # 需要保留的目录
    keep_dirs = [
        'alpha', 'alpha_os', 'backtest', 'dashboard', 'data', 'db',
        'docs', 'execution', 'factor_library', 'features', 'knowledge',
        'logs', 'quant', 'regime', 'reports', 'research', 'risk',
        'scripts', 'strategies', 'trading', 'validation', 'validators',
        '.venv', '.env'
    ]

    # 需要删除的目录
    delete_dirs = [
        'dca',           # DCA系统已停止
        'shadow',        # Shadow系统已关闭
        'archive',       # 归档目录
        'experiment',    # 实验目录
    ]

    # 需要删除的文件
    delete_files = [
        'run_shadow.py',        # Shadow启动脚本
        'ARCHITECTURE.md',      # 架构文档（本地有）
        'BACKLOG.md',           # 积压文档
        'DECISIONS.md',         # 决策文档
        'OPS_LOG.md',           # 运维日志
        'OPTIMIZATION_PLAN.md', # 优化计划
        'ROADMAP.md',           # 路线图
        'SYSTEM_REPORT.md',     # 系统报告
        'xnlh-dashboard.service', # 服务文件（已安装）
        'xnlh-data.service',      # 服务文件（已安装）
        'xnlh-real.service',      # 服务文件（已安装）
    ]

    print("\n--- Directories to delete ---")
    for d in delete_dirs:
        print(f"  {d}")

    print("\n--- Files to delete ---")
    for f in delete_files:
        print(f"  {f}")

    print("\n--- Proceed with cleanup? ---")
    response = input("Type 'yes' to confirm: ")
    if response.lower() != 'yes':
        print("Cleanup cancelled.")
        return

    # 执行删除
    print("\n--- Deleting directories ---")
    for d in delete_dirs:
        cmd = f"rm -rf /opt/xnlh/{d}"
        code, stdout, stderr = run_cmd(cmd)
        if code == 0:
            print(f"  Deleted: {d}")
        else:
            print(f"  Failed to delete {d}: {stderr}")

    print("\n--- Deleting files ---")
    for f in delete_files:
        cmd = f"rm -f /opt/xnlh/{f}"
        code, stdout, stderr = run_cmd(cmd)
        if code == 0:
            print(f"  Deleted: {f}")
        else:
            print(f"  Failed to delete {f}: {stderr}")

    # 清理临时文件
    print("\n--- Cleaning temp files ---")
    cmd = "rm -f /tmp/check_*.py /tmp/cancel_*.py"
    code, stdout, stderr = run_cmd(cmd)
    print(f"  Cleaned temp files")

    print("\n--- Cleanup complete ---")

    # 显示剩余目录
    print("\n--- Remaining directories ---")
    code, stdout, stderr = run_cmd("ls -la /opt/xnlh/ | grep '^d'")
    print(stdout)

if __name__ == '__main__':
    main()
