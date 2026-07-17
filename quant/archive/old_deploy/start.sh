#!/bin/bash
# SMC 量化交易系统启动脚本

cd /opt/xnlh/smc

# 安装依赖
pip install -r requirements.txt -q

# 启动 Dashboard（后台）
python dashboard/api.py &
DASHBOARD_PID=$!

# 启动主程序
python run.py --loop

# 清理
kill $DASHBOARD_PID 2>/dev/null
