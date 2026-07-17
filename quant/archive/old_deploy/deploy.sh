#!/bin/bash
# SMC 量化系统部署脚本

SERVER="ubuntu@43.160.193.84"
KEY="~/.ssh/xnlh-new"
REMOTE_DIR="/opt/xnlh/smc"

echo "=== SMC 量化系统部署 ==="
echo ""

# 1. 创建远程目录
echo "[1/6] 创建远程目录..."
ssh -i $KEY $SERVER "mkdir -p $REMOTE_DIR/{engine,trader,data,dashboard,tests,logs}"

# 2. 同步核心文件
echo "[2/6] 同步核心文件..."
scp -i $KEY -r D:/XNLH/quant/*.py $SERVER:$REMOTE_DIR/
scp -i $KEY -r D:/XNLH/quant/engine/*.py $SERVER:$REMOTE_DIR/engine/
scp -i $KEY -r D:/XNLH/quant/trader/*.py $SERVER:$REMOTE_DIR/trader/
scp -i $KEY -r D:/XNLH/quant/data/*.py $SERVER:$REMOTE_DIR/data/
scp -i $KEY -r D:/XNLH/quant/dashboard/*.py $SERVER:$REMOTE_DIR/dashboard/
scp -i $KEY -r D:/XNLH/quant/dashboard/*.html $SERVER:$REMOTE_DIR/dashboard/
scp -i $KEY -r D:/XNLH/quant/dashboard/*.png $SERVER:$REMOTE_DIR/dashboard/
scp -i $KEY -r D:/XNLH/quant/tests/*.py $SERVER:$REMOTE_DIR/tests/
scp -i $KEY D:/XNLH/quant/requirements.txt $SERVER:$REMOTE_DIR/

# 3. 同步服务文件
echo "[3/6] 同步服务文件..."
scp -i $KEY D:/XNLH/quant/smc.service $SERVER:/tmp/
scp -i $KEY D:/XNLH/quant/smc-dashboard.service $SERVER:/tmp/

# 4. 安装依赖
echo "[4/6] 安装依赖..."
ssh -i $KEY $SERVER "cd $REMOTE_DIR && /opt/xnlh/.venv/bin/pip install -r requirements.txt -q"

# 5. 配置服务
echo "[5/6] 配置服务..."
ssh -i $KEY $SERVER "
    sudo cp /tmp/smc.service /etc/systemd/system/
    sudo cp /tmp/smc-dashboard.service /etc/systemd/system/
    sudo systemctl daemon-reload
    sudo systemctl enable smc smc-dashboard
"

# 6. 启动服务
echo "[6/6] 启动服务..."
ssh -i $KEY $SERVER "
    sudo systemctl start smc-dashboard
    sudo systemctl start smc
"

echo ""
echo "=== 部署完成 ==="
echo ""
echo "Dashboard: http://43.160.193.84:5002"
echo ""
echo "查看状态:"
echo "  ssh -i $KEY $SERVER 'sudo systemctl status smc smc-dashboard'"
echo ""
echo "查看日志:"
echo "  ssh -i $KEY $SERVER 'tail -f /opt/xnlh/smc/logs/smc.log'"
