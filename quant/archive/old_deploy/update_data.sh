#!/bin/bash
# 更新 K 线数据

SERVER="ubuntu@43.160.193.84"
KEY="~/.ssh/xnlh-new"

echo "=== 更新 K 线数据 ==="

# 同步数据库
echo "同步 market_data.duckdb..."
scp -i $KEY D:/lianghua/data_hub/market_data.duckdb $SERVER:/opt/xnlh/data_hub/

echo "完成!"
