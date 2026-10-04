# 空中花园 (hanging_garden) — 专项研究

> 代号「空中花园」。独立子沙盒。
>
> 父目录 `quant/research/README.md` 是沙盒总纲（四道门禁、单向依赖），
> 本目录只服务**一个课题**，其余不碰。
> 兄弟沙盒 `lindongbao/`（凛冬堡）有**独立负责人**，本沙盒严禁触碰。
>
> **结果在 [`FINDINGS.md`](FINDINGS.md)**（本轮：SNDK 深挖 + 28 只候选池筛查）。
> 本文件是章程与口径规范。

---

## 一、课题定义

> 方向由用户 2026-09-13 指定：**做高频交易**。
> 本节为据此起草的课题书，**待用户确认/修正**。

**问题**：在 Hyperliquid 上，以 **≤ $500 本金 / ≤ 5 并发** 为约束，是否存在**扣除真实费率后仍为正**的高频（秒级~分钟级）策略？

**不是**在问：

- 不是改现役 `dual_mode_1h`（1H 开盘双模态动量，另一条赛道）
- 不是找中低频因子（`quant/research/` 总纲与凛冬堡已覆盖）
- 不是门禁填空 / 状态切换（凛冬堡已证伪：真信号无法前视识别）

**判据（扣费后，硬阈值）**：

1. **净收益为正** —— 必须扣真实双边费率与盘口价差，禁止用毛收益或"中价成交"假设
2. **容量自洽** —— 能在 ≤5 并发 / ≤$500 本金内执行；"需要并发 42"不算通过
3. **请求预算自洽** —— 稳态成交额 ≥ 请求数 × 1 USDC（见 §六 D 地址级限频）
4. **跨期跨域不漂移** —— 沿用凛冬堡五关框架（参数矩阵 / 随机对照 / OOS 分段 / 标的分半 / 复现域检验）
   *(2026-09-21：第 5 项因双库合并为同一文件而一度失效，现已改为 samefile 判定 +
   **自动降级为库内流动性域复现**，见 `../README.md` §3.2)*

**可交易性（前视）**：信号必须在**下单时点**可得，只用 tick / 盘口数据，禁止引用未来 bar 或收盘后才知道的量。

**首要前置：数据**。本地**零高频数据**（`alpha_os` / `hyperliquid_1h` 全是 1H K 线），必须先解决 §五 取数，或改用 HL 实时 WS 自采。

---

## 二、隔离边界（硬约束）

1. **只读消费生产数据** —— SQLite 一律 `mode=ro`，不写任何生产文件（`trading_log.db` / `universe.db` / `alpha_os.db` 全部禁写）。
2. **禁止反向引用** —— 生产侧 `quant/trading/` 不得 `import quant.research.hanging_garden` 的任何模块。
3. **凛冬堡归别人** —— `lindongbao/` 有独立负责人（用户 2026-09-13 指定）。不读其结论、不 import 其模块、不改其文件。
4. **不碰目录外的东西** —— 不修改父目录 `quant/research/README.md`、不改其他子目录、不动 `quant/docs/`（多 agent 并行，避免冲突）。
5. **不占 doc_id** —— 子沙盒 README 不写 YAML 页眉、不注册 `quant/docs/INDEX.md`。
6. **计算过程零网络 I/O** —— 需要行情先落本地离线库，再回测。禁止在计算中途拉网（未来函数穿越）。
   *例外：一次性可行性探测（如 §六 B 的盘口实测）不算回测，允许直连只读公共 API。*
7. **不碰生产参数** —— 铁律：严禁擅自删市场 / 删模式 / 改持有期。

---

## 三、数据源与口径（继承的踩坑记录）

> 坑 1~4 是 `lindongbao/` 实打实踩出来的，本沙盒直接继承，不重复踩；坑 5~6 是本沙盒建立时实测发现的。

### 坑 1：面包度必须用 `alpha_os.db` 算 🔴

`load_breadth_state(db_path)` 的 `db_path` 决定 B 序列。

- **生产口径** = `alpha_os.db`（206 全宇宙）→ 正确
- 误用 `hyperliquid_1h.db` → 算出**完全错误的停手日期**
  （HL 库给 04-29~05-18 / 07-13~07-20，生产实际是 **05-15~05-21 / 08-18~08-31**）

`_env.py` 已把 `BREADTH_DB` 常量钉死为 `alpha_os.db`。

### 坑 2：数据源不是同一个库 🔴

| 库 | 定位 |
|:---|:---|
| `alpha_os.db` | 227 标的，**生产只读** ← 现役跑在这 |
| `hyperliquid_1h.db` | HL 原生永续 265 标的，**离线投研专用** |

两者标的池**不是同一批**。用哪个库决定了结论面向哪个市场，开题前先明确。

### 坑 3：现役回测必须带"选股模块"

裸跑 `build_breakout_opening_signal`（固定池、无选股）会**严重低估**现役收益。
生产链是：`universe.db asset_scores`（选股）→ `alpha_os.db` → `SLTPEngine v2.0` + 2x 杠杆。

正确入口：`python -m quant.universe.rolling_backtest --pool 5 --days 14 --mode v2`

### 坑 4：HL 费率现行值，以及它其实是 HIP-3 专属

| 出处 | taker | maker |
|:---|:---:|:---:|
| `quant/hl/broker.py:95-96`（**现行**） | 0.000086 (0.0086%) | 0.000029 (0.0029%) |
| 回测基线 `backtest_hl_baseline.py` | 0.00009 (0.009%) | — |

`lindongbao/README.md` 坑 3 记的 `0.00045 / 0.00015` 是 T-26 之前的旧值，已失效。

⚠️ **但这两个数只适用于 xyz HIP-3 growth mode，不能套到 BTC/ETH** —— 推导见 §六 A。

### 坑 5：本地选股打分的读法（2026-09-21 实测更正 —— 本条旧文已双向失真）

旧文写的是「`quant/data/universe.db` 本地为 0 字节，要读选股打分请读 `universe_hl.db`」。**两句今日都不成立**：

| 路径 | 2026-09-21 实测 |
|:---|:---|
| `quant/data/universe.db` | **文件不存在**（0 字节桩库已随数据收口清理，不是"空文件"） |
| `universe_hl.db` | **全仓不存在**（`quant/data/README.md:74` 登记为"历史退役·勿复活"）→ 按旧文去读必然失败 |
| `quant/universe/universe.db` | ✅ **这才是本地选股打分的现役来源**，3.2 MB 且四表齐备有数据：`symbols` 119 行 / `asset_scores` 1,995 行 / `rolling_eval` 7,209 行 / `context_features` 1,954 行 |

（`deploy.py` 增量清单刻意排除 `universe.db`、防覆盖服务器盖章 —— 这条约束仍然成立。）

### 坑 6：ts 列格式各库不统一

| 库 | ts 格式 |
|:---|:---|
| `alpha_os.db` / `hyperliquid_1h.db` | UTC 字符串 `2026-09-12 15:00:00` |
| `stock_perp.db` | epoch **毫秒** |

跨库对齐前必须过 `_env.ts_to_epoch()`，否则时间轴错位。

---

## 四、样本量（2026-09-13 实测）

样本天数决定结论能有多强。开题前先看这张表，别在 200 天上过拟合。

| 库 | K 线表 | 行数 | 标的 | 跨度 (UTC) | 天数 |
|:---|:---|---:|---:|:---|---:|
| `alpha_os.db` | `ohlcv_1h` | 501,795 | 227 | 2025-12-11 → 2026-09-12 | 275 |
| `hyperliquid_1h.db` | `ohlcv_1h` | 1,091,732 | 265 | 2026-02-09 → 2026-09-12 | 215 |
| `stock_perp.db` | `ohlcv` | 1,326,287 | 144 | 2026-01-28 → 2026-09-08 | 223 |
| `crypto_perp.db` | `ohlcv_1h` | 0 | 0 | 空占位，用前先探 | — |

**亚小时级数据：本地为零。** 高频课题必须外部取数或自采。

---

## 五、外部数据源（2026-09-13 核实）

> 用户提出的四个站点已逐个核实。**结论：只有 Reservoir 可用且免费（流量自付）；Dune 要企业账号；另两个与描述不符。**

### 1. Hydromancer Reservoir ✅ 可用

文档站 `https://docs.hydromancer.xyz/reservoir`。数据免费，**交付走 AWS S3 requester pays**（流量费自付）。

| 数据集 | 内容 | 更新频率 |
|:---|:---|:---|
| Fills | 逐笔成交（含清算 / ADL / builder / TWAP 分类） | 每日 |
| Candles | **1 秒** OHLCV | 每日 |
| Snapshots | 每日持仓 / 现货余额 / 账户净值 | 每日 |
| Orderbook | **20 档** L2 快照，1 分钟一快照 | 每周 |

**Trade[XYZ]（= 本平台在交易的 `xyz:` 族）**：数据自 **2025-10-13**，完整覆盖上线至今。

- 桶 `s3://hydromancer-reservoir`，region `ap-northeast-1`
- 路径：
  - Fills `by_dex/xyz/fills/perp/all/date=YYYY-MM-DD/fills.parquet`
  - Candles `by_dex/xyz/candles/1s/date=YYYY-MM-DD/candles.parquet`
  - Orderbook `by_dex/xyz/orderbook/1m/perps/date=YYYY-MM-DD/{COIN}.parquet`
  - Snapshots `by_dex/xyz/snapshots/perp/date=YYYY-MM-DD/*.parquet`
- 查询：DuckDB `httpfs` + `SET s3_region = 'ap-northeast-1'`

⚠️ **命名不一致（易踩）**：fills 里 coin 是 `xyz:MSFT`；**orderbook 里是裸名 `NVDA`**（dex 在路径段）。
⚠️ 官方规模参考：602 市场在 1 分钟档下一天约 86.6 万行 / ~90MB 压缩。1s K 线体量官方未给，需实测。

### 2. Dune Analytics ❌ 需企业账号

Hyperliquid 的 raw / decoded / curated **三层全部 gated**（企业客户 + 试用账号），不是免费网页 SQL。

表名与常见说法不同：`hyperliquid.perp_trades` / `perp_orderbook_1m` / `perp_market_metrics_hourly` / `_daily` / `perp_positions_hourly` / `perp_accounts_daily` / `perp_oracle_prices` / `perp_market_details`；HIP-3 专属在 `rwa_hyperliquid.*`。

覆盖：成交自 2025-07-27，OI 与资金费自 2025-09-27，**订单簿深度仅自 2026-04 起**（更早的盘口没有）。HyperEVM 侧不 gated —— 但那是链上合约，不是交易引擎。

### 3. hyperdash ⚠️ 域名更正

正确域名是 **`hyperdash.com`**（`.info` 那个被 Cloudflare 拦截）。

提供 OI / 资金费率 / 多空 / 爆仓热力图 / 大户跟踪 / 跟单。**是交易与跟单前端，无数据导出、无 API** —— 只能人工看，进不了回测。

### 4. purr.market ❌ 与描述不符

实际是 swap 前端（"PRIVATE OMNI-SWAP"，Robinhood Chain 兑换界面），不是 HL 现货/美股流动性分布看板。

### 取数前置条件（本地实测）

| 项 | 状态 |
|:---|:---|
| DuckDB | ✅ 1.5.2 已装（项目 `.venv`，requirements 标注 research-only） |
| AWS 凭据 | ❌ `~/.aws` 空目录，无 `AWS_*` 环境变量，aws cli 未装 |
| S3 流量费 | ⚠️ requester pays 按 GB 计费（费率需查 AWS 官方定价，未核实不写死） |

**打通条件**：AWS 账号 + 凭据 + 接受 requester-pays 计费。

### 落库体量推算（⚠️ 非实测，按行数外推，待样本校准）

标的基数：本平台 `xyz:` 族 **103 只**（本地 `hyperliquid_1h.db` 实测）。

**⚠️ 三方命名不一致**，写代码必须做映射：

| 出处 | 命名样例 |
|:---|:---|
| 本平台本地库 | `XYZ-AAPL` |
| Reservoir fills | `xyz:AAPL` |
| Reservoir orderbook | `AAPL`（dex 在路径段） |

| 数据集 | 推算依据 | 体量量级 |
|:---|:---|:---|
| Orderbook 1m | 官方 602 市场 ≈ 866K 行 / 90MB 一天 → 每市场 1440 行/天；103 只 ≈ 14.8 万行/天 ≈ **15 MB/天** | ~5 GB / 335 天 |
| Candles 1s | 上限 86,400 行/天/标的；按美股时段 6.5h 折算约 23,400 行/天/标的；103 只 ≈ 240 万行/天 | **8 ~ 30 GB** / 335 天 |
| Fills | 官方未给参考值 | 待实测 |
| Snapshots | 官方未给参考值（含全账户持仓，可能不小） | 待实测 |

**总量级十几到几十 GB。必须先取 1 天样本量测实际 parquet 大小校准压缩率，再定下载范围。**

### 与本沙盒规矩的冲突

§二 第 6 条要求"计算过程零网络 I/O"。用 Reservoir 必须先全量落本地离线库再回测 —— 落库体积需先实测再定下载范围。

---

## 六、高频硬约束（2026-09-13 实测 + 官方核实）

> 开题前的地基。三条约束（费率 / 盘口 / 限频）任意一条不满足，策略就不成立。

### A. 费率 —— 现行 0.0086% 是 HIP-3 growth mode 专属

官方 perps 费率表 **Tier 0**（14d 加权量 = 0）Base rate：**taker 0.045% / maker 0.015%**。
另有质押折扣（Wood >10 HYPE 起 5%，Diamond >500k 达 40%）与 maker 返佣（maker 量占比 >0.5% 起，最高 −0.003%）。

现行 `broker.py` 的 0.0086% / 0.0029% 与官方 Base rate 对不上，按官方费率公式反推：

```
taker 0.045% × scaleIfHip3(×2, deployerFeeScale=100%) × growthMode(×0.1) × 邀请码(×0.96)
      = 0.00864%  ≈ 0.0086%  ✓
maker 0.015% × 2 × 0.1 × 0.96 = 0.00288% ≈ 0.0029%  ✓
```

⚠️ **这是推导，非官方声明**（吻合到小数点后两位，但未经 HL 确认）。

**关键推论**：这套低费率是 **xyz HIP-3 growth mode 专属**。
主 DEX 加密永续（BTC/ETH）拿不到，那里是 `0.045% × 0.96 = **taker 0.0432% / maker 0.0144%**` —— **是 XNLH 假设值的 5 倍**。

→ 高频研究若打 BTC/ETH，费率必须按 0.0432% / 0.0144% 算，**不能沿用 0.0086%**。

### B. 实测盘口（2026-09-13 03:09 UTC，周日，美股休市）

工具：`quant/scripts/audit_hl_liquidity.py`（项目现成只读工具，直连 HL 公共 Info API，无私钥）

| 标的 | HL Coin | 现价 | 价差 (bps) | 买深 $ | 卖深 $ | $1000 滑点 |
|:---|:---|---:|---:|---:|---:|---:|
| BTC | `BTC` | 77,255.50 | **0.13** | 503,780 | 660,933 | 0.0000% |
| ETH | `ETH` | 2,519.65 | 0.40 | 617,012 | 1,462,592 | 0.0000% |
| SOL | `SOL` | 101.895 | 0.98 | 1,433,301 | 446,148 | 0.0000% |
| ARM | `xyz:ARM` | 266.215 | **1.88** | 300,331 | 4,029 | 0.0004% |
| SAMSUNG | `xyz:SMSN` | 192.345 | 1.56 | 15,921 | 19,677 | 0.0000% |
| NVDA | `xyz:NVDA` | 217.680 | 0.92 | 74,483 | 55,158 | 0.0000% |

⚠️ **周末休市时段测得**，权益类（xyz）价差大概率偏宽，**必须在美股时段（13:30–20:00 UTC）复测**才算数。BTC/ETH 24/7，数值可用。

### C. 做市盈亏平衡（净 = 价差 − 双边手续费）

| 标的 | 价差 | 适用 maker 费率 | 双边费 | **净 / 轮** | 判定 |
|:---|---:|:---|---:|---:|:---:|
| BTC（主 DEX 真实费率） | 0.13 bp | 1.44 bp/边 | 2.88 bp | **−2.75 bp** | ❌ |
| BTC（若按 xyz 费率） | 0.13 bp | 0.29 bp/边 | 0.58 bp | **−0.45 bp** | ❌ |
| ARM（xyz） | 1.88 bp | 0.29 bp/边 | 0.58 bp | **+1.30 bp** | ✅ |
| NVDA（xyz） | 0.92 bp | 0.29 bp/边 | 0.58 bp | +0.34 bp | ⚠️ |
| SAMSUNG（xyz） | 1.56 bp | 0.29 bp/边 | 0.58 bp | +0.98 bp | ✅ |

**核心结论**：**BTC 的价差（0.13 bp）比单边 maker 费率（1.44 bp）还小一个量级** —— 在最流动的标的上做市是结构性亏损，参数怎么调都不成立。
机会只在 **xyz 权益类**：费率低 5 倍 + 价差宽 7~14 倍。

⚠️ 上表**未计逆向选择**（挂单成交往往发生在不利方向）。真实净收益会更低。

### D. 限频 —— HFT 的硬天花板（官方）

**IP 级**

- REST 聚合权重 **1200 / 分钟**；`l2Book` / `allMids` / `clearinghouseState` / `orderStatus` / `spotClearinghouseState` 权重 **2**，其他 info 权重 20，`userRole` 权重 60
- WebSocket：最多 **10 连接**、30 新连接/分钟、1000 订阅、**向 HL 发消息 2000 条/分钟**、同时 inflight **100**

**地址级（最狠）**

- **每累计成交 1 USDC 才获得 1 次请求额度**；初始缓冲 **10,000 次**
- 被限流后降为 **每 10 秒 1 次请求**
- 撤单有独立额度：`min(limit + 100000, limit × 2)`（保证限流时仍能撤单）
- 挂单上限：默认 **1000 张**，每 500 万 USDC 成交 +1，上限 5000
- 拥塞时按前一日 maker 份额的 2 倍限流；**growth mode 的 HIP-3 资产对限流贡献更小**

**含义**：报价引擎每挂/撤一笔都在烧请求额度。要让 20 请求/分钟可持续，需 **≥20 USDC/分钟**的成交额 —— $500 本金下约 2.4 倍/小时的名义周转。
**低成交率的纯报价策略会被"每 10 秒 1 次"直接掐死。**

### E. 三条约束合起来的初步判断

```
① 费率 → 只有 xyz HIP-3 growth mode 下有空间；BTC/ETH 是 5 倍费率
② 盘口 → 只有 xyz 权益类有空间（BTC 价差 < 费率，结构性亏损）
③ 限频 → 纯高撤单率报价不可行；成交率必须撑住请求预算
──────────────────────────────────────────────
交集 = xyz 权益类 · 报价与吃单混合 · 高成交率 · 美股时段
```

**这与"BTC 秒级套利"那种典型 HFT 想象完全不同。** 方向需在 §一 课题书上确认。

---

## 七、工具清单

**公共入口**

| 文件 | 用途 |
|:---|:---|
| `_env.py` | 路径解析 + 只读数据库连接 + ts 归一 + 费率常量。本沙盒公共入口 |

**K 线线（第一轮，已跑完）**

| 文件 | 用途 |
|:---|:---|
| `fetch_hf.py` | **取数**：HL `candleSnapshot` 拉单标的多日 K 线，落本地沙盒 SQLite |
| `analyze_hf.py` | **单标的初筛**：波动率 / 自相关 / Corwin-Schultz 价差估计 / 朴素反转净收益 |
| `screen_symbols.py` | **候选池筛查**：批量跑三判据，排序输出 |
| `universe_scan.py` | **宇宙扫描**：xyz 全部标的按市场归属 + 流动性列出 |
| `adv_scan.py` | **真实 ADV 扫描**：从本地 1H 库按会话窗算工作日/周末/假日日均成交额 |
| `hf_infra.py` | 高频基础设施核查 |
| `sample_l2.py` | **L2 盘口采样**：按节拍抓真实价差/深度/失衡，落 `_l2.db` |

**L2 采集与 ETL（2026-09-16 起）**

| 文件 | 用途 |
|:---|:---|
| `ws_collector.py` | L2 采集器（云端 `xnlh-market-collector` 同源）；落 `data/l2_market/{SYM}/{YYYYMMDD_HH}.jsonl.gz` |
| `clean_l2.py` | **质量诊断**（只读）：13 项检查 → `L2_DATA_DICT.md` §四 |
| `l2_etl.py` | **归一化 + Parquet**：多成员 gzip → 单成员 → `data/l2_clean/`（按 sym 分区）。`--verify-only` 只校验 |

**L2 高频研究（2026-09-16 由 `hft_l2/` 并入）**

| 文件 | 用途 |
|:---|:---|
| `probe_l2.py` | **侦察**（单标的）：采样密度 / 价差结构 / 1s 自相关（回归 vs 动量） |
| `scan_universe.py` | **横截面扫描**：20 标的价差 vs HL 费率排名 + 事件密度 + 容量线索 |
| `lead_lag_l2.py` | **跨标的领先滞后**：16 只美股共同网格，`corr(obi_A, ret_B)` + 三个假象检验（异步采样 / 采样频率 / 分日稳定）。结论见 `FINDINGS.md` |
| `analyze_symbol.py` | **通用标的分析**：信号（失衡）+ 做市（挂单）双视角。`python3 analyze_symbol.py NBIS` |
| `slippage_survey.py` | **真实五档吃单滑点**：20 标的 × $1k/$10k/$100k，含覆盖率与 P90（2026-09-16 重写：原版按分片抽样，只命中 04/12/20 UTC，16 只美股被静默丢弃） |
| `explore_alpha.py` | **失衡信号能否覆盖费率**：IC 换成 bp（地板线 挂单 0.58 / 混合 1.15 / 吃单 1.72） |
| `explore_exec.py` | **真实可成交价重算**：口径 A 理想 mid / B 双边 taker / C 开 taker 平 maker + 逐档 VWAP |
| `explore_maker.py` | **逆向选择成本**：挂单被成交后 mid 的漂移方向 |
| `maker_fix.py` | 上者修正版：成交判定改 `bid1 < 挂单价`，P&L 拆「成交滞后」与「真漂移」两段 |
| `maker_roundtrip.py` | **往返闭环**：买单成交后卖单挂不挂得出去 |
| `mm_sim.py` | **做市模拟**：bid1 post-only 挂单 → 被穿越 → 立刻挂回原价差 |
| `toxic_filter.py` | **毒性订单流**：成交前的盘口特征能否预测"这次成交会有毒" |

**交易流研究（2026-09-18 起，trades 流上线后）**

| 文件 | 用途 |
|:---|:---|
| `probe_trades.py` | **交易流侦察**：覆盖 / 流量结构 / 采集延迟 / 地址集中度 / 与 L2 的可对齐性。五项只描述数据，不下结论 |
| `maker_econ.py` | **做市经济性**：用 `side` 推出做市方身份 → 测「挂单被吃后的持仓市值」随持有期的衰减。结论见 `FINDINGS.md` |
| `maker_edge_source.py` | **拆解头部做市商的 edge 来源**：三个假设（标的 / 对手方毒性 / 成交时价差）+ 分半稳健性 + H2 的机械相关证伪 |
| `maker_quote_infer.py` | **反向推理报价行为**：从成交反推档位 / 深度 / 库存倾斜 / 节拍。含「5 档盲区」实测（约 23% 成交在可见档位之外） |

**结果与数据**

| 文件 | 用途 |
|:---|:---|
| `_universe.json` / `_adv.json` / `_screen.json` / `_hf.db` / `_l2.db` | 扫描结果与本地数据 |
| `README.md` | 章程与规范（本文件） |
| `FINDINGS.md` | **结果台账** |
| `L2_DATA_DICT.md` | **L2 数据集口径 / 字段 / 陷阱** |
| `HF_INFRA.md` | 高频基础设施笔记 |

### 用法

```bash
# 数据源体检
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python3 quant/research/hanging_garden/_env.py"

# 宇宙扫描（市场归属 + 流动性）
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python3 quant/research/hanging_garden/studies/universe_scan.py"

# 取数 → 初筛 → 筛查
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python3 quant/research/hanging_garden/fetch_hf.py --symbol SNDK --interval 3m --days 7"
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python3 quant/research/hanging_garden/analyze_hf.py --symbol SNDK --interval 3m"
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python3 quant/research/hanging_garden/screen_symbols.py --top 12"

# 盘口实测（复用项目只读工具，输出重定向进本目录，不碰生产路径）
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python3 quant/scripts/audit_hl_liquidity.py \
  --symbols BTC,ETH,SOL,ARM,SAMSUNG,NVDA \
  --output quant/research/hanging_garden/_probe_liquidity.json"
```

```python
import sys; sys.path.insert(0, "quant/research/hanging_garden")
from _env import ro, BREADTH_DB, HL_TAKER, ts_to_epoch

con = ro("hyperliquid_1h.db")
rows = con.execute("SELECT ts, close FROM ohlcv_1h WHERE symbol=?", ("ARM",)).fetchall()
```

---

## 八、待办 (TODO)

- [x] **课题方向落定**：高频交易（用户 2026-09-13 指定），限定**美股 + 韩股**（xyz 权益类）
- [x] 样本量探测 → §四（2026-09-13）
- [x] 外部数据源核实 → §五（2026-09-13）
- [x] 高频硬约束实测（费率推导 / 盘口实测 / 限频核实）→ §六（2026-09-13）
- [x] 宇宙扫描 + 单标的深挖 + 28 只候选池筛查 → `FINDINGS.md`（2026-09-13）
- [x] **修正成交量口径**（周日快照 → 工作日会话窗 ADV，低估约 13 倍）→ `FINDINGS.md`（2026-09-13）
- [ ] 用「工作日 ADV × 盘中平均价差」重建候选池排序（两个正确基准相乘）
- [x] **拿 L2 盘口数据** —— 决定性前置。三选一：Reservoir（需 AWS 凭据）/ HL 实时 WS 自采（零成本）/ Dune（需企业账号）
      → ✅ **2026-09-16 落地**：走 HL 实时 WS 自采（零成本），`ws_collector.py` + 云端 `xnlh-market-collector`，20 标的 × 82 小时。口径见 `L2_DATA_DICT.md`
- [x] **会话窗内采 L2** —— ✅ 已覆盖（`in_sess` 标记随每条快照落盘，会话内 195,268 条）
- [ ] **换信号族** —— 本轮只测了价格反转；未测成交量失衡 / 盘口失衡 / 大单跟随 / 时段效应 / 跨标的领先滞后
- [ ] **确认标的** —— 待会话内价差出来后定
- [ ] 核对 `CXMT` / `UNITREE` 分类（周末占比 54.7% / 17.8%，异于股票常态 3~7%）
- [ ] 开题前先查历史包袱：同类方向是否已被撤案（见 §十）

---

## 九、状态快照

| 项 | 值 |
|:---|:---|
| 状态 | 🟡 **第一轮（K 线方向性）全灭；做市/执行线已开跑，L2 数据层 2026-09-21 已全量重建**（详见下方「卡点」实测列与 `L2_DATA_DICT.md`） |
| 建立时间 | 2026-09-13 |
| 已产出 | 章程 + 工具链（K 线 6 + L2 采集/ETL 3 + L2 研究 11，共 23 脚本）+ 数据源核实 + 硬约束实测 + 28 只筛查结果 |
| 已有结论 | ①BTC 做市结构性亏损（价差 0.13bp < 单边 maker 费 1.44bp）②1~3 分钟纯价格方向性 28 只全场 \|t\|<2，无稳定信号 ③最好毛收益 0.496bp < 双边 maker 费 0.58bp |
| 卡点 | ~~缺 L2 盘口数据~~ ✅ **2026-09-21 全量重建完成** —— 源 `data/l2_market/` **3,980 片 / 430 MB / 20 标的 × 199 片等长 / `20260913_04`→`20260921_10` UTC**；产物 `data/l2_clean/` **3,035,114 行 / 20 分区 / 163.1 MB / 40 列**，与 Python 逐行真值一致（`_EXPECT_TOTAL` 已同步）。<br>本轮 ETL 的两处必要改动：`union_by_name=true`（三代 schema 混读）+ 新增 `n_bids/n_asks` 与 `venue/data_kind/feed/event_time/recv_time_ms/request_time_ms` 代次列（32→40 列）。<br>⚠ **深档无样本**：`n_bids=20` 仅 **2,655 行（0.087%）且全在 09-21**，此前历史物理上只有 5 档 → 深档因子暂不可研。<br>面板外留档：`data/_stray/`（ORCL 游离单片 + `hf_l2_first_hour/` 9 片 B 代，后者与 l2_market 同名片**内容不同**，非副本，故未删）。<br>历史注记：09-21 上午本机曾处于"clean 层 0 文件 + 9 标的目录空"的残缺态（原因未查清，TTL 不足解释），本次拉数后已由 ETL 重建。 |

---

## 十、历史包袱（开题前必读）

| 事实 | 出处 |
|:---|:---|
| **卫星仓 MR 已撤案**：多腿（企稳抄超跌）4 篮全胜 +6.83%，但与 CTA 企稳期收益重叠，判定不互补 | `quant/docs/reports/BREADTH_GATE_20260903.md:61` |
| 凛冬堡门禁填空方案撤案：真信号存在但**无法前视识别**（代理准确率 ~50% = 抛硬币） | `quant/research/lindongbao/README.md` §二 |
| 凛冬堡事中减损撤案：五关过三关，**标的分半给出相反结论 + 跨库不复现** | `quant/research/lindongbao/README.md` §二·B |
| 凛冬堡容量瓶颈结论：`ret_z_24` / `reversal_12h` 五关全过但**需要并发 9~42**，生产上限 5；池内（动量池）全面劣化 | `quant/research/lindongbao/README.md` §二·C |

**教训（本沙盒直接沿用）**：

1. **前视是第一杀手** —— 事后分类再干净也没用，入场时点不可得就是不可交易。
2. **单库结论不算数** —— 原标准是跨库复现（`alpha_os` ↔ `hyperliquid_1h`）。
   2026-09-21 实测两库经软链已是同一物理文件 → 该轴一度失效，**现由五关 [5] 的
   samefile 判定 + 自动降级（库内流动性域复现）接管**，详见 `../README.md` §3.2。
3. **标的分半是照妖镜** —— 随机切两半跑同一条规则，方向相反即噪声。
4. **容量不是细节是前提** —— "策略有效但需要并发 42"等于无效。
5. **多 agent 并行时小步快提交** —— 工作区未提交改动可能被兄弟会话 sweep 入库。

---

## 十一、边界声明

- 本目录只读消费生产数据（`mode=ro`），**不写任何生产文件**
- 不修改父目录 `quant/research/README.md`（多 agent 并行，避免冲突）
- 不碰 `lindongbao/`（有独立负责人），也不被其引用
- 生产侧 `quant/trading/` 严禁反向引用本目录任何模块
