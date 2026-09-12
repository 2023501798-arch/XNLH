---
doc_id: REG-001
title: XNLH 生产合约—底层证券—交易日历映射注册表
type: standard
status: active
owner: quant-team
created_utc: 2026-09-10T00:00:00Z
updated_utc: 2026-09-10T00:00:00Z
supersedes: null
related:
  - quant/docs/STATUS.md
---

# XNLH 生产合约—底层证券—交易日历映射表 (Contract Mapping Registry)

> **版本**: 1.0 (2026-09-10 割接前核定)  
> **核心规范**:
> 1. 严格区分「底层正股市场」与「合约衍生品市场」，杜绝以代码字面量臆断时钟。
> 2. 韩国经济敞口产品（如 KORU 是在 NYSE 上市的 3x 牛证 ETF），其交易时钟为美股时钟（NYSE），非韩国交易所（KRX）时钟。
> 3. HIP-2 创新区标的结算资产均为 USDC，杠杆与清算以 HL L1 链上标记价格（Oracle Mark Price）为准。

---

## 一、核心候选池全景映射表

| 内部统一代码 | Hyperliquid 合约标识 | 底层证券标识 | 上市市场与交易所 | 交易日历 | 报价币种 / 乘数 | 预言机机制 | 最小下单量 (min_sz) | 价格精度 (decimals) | 最小名义价值 (min_cost) |
|---|---|---|---|---|---|---|---|---|---|
| **ARM** | `XYZ-ARM` | ARM | NASDAQ (美股正股) | NYSE/NASDAQ | USD / 1.0 | Pyth / HL HIP-2 预言机 | 0.01 | 2 位 | 10.0 USD |
| **MRVL** | `XYZ-MRVL` | MRVL | NASDAQ (美股正股) | NYSE/NASDAQ | USD / 1.0 | Pyth / HL HIP-2 预言机 | 0.01 | 2 位 | 10.0 USD |
| **NBIS** | `XYZ-NBIS` | NBIS | NASDAQ (美股正股) | NYSE/NASDAQ | USD / 1.0 | Pyth / HL HIP-2 预言机 | 0.01 | 2 位 | 10.0 USD |
| **SNDK** | `XYZ-SNDK` | WDC / SNDK 概念 | NASDAQ (美股关联) | NYSE/NASDAQ | USD / 1.0 | Pyth / HL HIP-2 预言机 | 0.01 | 2 位 | 10.0 USD |
| **ORCL** | `XYZ-ORCL` | ORCL | NYSE (美股正股) | NYSE/NASDAQ | USD / 1.0 | Pyth / HL HIP-2 预言机 | 0.01 | 2 位 | 10.0 USD |
| **LITE** | `XYZ-LITE` | LITE | NASDAQ (美股正股) | NYSE/NASDAQ | USD / 1.0 | Pyth / HL HIP-2 预言机 | 0.01 | 2 位 | 10.0 USD |
| **AAOI** | `XYZ-AAOI` | AAOI | NASDAQ (美股正股) | NYSE/NASDAQ | USD / 1.0 | Pyth / HL HIP-2 预言机 | 0.01 | 2 位 | 10.0 USD |
| **SAMSUNG** | `XYZ-SMSN` | SMSN (GDR) / 005930 | LSE (伦敦 GDR) / KRX | 跨市场 (主参考 LSE/KRX) | USD / 1.0 (等价 0.5 股) | HIP-2 DEX 指数源 | 0.01 | 2 位 | 10.0 USD |
| **SKHYNIX** | `XYZ-SKHX` | 000660 / SKHX | KRX (韩股原股) | KRX (韩国交易所) | USD / 换算率 | HIP-2 DEX 指数源 | 0.01 | 2 位 | 10.0 USD |
| **KORU** | `XYZ-KORU` | KORU | NYSE Arca (韩国 3x 多头 ETF) | **NYSE (美股时钟)** | USD / 1.0 | Pyth / HL HIP-2 预言机 | 0.1 | 2 位 | 10.0 USD |
| **DRAM** | `XYZ-DRAM` | DRAM | 行业概念衍生合约 | 综合时钟 | USD / 1.0 | HIP-2 DEX 指数源 | 0.1 | 2 位 | 10.0 USD |

---

## 二、关键映射防雷说明

1. **KORU 的时钟归属**:
   - KORU 虽然追踪韩国 MSCI 指数，但它是在 **美国 NYSE Arca 挂牌交易的 ETF**。
   - 其正股价格发现与巨量成交发生在 **美东时间 09:30 - 16:00（美股时段）**，而非韩国盘中。历史代码若在 UTC 01:00（韩股开盘）去撮合 KORU，面对的是美股盘后的薄盘口，极其容易产生噪声假突破。
   
2. **SAMSUNG (三星电子) 的定价标尺**:
   - Hyperliquid 上的 `XYZ-SMSN` 挂钩的是 **伦敦证券交易所（LSE）上市的三星电子全球存托凭证（GDR）**，其美元标价约为 ~\$198（一手 GDR = 0.5 股韩股普通股）。
   - 严禁用首尔交易所的韩元正股价格（约 75,000 KRW）直接与 HL 盘口做算术差，必须按汇率与存托倍率折算。
