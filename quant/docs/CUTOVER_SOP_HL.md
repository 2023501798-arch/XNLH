---
doc_id: RUN-002
title: Hyperliquid 生产集中割接 20 分钟标准操作规程
type: runbook
status: active
owner: quant-team
created_utc: 2026-09-08T00:00:00Z
updated_utc: 2026-09-10T00:00:00Z
supersedes: null
related:
  - quant/docs/TASK_BOARD.md
  - quant/docs/STATUS.md
---

# XNLH 生产割接标准作业程序 (SOP): 币安 -> Hyperliquid L1

> **执行窗口**: 2026-09-12 (周六) 美股周末休市期间 (推荐 08:00 - 10:00 CST / 00:00 - 02:00 UTC)  
> **核心原则**:
> 1. 停机前必须空仓（币安仓位不会自动搬家）。
> 2. 回滚救不了钱（资金离场后切回币安无意义，必须先查币安余额与仓位）。
> 3. 不预设标的池（周六现测流动性，严禁写死币安旧 5 标的）。
> 4. 真实净到账建账本（`--capital` 填 HL 实际到账，不填币安账面）。
> 5. 授权前置、割接日只动服务端（Agent 密钥与授权在周六前完成）。

---

## 阶段 0: 割接前准备 (现即可做，不占用周六窗口)

### 0.1 网页生成 Agent 并授权 (用户操作)
1. 打开 `https://app.hyperliquid.xyz/trade`
2. 连接主钱包 (Master Wallet)
3. 找到 **API / Agent** 设置页
4. 点击「生成」API 钱包，**务必立即复制保存弹出的 Agent 私钥**（仅显示一次）
5. 点击「授权API钱包」，主钱包签名确认
6. （可选）提前往 HL 充入一小笔 USDC（走 Arbitrum），确认通道畅通

### 0.2 币安 API Key 保留原则
- **严禁割接当天删除或禁用币安 API Key**。
- 必须等 Hyperliquid 实盘完整运行至少 1~2 周、策略跑稳之后，再行清理币安 Key。

---

## 阶段 1: 周六休市空仓确认与停机冷备 (T+0 ~ T+5 min)

### 1.1 空仓硬门禁
```bash
# 1. 检查币安实盘当前持仓 (必须 positions=0)
# 若美股周末收盘后仍有未平仓位，必须等待平仓或手动市价清空，绝不能带着币安持仓切系统
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/healthcheck.py --quick"
```

### 1.2 服务停机与历史冷备
```bash
# 2. SSH 登录云端服务器
ssh -i ~/.ssh/xnlh-new -p 2222 admin@8.219.7.110

# 3. 停服务
sudo systemctl stop xnlh-real
systemctl is-active xnlh-real  # 必须 inactive

# 4. 历史账本冷备 (保留 46 笔完整币安实盘)
mkdir -p /opt/xnlh/data/backup
cp /opt/xnlh/data/trading_log.db /opt/xnlh/data/backup/trading_log_binance_final_20260912.db
```

本地终端拉取备份归档：
```bash
scp -i ~/.ssh/xnlh-new -P 2222 admin@8.219.7.110:/opt/xnlh/data/backup/trading_log_binance_final_20260912.db ./quant/data/backup/
```

---

## 阶段 2: 依赖安装与代码同步 (T+5 ~ T+10 min)

```bash
# 云端安装 Hyperliquid SDK 及签名库
/opt/xnlh/.venv/bin/pip install hyperliquid-python-sdk eth-account
/opt/xnlh/.venv/bin/python -c "import hyperliquid, eth_account; print('SMOKE OK')"
```

本地执行全量部署并校验 MD5：
```bash
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/deploy.py"
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/healthcheck.py --quick"
```

---

## 阶段 3: 流动性现测、账本初始化与 K 线预热 (T+10 ~ T+20 min)

### 3.1 现测 HL 标的流动性 (严禁默认币安 5 标的)
```bash
# 在云端执行流动性三道硬门禁审计，产出合格白名单
/opt/xnlh/.venv/bin/python /opt/xnlh/quant/scripts/audit_hl_liquidity.py
```
> **注意**：`audit_hl_liquidity.py` 输出的白名单是全市场的**流动性合格筛子**（可能几十只）。
> **交易池（pool_symbols）必须由人工从白名单中核准指定具体的 N 只（如 5 只）**，严禁把整个白名单当作交易池。

### 3.2 资金确认与建账
- 确认资金已从币安划转提现至 Arbitrum 并充入 HL 主钱包。
- 登录 HL 网页或运行审计脚本，读取**实际到账的可用保证金金额**（扣除 Gas 与手续费后的净值，如 785.50，不要盲目填 799.32 或 500）。

```bash
# 按实际到账金额及核准的标的初始化账本 (未传 --symbols 会直接报错退出)
/opt/xnlh/.venv/bin/python /opt/xnlh/quant/scripts/init_trading_db.py \
  --capital <实际到账金额> \
  --db /opt/xnlh/data/trading_log.db \
  --clean \
  --provision-hl \
  --symbols <核准的N只标的逗号分隔，例如 ARM,MRVL,NBIS,XYZ-SMSN,SNDK>
```

### 3.3 预热 K 线数据
```bash
# 回填核准标的的 200 根 1H K 线入 alpha_os.db
/opt/xnlh/.venv/bin/python /opt/xnlh/quant/scripts/backfill_hl_history.py \
  --symbols <核准的N只标的逗号分隔> \
  --hours 200
```

---

## 阶段 4: 配置切换与点火前测试网真单演练 (T+20 ~ T+25 min)

### 4.1 云端环境配置
在云端 `/opt/xnlh/.env` 配置：
```bash
EXCHANGE_TYPE=hyperliquid
HL_AGENT_PRIVATE_KEY=0x...   # 阶段 0 生成并保存的 Agent 私钥
HL_MASTER_ADDRESS=0x...      # 用户主钱包地址
```

### 4.2 只读连通性校验
```bash
/opt/xnlh/.venv/bin/python /opt/xnlh/quant/scripts/audit_hl_account.py
# 确认显示正确的 Master 地址、已入账的净值、仓位为 0
```

### 4.3 点火前测试网真单演练 (严禁用主网真钱试单)
主网点火前，必须在 Hyperliquid Testnet 完成一次真实发单、查单与撤单演练，确认云端环境与 L1 节点通信、签名、Nonce 完整无误：
```bash
# 运行测试网发单/撤单全流程演练 (T-10/T-11)
/opt/xnlh/.venv/bin/python /opt/xnlh/quant/scripts/testnet_rehearsal_hl.py
# 确认:
# - Testnet 订单成功挂出并查询到 orderId
# - 撤单请求成功执行，无孤儿单残留
```

---

## 阶段 5: 启动服务与盘后核验 (T+25 ~ T+30 min)


```bash
# 启动实盘服务
sudo systemctl start xnlh-real

# 观察首轮循环日志
journalctl -u xnlh-real -n 50 -f
# 确认:
# - 无 CRITICAL / Traceback
# - 日志显示 Exchange: hyperliquid
# - BarWatch 哨兵已装载
```

打开面板：`http://8.219.7.110:5002`
- **净值**：与 HL 实际到账本金一致
- **交易数**：Trade #0
- **标的池**：与审计通过并配置的标的一致

---

## 阶段 6: 异常处理与回滚现实约束

> **警告：回滚只能拉回程序代码，救不了已转移的资金！**

切回币安前必须先核对：
1. **资金位置**：若资金已充入 HL，币安账户为空，此时将程序切回币安实盘会因「可用保证金不足」导致报错。
2. **币安仓位**：币安账户是否仍保持 0 仓位。

### 应急回滚步骤（仅在资金未转移或已转回币安前提下成立）：
```bash
sudo systemctl stop xnlh-real
# 还原备份数据库
cp /opt/xnlh/data/backup/trading_log_binance_final_20260912.db /opt/xnlh/data/trading_log.db
# 还原 .env 配置
sed -i 's/EXCHANGE_TYPE=hyperliquid/EXCHANGE_TYPE=binance/g' /opt/xnlh/.env
# 启动
sudo systemctl start xnlh-real
```
若资金已在 HL 且不想回跨：保持 `xnlh-real` 停止，排查 HL 报错原因，切忌在币安无资金状态下盲目拉起币安实盘。

