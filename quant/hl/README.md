---
doc_id: MOD-008
title: Hyperliquid 去中心化 L1 子系统架构手册
type: module
status: active
owner: quant-team
created_utc: 2026-09-06T00:00:00Z
updated_utc: 2026-09-11T06:42:00Z
supersedes: null
related:
  - CLAUDE.md
  - quant-go/README.md
---

# Hyperliquid 去中心化 L1 量化交易子系统架构手册

> **最后核验**: 2026-09-11 (code_check 7/7 PASS, audit_hl_liquidity 5/5 PASS)  
> **割接状态**: 2026-09-12 已完成币安→HL 主网割接（SOP 底稿见 git 历史）；现行运维见 `quant-go/README.md` (`xnlh-ctl`) 与 `CLAUDE.md`。

---

## 一、立项背景与核心宗旨

针对中心化交易所（CEX，如币安）存在的费率磨损与资金托管痛点，XNLH 将 Hyperliquid L1 确立为核心去中心化执行场地：

1. **资产绝对自托管（Self-Custody）**：
   - 资金存放于用户完全控制的 Arbitrum / Hyperliquid L1 智能合约中，杜绝对手方挪用风险。
2. **Agent Wallet 代理钱包安全架构（最高级别风控）**：
   - 用户的冷钱包（Master Wallet）离线保管资金所有权；
   - 生产服务器仅持有经网页授权的 Agent Wallet（代理私钥）；
   - **核心安全红线**：Agent Wallet 仅拥有撮合下单与撤单权限，**在协议层绝对无法发起提现**。
3. **极速高频撮合（HyperBFT 0.2s 级出块）**：
   - 纯链上全内存订单簿，出块延迟约 0.2 秒，TPS 上万，确定性极高；
   - 杜绝传统 CEX 在极端行情下的接口雪崩。
4. **费率优势与流动性对齐**：
   - 适配 Tier 0 极低费率（万 0.9~4.5），相比 CEX 大幅降低高频开平仓磨损；
   - 现役 Top 5 标的经 `audit_hl_liquidity.py` L2 深度与价差审计全部达标通过。

---

## 二、架构设计与目录布局

为了保障主生产环境零污染，Hyperliquid 模块采用模块化独立适配架构，设立于 `quant/hl/`：

```text
quant/hl/
├── __init__.py           ← 包初始化与版本定义
├── README.md             ← 本手册: 架构哲学、安全规程与接口规范
├── client.py             ← Hyperliquid 官方 Info API 统一交互客户端 (元数据/深度/状态检查)
├── symbols.py            ← SymbolResolver: 动态解析 L1 szDecimals / step_size / $10 最小名义
├── broker.py             ← 标准 Broker 适配器: $10 USD 协议层拦截与下单量截断
├── signer.py             ← Agent Wallet 签名器: EIP-712 标准订单哈希与私钥签名
├── feed_watch.py         ← 实时行情监听与喂价断链兜底
├── rotation_driver.py    ← 资产池轮换驱动适配
└── signal_auditor.py     ← 信号链逐笔对账与可信度审计
```

---

## 三、三阶段演进状态 (全阶段落地)

### Phase 1: 离线回测与数据基建 `[DONE]`
- 收录全量 1H K 线库 `quant/data/hyperliquid_1h.db`；
- 实现 `symbols.py` 标的白名单与流动性清洗；
- 跑通适配 HL 费率口径的 14D 滚动回测（净值表现显著优于 CEX 高费率环境）。

### Phase 2: 协议适配与流动性体检 `[DONE]`
- 完成 T-02~T-07：部署纳管、精度四件套桥接、`BarWatch` 哨兵多态接入、`$10` 最小名义前置拦截；
- 交付 `audit_hl_liquidity.py`，09-10 实测候选标的流动性门禁 5/5 PASS；
- 交付 `testnet_rehearsal_hl.py` 端到端演练脚本。

### Phase 3: 生产割接上线 `[DONE - 2026-09-12 割接完毕]`
- **目标**: 将交易主引擎切换至 Hyperliquid。
- **割接记录**: 2026-09-12 美股休市期间完成 20 分钟关停、备份归档、初始化与主网启动（割接 SOP 底稿见 git 历史）。现行运维见 `quant-go/README.md` (`xnlh-ctl`) 与 `CLAUDE.md`。

---

## 四、安全与开发铁律

1. **私钥绝对不入库**：Master Wallet 助记词与私钥严禁出现在任何代码、配置或日志中；Agent Wallet 私钥仅通过系统环境变量（`.env`）注入；
2. **生产环境隔离**：在 Phase 3 正式上线前，严禁任何直接发往生产实盘端口的未授权调用；
3. **严格物理同源**：回测与实盘计算信号逻辑必须共享相同的数学定义。
