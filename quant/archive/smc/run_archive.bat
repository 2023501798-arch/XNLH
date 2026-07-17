@echo off
echo === XNLH Quant Archive ===
echo 归档旧 SMC 系统，保留活跃文件
echo.

cd /d D:\XNLH\quant

:: 创建子目录
mkdir archive_smc\engine 2>nul
mkdir archive_smc\trader 2>nul
mkdir archive_smc\data 2>nul
mkdir archive_smc\dashboard 2>nul
mkdir archive_smc\research 2>nul
mkdir archive_smc\tests 2>nul

:: 归档旧生产代码
echo [1/5] 归档旧生产代码...
move run.py archive_smc\ >nul 2>&1
move config.py archive_smc\ >nul 2>&1
move logger.py archive_smc\ >nul 2>&1
move notifier.py archive_smc\ >nul 2>&1
move position_monitor.py archive_smc\ >nul 2>&1
move system_monitor.py archive_smc\ >nul 2>&1
move audit_logger.py archive_smc\ >nul 2>&1

:: 归档 engine 目录
echo [2/5] 归档 engine/...
move engine\__init__.py archive_smc\engine\ >nul 2>&1
move engine\smc_engine.py archive_smc\engine\ >nul 2>&1
move engine\signal_manager.py archive_smc\engine\ >nul 2>&1
move engine\risk_manager.py archive_smc\engine\ >nul 2>&1

:: 归档 trader 目录
echo [3/5] 归档 trader/...
move trader\*.py archive_smc\trader\ >nul 2>&1

:: 归档 data 目录
echo [4/5] 归档 data/...
move data\*.py archive_smc\data\ >nul 2>&1
move data\*.db archive_smc\data\ >nul 2>&1

:: 归档 dashboard
echo [5/5] 归档 dashboard/...
move dashboard\*.py archive_smc\dashboard\ >nul 2>&1
if exist dashboard\frontend (
    xcopy /E /I /Q dashboard\frontend archive_smc\dashboard\frontend >nul 2>&1
    rmdir /S /Q dashboard\frontend >nul 2>&1
)

:: 归档研究脚本
echo 归档研究脚本...
move research archive_smc\ >nul 2>&1

:: 归档回测脚本
echo 归档回测脚本...
move backtest_*.py archive_smc\ >nul 2>&1

:: 归档工具脚本
echo 归档工具脚本...
move check_db.py archive_smc\ >nul 2>&1
move check_signals.py archive_smc\ >nul 2>&1
move fetch_1min.py archive_smc\ >nul 2>&1
move signal_dist.py archive_smc\ >nul 2>&1

:: 归档测试
move tests archive_smc\ >nul 2>&1

:: 清理空目录
rmdir engine 2>nul
rmdir trader 2>nul
rmdir data 2>nul
rmdir dashboard 2>nul
rmdir tests 2>nul

echo.
echo === 归档完成 ===
echo.
echo 保留的活跃文件:
dir /b *.py *.md 2>nul
echo.
echo 归档内容:
dir /b archive_smc\ 2>nul
pause
