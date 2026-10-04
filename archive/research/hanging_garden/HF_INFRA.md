# 空中花园 · L2 采集基础设施 v1 运行手册

> **⚠ 拓扑修订 (09-13 晚)**: 生产现役采集器 = **`xnlh-market-collector.service`**（面板数据源，写 `data/market_data`，默认 20 标的，预算 480/1200 权重/分）。
> 本目录的 `xnlh-hf-collector.service`（hf_l2 研究线, 9 标的 216/分）**已安装但停用**——单 IP 预算有限，两条采集线不可同时运行（09-13 事故：失控旧采集器 + 我的双开 = 429 风暴，engine 324 条 spot 429 警告；杀失控进程后归零）。
> **铁律：`market_collector` 全 IP 只允许一个实例 = systemd 单元，严禁 nohup 手拉**（进程锁按数据目录隔离，防不了跨目录双开）。
>
> **2026-09-21 档位升级**：面板线 `--levels 5 → 20`（补 5 档盲区；**WS 默认即推 20 档，旧值系采集器自截断**，详见
> `FINDINGS.md` 09-18 节更正）。存储账：20 标的 × 20 档 ≈ 2.7 GB / 14 天 TTL（切换前 5 档 ≈ 0.7 GB），磁盘充裕。

## 两条采集线

| 线 | 单元 | 数据目录 | 标的 | 预算 | 状态 |
|---|---|---|---|---|---|
| 面板线（现役） | `xnlh-market-collector` | `/opt/xnlh/data/market_data` | 默认 20 | ≤480/分 | **运行中** |
| 研究线（空中花园 L2 微观结构） | `xnlh-hf-collector` | `/opt/xnlh/data/hf_l2` | 9（hf_infra.py:SYMBOLS） | ~216/分 | **停用，需要时与面板线错峰启用** |

切换方法：`sudo systemctl stop xnlh-market-collector && sudo systemctl start xnlh-hf-collector`（反向同理），切完必须 `hf_infra.py status` + 引擎日志复检 429。

> **上线**: 2026-09-13 | **采集器**: `quant/scripts/market_collector.py` (R01/R09 加固版)
> **运维工具**: `hf_infra.py` (本目录) | **数据**: HL l2Book 5 档快照流

## 1. 预算数学 (为什么这个配置安全)

```
9 标的 × 权重 2 = 18 权重/轮 × (60s / 5s) = 216 权重/分
交易所单 IP 上限 1200 → 占 18%, 交易引擎+回填+重试分享剩余 984
采集器内置 RequestBudget(480) 硬顶: 含重试计费, 超限自动排队 (阻塞自身, 不挤占交易)
```

## 2. 标的集 (v1, 单一事实源在 hf_infra.py:SYMBOLS)

- 美股流动性头部 5 只 (us_stocks_hft_scan.json: spread_bps 升序, cov≥0.95, vol>5M):
  `SNDK(0.62bp) ORCL(0.66) MRVL(0.86) GOOGL(0.88) INTC(0.99)`
- 韩股会话覆盖 4 只: `SMSN SKHX DRAM SKHY`
- 扩编规则: 用 `us_stocks_hft_scan.json` 重排序后改 `SYMBOLS` 常量, 同步改 systemd unit 的 `--symbols`

## 3. 云端操作 (8.219.7.110:2222)

```bash
# 启动 (systemd 常驻, 崩溃自动重启)
sudo systemctl enable --now xnlh-hf-collector
# 状态 / 停止 / 重启
systemctl status xnlh-hf-collector
sudo systemctl stop xnlh-hf-collector      # 紧急停采 (例如磁盘水位告警)
# 观测
ls -la /opt/xnlh/data/hf_l2/*/ | tail
ssh -p 2222 -i ~/.ssh/xnlh-new admin@8.219.7.110 \
  'journalctl -u xnlh-hf-collector -n 20 --no-pager'
```

## 4. 数据契约

- 路径: `/opt/xnlh/data/hf_l2/{SYMBOL}/{YYYYMMDD_HH}.jsonl.gz` (小时 gzip 分片, RFC1952 追加)
- 内容: 每快照 = 本机请求前时间戳 + l2Book 前 5 档 (bids/asks px+sz) + 交易所时间
- 保留: TTL 14 天滚动 (采集器自动清理) | 稳态 ~0.5 GB
- 聚合: `quant/scripts/sync_market_data.py` 分钟摘要 (跨分片幂等, 坏分片回滚)

## 5. 守卫

| 守卫 | 机制 |
|---|---|
| API 预算 | RequestBudget(480) 滚动分钟窗口, 含重试计费, 超限阻塞自身 |
| 磁盘 | TTL 14 天 + `hf_infra.py guard` (水位 75%, cron-able) |
| 会话 | market_calendar.is_regular_session 单源 (R10 收敛) |
| 监控 | `hf_infra.py status` (分片/体量/新鲜度/水位) — 建议每日一眼 |

## 6. 已知边界 (诚实清单)

- **只采 L2 快照, 无逐笔成交** — HL 无公开逐笔 REST; 事件级回放需 WS 订阅, 属 v2 (R09 已登记)
- 时间戳为本机请求前时间 (单钟), 跨机对齐需 NTP 纪律 (云服务器已 NTP)
- 周末 HL 照常交易, 采集器 24/7 无休 — 会话标签仅用于研究分组, 不停采

## 7. 与生产的关系

- 采集器**只读** l2Book (公开信息端点), 无签名字段, 不触账户
- 预算占 18%, 交易引擎优先; 若引擎出现 429/延迟, **先停本采集器** (`sudo systemctl stop xnlh-hf-collector`), 再排查
