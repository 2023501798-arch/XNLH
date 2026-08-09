@echo off
cd /d D:\XNLH\quant
chcp 65001 >nul 2>&1
python -m strategies.btc_trend.tests.test_phase3 2>&1
echo.
echo === DONE ===
pause
