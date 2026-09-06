# Hyperliquid 去中心化 L1 量化交易子系统架构手册

> **状态**: 架构立项与长久化模块初始搭建 (2026-09-06, [DEC-20260906-01])  
> **定位**: XNLH 平台去中心化、冷钱包自托管（Self-Custody）的核心长远基础设施

---

## 一、立项背景与核心宗旨

针对中心化交易所（CEX，如币安、OKX）存在的不可控信用风险与运营痛点，XNLH 决定将 Hyperliquid L1 确立为核心的去中心化长久化接入目标：

1. **资产绝对自托管（Self-Custody）**：
   - 资金存放于用户完全控制的 Arbitrum / Hyperliquid L1 智能合约中，私钥在自己手中，杜绝 CEX 倒闭、暴雷、跑路或冻结账户的对手方风险。
2. **Agent Wallet 代理钱包安全架构（最高级别风控）**：
   - 用户的冷钱包（Master Wallet / Ledger / Trezor / MetaMask）离线保管资产所有权；
   - 生产云端服务器（如 `/opt/xnlh`）**仅持有一份经过主钱包授权的 Agent Wallet（代理私钥）**；
   - **核心安全红线**：Agent Wallet 仅拥有撮合下单与撤单权限，**在协议层绝对无法发起资产提现**。即便云端服务器发生极端安全泄露，黑客也无法转移主钱包资产。
3. **极速高频撮合（HyperBFT 0.2s 级出块）**：
   - 纯链上全内存订单簿，出块延迟约 0.2 秒，TPS 上万，确定性极高；
   - 杜绝传统 CEX 在大行情剧烈波动时的“拔网线、接口 502、撮合队列雪崩”。
4. **标的完美对齐（XYZ- 系列原生股票永续合约）**：
   - Hyperliquid 原生支持大量美股与韩股高波成长股（如 `XYZ-AAPL`, `XYZ-AMD`, `XYZ-NVDA`, `XYZ-TSLA`, `XYZ-SOXL`, `XYZ-SMSN`, `XYZ-SKHX` 等）；
   - 与 XNLH 当前专注美股/韩股的核心量化体系 100% 同源匹配。

---

## 二、架构设计与目录布局

为了保障主生产环境（`xnlh-real`）零污染、零风险，Hyperliquid 子系统采用**模块化独立演进**架构，设立于 `quant/hyperliquid/`：

```text
quant/hyperliquid/
├── __init__.py           ← 包初始化与版本定义
├── README.md             ← 本手册: 架构哲学、安全规程与接口规范
├── api.py                ← Hyperliquid 官方 Info 与 Exchange API 统一封装 (支持公共行情与 Agent 签名)
├── symbols.py            ← 标的映射器: XYZ-* 与平台内部标准代码对齐 (AAPL, SMSN, SKHX 等)
├── data.py               ← 行情数据管道: hyperliquid_1h.db 增量刷新与保鲜机制
├── backtest.py           ← 策略验证跑道: 适配 Hyperliquid 费率体系的同源滚动回测
└── broker.py             ← 生产执行适配器: 实现标准 Broker 接口, 对接 trading/ 主引擎
```

---

## 三、三阶段长久化演进路线

### Phase 1: 离线回测与数据基建（当前阶段）
- **目标**: 在完全隔离的沙盒中，用真实历史数据评估 Hyperliquid 资产的表现。
- **任务**:
  1. 沉淀 `quant/data/hyperliquid_1h.db`（当前已收录 102 只标的，32 万行 1H K 线）；
  2. 实现 `symbols.py` 标的白名单与流动性清洗；
  3. 运行零前视同源滚动回测，形成反事实收益率与费率消耗报告。

### Phase 2: Agent 钱包授权与测试网联调
- **目标**: 走通非托管签名执行流程。
- **任务**:
  1. 规范 Master Wallet 与 Agent Wallet 的交互规范；
  2. 在 `api.py` 中实现 EIP-712 标准订单哈希计算与 ECDSA 签名；
  3. 在 Hyperliquid Testnet 完成限价单、止盈止损单全生命周期验证。

### Phase 3: 生产 Broker 拔插与全自动接管
- **目标**: 将 Hyperliquid 正式作为主交易执行场地。
- **任务**:
  1. 在 `quant/trading/` 接入 `HyperliquidBroker`；
  2. 保持上层选股管线（`AssetScore v2`）与信号生成器（`build_dual_mode_opening_signal`）绝对物理同源；
  3. 配置文件一键无缝切换 `EXCHANGE = "hyperliquid"`。

---

## 四、安全与开发铁律

1. **私钥绝对不入库**：Master Wallet 助记词与私钥严禁出现在任何代码、配置或日志中；Agent Wallet 私钥仅通过系统环境变量（`.env`）注入；
2. **生产环境隔离**：在 Phase 3 正式上线前，严禁任何直接发往生产实盘端口的未授权调用；
3. **严格物理同源**：回测与实盘计算信号逻辑必须共享相同的数学定义。
