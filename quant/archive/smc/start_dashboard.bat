@echo off
chcp 65001 >nul

echo ========================================
echo   XNLH 量化交易系统 - Dashboard
echo ========================================
echo.

:: 安装 Python 依赖
echo [1/3] 安装 Python 依赖...
cd /d D:\XNLH\quant\dashboard
pip install -r requirements.txt -q

:: 安装前端依赖
echo [2/3] 安装前端依赖...
cd /d D:\XNLH\quant\dashboard\frontend
call npm install

:: 启动后端 API
echo [3/3] 启动服务...
echo.
echo 后端 API: http://localhost:5002
echo 前端页面: http://localhost:5173
echo.

:: 后台启动 API
cd /d D:\XNLH\quant\dashboard
start "XNLH API" python api.py

:: 等待 API 启动
timeout /t 2 /nobreak >nul

:: 启动前端开发服务器
cd /d D:\XNLH\quant\dashboard\frontend
call npm run dev
