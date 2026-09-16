# 空中花园 · L2 盘口数据集 数据字典

> 本文件承载 **L2 数据集的口径、字段与已知陷阱**。章程在 `README.md`，研究结果在 `FINDINGS.md`。
> 建立：2026-09-16 | 数据源：HL l2Book 快照（采集器 `market_collector`，云端 `market_data`）

---

## 一、采集口径

| 项 | 值 |
|---|---|
| 交易所 | Hyperliquid（`feed: "ws"`） |
| 采集器 | `quant/scripts/market_collector.py`（systemd: `xnlh-market-collector`） |
| 传输 | WS `l2Book` 订阅 —— **0 REST 权重**，不挤占实盘 |
| 落盘 | 10 s 缓冲区批量 gzip **追加** → `{SYMBOL}/{YYYYMMDD_HH}.jsonl.gz` |
| 降采样 | 1 s + **顶档 5 档未变化去重** |
| TTL | 14 天滚动（云端自动清理） |
| 覆盖（导入时） | 20 标的 × 81 小时 = 1,620 分片，`2026-09-13 04:34:03` → `2026-09-16 12:22:09` UTC |
| 总量 | 1,635,896 条快照 |

### ★ 实际快照间隔 **不是 1 秒**

```
间隔(s):  P10=1.00   P50=5.05   P90=5.46   P99=10.83   max=295.8
单标的每小时条数:  P10=543   P50=668   P90=3,321   min=173
```

存在一个 **5 秒节拍**（去重后）。活跃时段接近 1 秒/条，静默时段可到 20 秒以上。

**影响**：
- 「1H 收盘后 +7s 对齐一帧」**做不到** —— 最近一帧可能在 ±5 s
- 特征必须带 `available_at` / `stale_ms`，**不要假装秒级精度**
- 任何时序对齐请用 **最近邻 + 记录实际 gap**，不要插值成等间隔

### 原始字段（JSON 逐行）

```
ts (毫秒 epoch) | request_time_ms | recv_time_ms | event_time | venue
data_kind ("l2_snapshot") | sym | mkt (US/KR) | in_sess (bool)
mid | sp_bps | bids [[px,sz]×5] | asks [[px,sz]×5] | feed ("ws")
```

**档位方向已核实（全量 1,635,896 条一致）**：`bids` **价格降序**、`asks` **价格升序**。
**盘口交叉（best_bid ≥ best_ask）：全量 0 条。**

---

## 二、★ 口径异常：2026-09-13 那一天

```
日期     UTC 14 时快照数    UTC 15 时
09-13        66,512            66,744     ← 异常
09-14        13,360            13,368
09-15        13,360            13,327
```

**同日同窗口相差 5 倍**，非波动可解释 —— 疑似采集器上线初期去重/降采样尚未生效。

**纪律**：**09-13 不与后续日期混合做时序统计**；算中位数时先排除（或单独标列）。

---

## 三、★ 已知陷阱：DuckDB 在多成员 gzip 上漏读尾部

gzip 是**追加**写入的，故每个分片含 **55~360 个 gzip 成员**。

**DuckDB `read_json_auto` 会漏读尾部：**

```
同一文件 (MRVL/20260915_04.jsonl.gz):
    zcat | wc -l      →  647   ✅
    python gzip       →  647   ✅
    gzip -t           →  OK    ✅
    duckdb            →  461   ❌

影响面:  5 / 1,620 分片, 漏 1,551 条 (0.095%)
缺失特征: 恒在「每小时 43~59 分」, 且位于文件末尾
修复:    先重写为单成员 gzip → duckdb 读到 647 ✅ (已验证)
```

**文件本身完全完整**（成员结构正常、尾部 0 未消费字节、校验通过）—— 是**读取端**的问题。

**教训**：`不报错 ≠ 读全`。任何"工具 A 与工具 B 行数不一致"都必须查到底，不能取信单一工具。
`l2_etl.py` 已内置归一化阶段，**任何后续 ETL 必须复用它**。

---

## 四、清洗与产物

### 诊断（`clean_l2.py`，只读）

**13 项检查中 11 项全零**：JSON 解析 / 字段缺失 / 盘口结构 / 盘口交叉 / 价格 / mid 一致性 /
sp_bps 一致性 / ts 单调 / ts 重复 / 标的不符 / 档位数。

| 问题项 | 计数 | 占比 | 性质 |
|---|---:|---:|---|
| `best 档挂单量为 0` | 994 | 0.0608% | 瞬时态（撤单瞬间），**已在 Parquet 中标记** |
| `ts 落在分片小时窗外` | 876 | 0.0535% | 整点边界跨界，按 `ts` 重新分桶即可 |

**清洗纪律**：**不删行** —— 只加 `flag_zero_size` 标记列，由下游自行决定是否过滤
（零量档位本身在深度分布分析中是有效信息；删行会破坏时间连续性）。

### 产物（`l2_etl.py`）

```
data/l2_market/     原始 .jsonl.gz  (1,620 分片 / 170.9 MB)  ★ 只读, 勿改
data/.l2_norm/      归一化单成员 gzip (中间产物, 可删)
data/l2_clean/      ★ 主产物 Parquet · 20 分区(按 sym) · 73.2 MB · 1,635,896 行
```

**行数已与 Python 逐行真值对齐**（`1,635,896`），这是本数据集的验收基线。

### Parquet 字段（32 列）

| 列 | 类型 | 说明 |
|---|---|---|
| `ts` | BIGINT | 毫秒 epoch（请求前本机时间） |
| `dt` | TIMESTAMPTZ | 由 ts 转换，**UTC** |
| `sym` / `mkt` / `in_sess` | VARCHAR/VARCHAR/BOOL | 标的 / 市场 / 是否在会话内 |
| `mid` / `sp_bps` | DOUBLE | 中价 / 价差（bp，采集端已算） |
| `bid1_px`…`bid5_px` / `bid1_sz`…`bid5_sz` | DOUBLE | 买侧 5 档（价降序） |
| `ask1_px`…`ask5_px` / `ask1_sz`…`ask5_sz` | DOUBLE | 卖侧 5 档（价升序） |
| `bid_depth` / `ask_depth` | DOUBLE | 5 档名义量合计（**币数，非美元**） |
| `obi` | DOUBLE | `(bid_depth − ask_depth) / (bid_depth + ask_depth)` |
| `flag_zero_size` | BOOL | best bid 或 best ask 量为 0 |
| `source_shard` | VARCHAR | 溯源分片名 |

---

## 五、★ 成本参考表（入场小时口径）

口径：`in_sess = true` 且「US 14/15/16 UTC / KR 01/02/03 UTC」，**已排除 09-13**。

| 标的 | 市场 | 价差中位(bp) | 价差 P90(bp) | 320U 落在 best 一档内（买/卖） |
|---|---|---:|---:|---|
| MU | US | 0.330 | 0.960 | 95.2% / 93.8% |
| NVDA | US | 0.470 | 0.950 | 92.9% / 89.9% |
| DRAM | KR | 0.530 | 1.080 | **59.8% / 59.9%** |
| SKHY | KR | 0.570 | 1.650 | 86.5% / 90.1% |
| GOOGL | US | 0.580 | 1.160 | 92.4% / 91.5% |
| AAPL | US | 0.610 | 1.200 | 92.0% / 90.6% |
| SNDK | US | 0.650 | 1.300 | 96.2% / 92.5% |
| SPCX | US | 0.690 | 1.330 | 93.8% / 95.2% |
| MSTR | US | 0.770 | 2.290 | 88.2% / 91.2% |
| SKHX | KR | 0.790 | 1.580 | 93.3% / 95.3% |
| TSLA | US | 0.830 | 1.390 | 81.6% / 86.2% |
| INTC | US | 0.920 | 1.660 | 74.4% / 85.1% |
| SOXL | US | 0.990 | 2.980 | 87.5% / 95.2% |
| AMD | US | 1.000 | 1.850 | 77.4% / 79.0% |
| META | US | 1.040 | 1.650 | 89.3% / 90.6% |
| SMSN | KR | 1.060 | 1.630 | 80.5% / 80.1% |
| EWY | US | 1.130 | 1.690 | 94.8% / 95.4% |
| MRVL | US | 1.370 | 2.670 | 75.7% / 77.8% |
| HOOD | US | 1.810 | 3.510 | 88.7% / 87.3% |
| NBIS | US | 2.850 | 4.240 | 82.3% / 80.8% |

### 读表须知（三条，防止过度解读）

1. **两个维度独立** —— `价差` 与 `一档覆盖` 不是同一件事。
   - **NBIS**：价差最贵（2.85 bp），一档覆盖 82% —— **更贵**。
   - **DRAM**：价差窄（0.53 bp），但 **best 档经常盖不住 320U，需要看第二档**（其 5 档名义中位约 8,000U+，320U 仅占一小截）。**未证明冲击大到该踢出池子。**
2. **「一档覆盖低」≠「成交不了 / 冲击大」** —— 首选后果是**溢到第二档**，多付一点价差。
   且此处说的是**最优档厚度**，不等于整本订单簿薄（SPCX 五档极深与 DRAM 一档偏薄不可混谈）。
3. **本表只说明「贵贱有差别」，不决定谁该进池子**，也不构成任何过滤规则。

---

## 六、记账口径修正

| 项 | 旧口径 | 实测 |
|---|---|---|
| 费率 | `friction_eval` S1 = taker 进 + **maker 出** = **1.15 bp** | 实盘**进出都是吃单** → 应为 **1.72 bp** |

依据：

```python
# quant/trading/exchange.py:155   （现役 Python）
self.exchange.create_market_order(...)        # 市价单 = taker
# quant-rs/.../engine.rs:272      （Rust 实盘）
OrderKind::Limit { tif: OrderTif::Ioc }       # IOC = taker
```

**纪律**：费率**以成交回报为准**校准（核对 0.86 bp 是否仍为 Growth Mode），不要用估计值长期挂在账上。

---

## 七、不做清单（当前阶段）

| 不做 | 原因 |
|---|---|
| 用 3 天窗口做「过滤前后净值」对比 | 入场窗口仅 9 个，`dual_mode` 信号筛后样本过少 |
| 用 `imbalance` 预测 3h 收益 | 未到预测阶段；且需先排除"价格动量换皮" |
| 用 5 笔实盘结论对因果 | 只有 5 笔，且出场路径已分叉（trailing/breakeven/signal/eod） |
| 拿 L2 改 `engine.py` / 选股 / 阈值 | 沙盒边界 |
| 用「净收益占比」表达摩擦 | 分母口径跨系统，无意义 |

**当前净产出**：管道（含 gzip 漏读的坑）+ 上面这张「贵贱 / 一档」表 + 一条执行常识
（**NBIS 更贵，DRAM 一档更薄**）。其余等样本。

---

## 八、复现命令

```bash
# 1. 从云端拉取 (需代理; 见 CLAUDE.md 上下文地图的 SSH 配方)
rsync -az --partial -e "ssh -i ~/.ssh/xnlh-new -p 2222 -o 'ProxyCommand=nc -X connect -x 127.0.0.1:10808 %h %p'" \
  admin@8.219.7.110:/opt/xnlh/data/market_data/ \
  quant/research/hanging_garden/data/l2_market/

# 2. 质量诊断 (只读)
python3 quant/research/hanging_garden/clean_l2.py

# 3. 归一化 + 转 Parquet + 校验
python3 quant/research/hanging_garden/l2_etl.py
python3 quant/research/hanging_garden/l2_etl.py --verify-only
```
