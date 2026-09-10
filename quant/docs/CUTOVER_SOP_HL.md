# XNLH 生产割接标准作业程序 (SOP): 币安 -> Hyperliquid L1

> **执行窗口**: 2026-09-12 (周六) 美股周末休市期间 (推荐 08:00 - 10:00 CST / 00:00 - 02:00 UTC)  
> **预计耗时**: 30 分钟  
> **核心原则**: 资产绝对自托管、历史零包袱归档、生产无资金敞口、3 分钟一键回滚  
> **责任范围**:
>   - 工程师负责: 依赖安装、代码部署、DB 冷备与初始化、K 线预热、服务点火与门禁对账
>   - 用户负责: 在 Hyperliquid 网页端点一次 "Approve Agent" 授权公钥

---

## 阶段 0: 割接前 5 分钟检查 (Pre-Flight Check)

在执行任何停机操作前，在本地 WSL 终端确认本地代码库全绿且云端无未结持仓：

```bash
# 1. 本地门禁检验 (必须 7/7 PASS)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/code_check.py --skip-blind"

# 2. 云端当前状态与持仓确认 (必须 positions=0, 美股休市全平仓)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/healthcheck.py --quick"
```

---

## 阶段 1: 关停币安实盘与历史归档 (T+0 ~ T+5 min)

```bash
# 1. SSH 登录云端服务器
ssh -i ~/.ssh/xnlh-new -p 2222 admin@8.219.7.110

# 2. 关停币安实盘服务
sudo systemctl stop xnlh-real

# 3. 确认服务已退出且释放进程锁
systemctl is-active xnlh-real  # 输出 inactive

# 4. 云端历史账本永久冷备归档
mkdir -p /opt/xnlh/data/backup
cp /opt/xnlh/data/trading_log.db /opt/xnlh/data/backup/trading_log_binance_final_20260912.db
```

在本地终端执行 SCP 拉取历史数据库留存：
```bash
# 本地终端执行拉取
scp -i ~/.ssh/xnlh-new -P 2222 admin@8.219.7.110:/opt/xnlh/data/backup/trading_log_binance_final_20260912.db ./quant/data/backup/
```

---

## 阶段 2: 云端依赖安装与全量代码同步 (T+5 ~ T+12 min)

```bash
# 1. 云端虚拟环境补齐 Hyperliquid 官方 SDK 与以太坊签名库
/opt/xnlh/.venv/bin/pip install hyperliquid-python-sdk eth-account

# 2. 导入冒烟验证 (必须输出 SMOKE OK)
/opt/xnlh/.venv/bin/python -c "import hyperliquid, eth_account; print('SMOKE OK')"
```

在本地终端执行全量部署并校验 MD5：
```bash
# 本地终端执行部署
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/deploy.py"

# 本地验证云端 MD5 与健康度 (此时关键文件必须 13/13 PASS)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/healthcheck.py --quick"
```

---

## 阶段 3: 纯净账本初始化与 1H K 线预热 (T+12 ~ T+18 min)

```bash
# 1. 云端就地初始化 500U 纯净账本 (重置 trades/orders/equity, 预置 HL 标的池)
/opt/xnlh/.venv/bin/python /opt/xnlh/quant/scripts/init_trading_db.py --capital 500.0 --db /opt/xnlh/data/trading_log.db --clean --provision-hl

# 2. 云端预热拉取 5 标的最近 200 根 1H K 线入库 (确保 AlphaEngine 72 根门禁不拒单)
/opt/xnlh/.venv/bin/python /opt/xnlh/quant/scripts/backfill_hl_history.py --symbols ARM,MRVL,NBIS,SAMSUNG,SNDK --hours 200
```

---

## 阶段 4: Agent 钱包授权与环境变量热切 (T+18 ~ T+24 min)

### 4.1 用户授权动作 (网页端，只需 1 分钟)
1. 打开 Hyperliquid 官方页面：`https://app.hyperliquid.xyz/trade`
2. 连接资金主钱包 (Master Wallet)
3. 点击右上角设置 / API / Agent，选择 **"Approve Agent"**
4. 输入给定的 Agent 公钥地址，在钱包（如 MetaMask / Rabby）点击签名确认。

### 4.2 云端环境配置
在云端编辑 `/opt/xnlh/.env`：
```bash
# 切换交易所类型为 hyperliquid
EXCHANGE_TYPE=hyperliquid

# 填入经授权的 Agent 专属私钥与资金主钱包地址
HL_AGENT_PRIVATE_KEY=0x...
HL_MASTER_ADDRESS=0x...
```

### 4.3 鉴权与只读联调自检
在云端终端运行账户只读审计，确认资金与签名通畅：
```bash
/opt/xnlh/.venv/bin/python /opt/xnlh/quant/scripts/audit_hl_account.py
# 预期输出: 识别 Master 地址, 账户净值显示 500 USDC, 仓位 0
```

---

## 阶段 5: 启动点火与终检验收 (T+24 ~ T+30 min)

```bash
# 1. 云端启动实盘服务
sudo systemctl start xnlh-real

# 2. 观察首个循环日志 (持续 30 秒)
journalctl -u xnlh-real -n 50 -f
# 确认:
# - 无 CRITICAL / Traceback
# - 打印 Exchange: hyperliquid
# - BarWatch 哨兵已装载，并在下一个整点开始监听 candleSnapshot
```

### 5.1 面板核验
浏览器打开实盘作战大屏：`http://8.219.7.110:5002`
- **净值**：显示 $500.00 (曲线从零起跑，干净利落)
- **交易列表**：Trade #0，无历史遗留
- **标的池**：ARM, MRVL, NBIS, SAMSUNG, SNDK 5 标的全部 active

---

## 阶段 6: 应急一键回滚预案 (Rollback Plan, < 3 分钟)

> **触发条件**: 云端由于网络风控、Agent 鉴权失败、或 Hyperliquid 官方节点异常阻断启动。

若割接在 30 分钟内无法通过门禁，立即执行无损回滚，切回币安备用状态：

```bash
# 1. 停机
sudo systemctl stop xnlh-real

# 2. 还原币安最终历史账本
cp /opt/xnlh/data/backup/trading_log_binance_final_20260912.db /opt/xnlh/data/trading_log.db

# 3. 还原 .env 配置
sed -i 's/EXCHANGE_TYPE=hyperliquid/EXCHANGE_TYPE=binance/g' /opt/xnlh/.env

# 4. 重启币安服务
sudo systemctl start xnlh-real

# 5. 验收
python /opt/xnlh/quant/scripts/healthcheck.py --quick
# 确认恢复币安实盘 46 笔历史与平稳运行
```
