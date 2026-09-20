---
doc_id: DAT-001
title: HL WS trades 数据字典（采集合约）
type: standard
status: active
owner: quant-team
created_utc: 2026-09-16T00:00:00Z
updated_utc: 2026-09-20T15:10:00Z
supersedes: null
related:
  - quant/docs/SYSTEM_MANUAL.md
  - quant/docs/STATUS.md
---

# TRADES 数据字典 v1

> 状态：**仅采集落地，未部署常驻服务**（待割接窗口后另行验证安装）。
> 来源：HL 公开 WebSocket `trades` 频道。本页为参照 HL 官方 Subscriptions 文档（2026-09-16 核对）写死的字段语义，**采集只原样落盘原始 JSON，不做任何衍生计算**。

## 字段语义

| 字段 | 类型 | 语义（官方定义） |
|---|---|---|
| `coin` | string | 标的 |
| `side` | `"A"` / `"B"` | **主动方（taker）方向**，非 maker：`"B"` = 主动买，`"A"` = 主动卖 |
| `px` / `sz` | number | 成交价 / 成交量 |
| `time` | int64 | Unix **毫秒**时间戳（UTC） |
| `hash` | string | 该笔成交的 L1 交易哈希 |
| `tid` | int | 50-bit 哈希（buyer_oid, seller_oid）；全局唯一需 `(block_time, coin, tid)` 组合 |
| `users` | `[string, string]` | **`[buyer, seller]`，买方在前、卖方在后**（官方注释原文） |

## 主动方推导（写死规则）

- `side == "B"`（主动买）：taker = buyer = `users[0]`，maker = seller = `users[1]`
- `side == "A"`（主动卖）：taker = seller = `users[1]`，maker = buyer = `users[0]`

> 注意：`users` 顺序是"买/卖"，**不是** maker/taker 顺序；taker 归属必须结合 `side` 推导。禁止采集阶段做该推导，只留原始 `users`。

## 采集边界

- 粒度：秒级成交聚合（非 μs HFT）；与现役 L2 快照 `--interval 5` 对齐
- 范围：20 个现役标的
- 磁盘：约 155 MB/天，压缩分片 + TTL（约 2 GB 上限）
- 权限：仅公开 WS，**不注入任何私钥 / 无交易权限**；独立进程、独立日志、独立 TTL，不触碰现役 `market_collector` 与引擎

## 不做清单（数据攒够前的红线）

- [ ] 不基于 30 秒 ~ 少量天数据做"毒性地址评分 / taker 失衡"结论
- [ ] 不做"高毒性就撤、低毒性就报价"实盘行为
- [ ] 不修改 `dual_mode` / 选股逻辑 / SOP / 现役回测基线
- [ ] 不用本数据产出任何交易信号，仅做只读归档与未来研究

## 后续待办（割裂窗口后）

- [ ] 前台三件套验证：进程稳定、20 标的持续写入、停服务不影响实盘
- [ ] 部署为 systemd 独立常驻（Restart 仅限自身）
- [ ] 攒够天数后（建议 ≥14 天）再评估：主动成交后 mid 漂移、宽价差挂单可行性

## 变更记录

- 2026-09-16：v1 建立，说明语义对照官方 Subscriptions（`WsTrade`）；`users` 顺序、`side` 方向、`time` 毫秒、`hash` L1 哈希均已核对