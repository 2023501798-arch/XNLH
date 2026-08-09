@echo off
cd /d D:\XNLH\quant
echo === Running Signal Consistency Test ===
echo.
python -m strategies.btc_trend.tests.test_signal 2>&1
echo.
echo === DONE ===
pause
