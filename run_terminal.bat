@echo off
chcp 65001 >nul
title XNLH Alpha Pro Terminal
echo ===================================================
echo   🚀 正在启动 XNLH Alpha Pro 金融量化交易终端...
echo ===================================================
start "" "http://127.0.0.1:8088"
python terminal_server.py 8088
pause
