# Alpha操作系统

<cite>
**本文引用的文件**   
- [run.py](file://quant/alpha_os/run.py)
- [live_data.py](file://quant/alpha_os/live_data.py)
- [live_feature.py](file://quant/alpha_os/live_feature.py)
- [live_alpha.py](file://quant/alpha_os/live_alpha.py)
- [shadow_portfolio.py](file://quant/alpha_os/shadow_portfolio.py)
- [settings.py](file://quant/config/settings.py)
- [ws_collector_v3.py](file://quant/data/ws_collector_v3.py)
- [quality_check.py](file://quant/data/quality_check.py)
- [store.py](file://quant/features/store.py)
- [orderbook_features.py](file://quant/features/orderbook_features.py)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能与监控要点](#性能与监控要点)
8. [故障排除指南](#故障排除指南)
9. [结论](#结论)
10. [附录：配置与使用示例](#附录配置与使用示例)

## 简介
Alpha操作系统（AlphaOS）是XNLH体系中的实时数据处理编排器，围绕四阶段流水线组织数据流：数据采集、特征计算、信号生成、投资组合管理。系统以SQLite为核心存储，结合CCXT拉取交易所数据，通过可配置的因子与阈值生成交易信号，并以影子投资组合进行模拟验证，为实盘交易提供稳健的“先证后行”机制。

## 项目结构
AlphaOS位于 quant/alpha_os 目录下，包含运行入口与四大模块；配套的配置集中在 quant/config/settings.py；实时WebSocket采集与数据质量检查分别在 quant/data 下；更广泛的特征工程与订单簿微观结构分析在 quant/features 中。

```mermaid
graph TB
A["AlphaOS 运行入口<br/>quant/alpha_os/run.py"] --> B["数据采集模块<br/>quant/alpha_os/live_data.py"]
A --> C["特征计算模块<br/>quant/alpha_os/live_feature.py"]
A --> D["Alpha信号引擎<br/>quant/alpha_os/live_alpha.py"]
A --> E["影子投资组合<br/>quant/alpha_os/shadow_portfolio.py"]
F["集中配置<br/>quant/config/settings.py"] --> A
G["WebSocket采集v3<br/>quant/data/ws_collector_v3.py"] -.-> B
H["数据质量检查<br/>quant/data/quality_check.py"] -.-> B
I["通用特征库(历史)<br/>quant/features/store.py"] -.-> C
J["订单簿特征与IC扫描<br/>quant/features/orderbook_features.py"] -.-> C
```

**图表来源** 
- [run.py:1-151](file://quant/alpha_os/run.py#L1-L151)
- [live_data.py:1-342](file://quant/alpha_os/live_data.py#L1-L342)
- [live_feature.py:1-197](file://quant/alpha_os/live_feature.py#L1-L197)
- [live_alpha.py:1-220](file://quant/alpha_os/live_alpha.py#L1-L220)
- [shadow_portfolio.py:1-306](file://quant/alpha_os/shadow_portfolio.py#L1-L306)
- [settings.py:1-185](file://quant/config/settings.py#L1-L185)
- [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)
- [quality_check.py:1-209](file://quant/data/quality_check.py#L1-L209)
- [store.py:1-279](file://quant/features/store.py#L1-L279)
- [orderbook_features.py:1-203](file://quant/features/orderbook_features.py#L1-L203)

**章节来源**
- [run.py:1-151](file://quant/alpha_os/run.py#L1-L151)
- [settings.py:1-185](file://quant/config/settings.py#L1-L185)

## 核心组件
- 数据采集（live_data）：从Binance期货接口拉取OHLCV、持仓量（OI）、资金费率（Funding），写入SQLite并维护索引；支持回补与持续模式。
- 特征计算（live_feature）：基于OI与价格序列计算滚动变化率、IC（信息系数）与分位数位置，输出快照表。
- Alpha信号（live_alpha）：基于OI价值变化因子与滚动百分位阈值生成多空信号，内置最大持仓时长控制与状态机。
- 影子组合（shadow_portfolio）：按固定仓位与风控规则（止损/止盈/移动止损/超时）模拟交易，记录权益曲线与交易明细。

**章节来源**
- [live_data.py:1-342](file://quant/alpha_os/live_data.py#L1-L342)
- [live_feature.py:1-197](file://quant/alpha_os/live_feature.py#L1-L197)
- [live_alpha.py:1-220](file://quant/alpha_os/live_alpha.py#L1-L220)
- [shadow_portfolio.py:1-306](file://quant/alpha_os/shadow_portfolio.py#L1-L306)

## 架构总览
AlphaOS采用“单进程+SQLite”的轻量架构，通过命令行参数切换单次执行、连续运行与状态查看。运行时强加进程锁避免重复实例。

```mermaid
sequenceDiagram
participant CLI as "命令行"
participant OS as "AlphaOS.run_cycle"
participant Data as "数据采集(live_data)"
participant Feat as "特征计算(live_feature)"
participant Alpha as "信号引擎(live_alpha)"
participant Port as "影子组合(shadow_portfolio)"
CLI->>OS : 启动(run.py)
OS->>Data : fetch_all()
Data-->>OS : OHLCV/OI/Funding计数
OS->>Feat : compute_all_features()
Feat-->>OS : 特征快照
OS->>Alpha : get_all_signals()
Alpha-->>OS : 信号集合
OS->>Port : get_performance()
Port-->>OS : 权益/回撤/胜率等指标
OS-->>CLI : 打印周期结果
```

**图表来源** 
- [run.py:48-106](file://quant/alpha_os/run.py#L48-L106)
- [live_data.py:212-237](file://quant/alpha_os/live_data.py#L212-L237)
- [live_feature.py:113-121](file://quant/alpha_os/live_feature.py#L113-L121)
- [live_alpha.py:129-141](file://quant/alpha_os/live_alpha.py#L129-L141)
- [shadow_portfolio.py:194-219](file://quant/alpha_os/shadow_portfolio.py#L194-L219)

## 详细组件分析

### 数据采集模块（live_data）
- 数据库初始化：创建ohlcv_1h、open_interest、funding_rate、data_log表及索引。
- 交易所接入：ccxt.binance，本地Windows环境自动启用代理；开启限流。
- 数据拉取：分别获取OHLCV、OI、Funding，统一时间戳格式并批量写入。
- 数据质量：OI保存时对oi_value做<=0过滤，避免API字段映射异常导致脏数据。
- 回补与持续：支持按天回补历史数据与周期性轮询更新。

```mermaid
flowchart TD
Start(["开始"]) --> InitDB["初始化数据库与索引"]
InitDB --> CreateExch["创建交易所实例(Binance)"]
CreateExch --> FetchOHLCV["拉取OHLCV并保存"]
CreateExch --> FetchOI["拉取OI并校验oi_value>0"]
CreateExch --> FetchFunding["拉取Funding并去重"]
FetchOHLCV --> LoopNext{"是否继续?"}
FetchOI --> LoopNext
FetchFunding --> LoopNext
LoopNext --> |是| Sleep["休眠间隔"]
LoopNext --> |否| End(["结束"])
Sleep --> LoopNext
```

**图表来源** 
- [live_data.py:32-71](file://quant/alpha_os/live_data.py#L32-L71)
- [live_data.py:101-126](file://quant/alpha_os/live_data.py#L101-L126)
- [live_data.py:132-206](file://quant/alpha_os/live_data.py#L132-L206)
- [live_data.py:212-237](file://quant/alpha_os/live_data.py#L212-L237)
- [live_data.py:240-276](file://quant/alpha_os/live_data.py#L240-L276)

**章节来源**
- [live_data.py:1-342](file://quant/alpha_os/live_data.py#L1-L342)

### 特征计算模块（live_feature）
- 输入：OI值序列与收盘价序列，对齐时间轴。
- 因子：oiv_chg_6h（OI价值24小时变化率）、oi_val_chg_6h、oi_chg_6h、前向收益fwd_6h/fwd_24h。
- 评估：滚动Spearman IC（过去168h窗口），以及过去收益的IC作为权重参考；计算当前因子值的滚动分位数。
- 输出：feature_snapshots表，含close、oi_value、各因子、IC与p值、分位数排名、数据点数。

```mermaid
flowchart TD
S(["读取OI与价格"]) --> Merge["时间对齐合并"]
Merge --> CheckLen{"样本数>=200?"}
CheckLen --> |否| ExitNone["返回None"]
CheckLen --> |是| CalcFactors["计算oiv_chg_6h等因子与前向收益"]
CalcFactors --> CalcIC["滚动IC(168h窗口)与p值"]
CalcIC --> PctRank["计算当前因子滚动分位数"]
PctRank --> SaveSnap["写入feature_snapshots"]
SaveSnap --> Done(["完成"])
```

**图表来源** 
- [live_feature.py:24-111](file://quant/alpha_os/live_feature.py#L24-L111)
- [live_feature.py:123-146](file://quant/alpha_os/live_feature.py#L123-L146)

**章节来源**
- [live_feature.py:1-197](file://quant/alpha_os/live_feature.py#L1-L197)

### Alpha信号引擎（live_alpha）
- 因子：oiv_chg_6h（OI价值24小时变化率）。
- 阈值：168h滚动百分位的上/下20%触发开仓，50%分位作为平仓条件。
- 状态机：跟踪每标的持仓与入场时间，超过最大持仓时长强制退出。
- 输出：signal_snapshots表，含signal、action、factor、p_high/p_low、percentile等。

```mermaid
flowchart TD
Start(["读取OI序列"]) --> Factor["计算oiv_chg_6h"]
Factor --> Window{"窗口长度足够?"}
Window --> |否| ReturnNone["返回None"]
Window --> |是| Thresholds["计算上下20%分位"]
Thresholds --> StateCheck{"当前持仓状态"}
StateCheck --> |空仓| OpenRule{"高于上分位? 低于下分位?"}
OpenRule --> |是| OpenPos["开多/空"]
OpenRule --> |否| Hold["持有空仓"]
StateCheck --> |多头| CloseLong{"低于50%分位? 或超时?"}
CloseLong --> |是| ClosePos["平多"]
CloseLong --> |否| HoldLong["持多"]
StateCheck --> |空头| CloseShort{"高于50%分位? 或超时?"}
CloseShort --> |是| ClosePos["平空"]
CloseShort --> |否| HoldShort["持空"]
OpenPos --> UpdateState["更新状态与时间戳"]
ClosePos --> UpdateState
Hold --> UpdateState
HoldLong --> UpdateState
HoldShort --> UpdateState
UpdateState --> Output["输出信号快照"]
```

**图表来源** 
- [live_alpha.py:40-127](file://quant/alpha_os/live_alpha.py#L40-L127)
- [live_alpha.py:160-183](file://quant/alpha_os/live_alpha.py#L160-L183)

**章节来源**
- [live_alpha.py:1-220](file://quant/alpha_os/live_alpha.py#L1-L220)

### 影子投资组合（shadow_portfolio）
- 初始资金与仓位：固定比例分配，买入/卖出手续费与滑点计入成本。
- 出场规则：固定止损、移动止损、止盈、最大持仓时长。
- 权益曲线：逐时点更新未实现盈亏，记录峰值资本用于回撤计算。
- 输出：shadow_equity与shadow_trades表，支持报告查询。

```mermaid
classDiagram
class ShadowPortfolio {
+capital : float
+positions : dict
+trades : list
+equity_curve : list
+peak_capital : float
+open_position(symbol, side, price, timestamp) void
+close_position(symbol, price, timestamp, exit_type) void
+check_exits(prices, timestamp) void
+update_equity(prices, timestamp) void
+get_performance() dict
}
```

**图表来源** 
- [shadow_portfolio.py:36-219](file://quant/alpha_os/shadow_portfolio.py#L36-L219)
- [shadow_portfolio.py:222-259](file://quant/alpha_os/shadow_portfolio.py#L222-L259)

**章节来源**
- [shadow_portfolio.py:1-306](file://quant/alpha_os/shadow_portfolio.py#L1-L306)

### 运行入口与编排（run.py）
- 进程锁：跨平台文件锁防止重复实例。
- 四阶段编排：fetch_all → compute_all_features → get_all_signals → shadow portfolio性能展示。
- 模式：单次执行、连续模式（可配置间隔）、状态查看。

```mermaid
sequenceDiagram
participant Main as "run.py主程序"
participant AlphaOS as "AlphaOS类"
participant Data as "live_data"
participant Feat as "live_feature"
participant Alpha as "live_alpha"
participant Port as "shadow_portfolio"
Main->>AlphaOS : 构造(连接DB/交易所/Alpha/组合)
Main->>AlphaOS : run_cycle()
AlphaOS->>Data : fetch_all()
AlphaOS->>Feat : compute_all_features()
AlphaOS->>Alpha : get_all_signals()
AlphaOS->>Port : get_performance()
AlphaOS-->>Main : 打印结果
```

**图表来源** 
- [run.py:17-34](file://quant/alpha_os/run.py#L17-L34)
- [run.py:48-106](file://quant/alpha_os/run.py#L48-L106)
- [run.py:132-151](file://quant/alpha_os/run.py#L132-L151)

**章节来源**
- [run.py:1-151](file://quant/alpha_os/run.py#L1-L151)

### 实时数据管道与WebSocket集成
- CCXT拉取：适用于OHLCV/OI/Funding的历史与最新快照。
- WebSocket采集：ws_collector_v3.py订阅OKEx的OI、资金费率与爆仓订单，缓冲批量落库，具备超时重连与错误恢复。
- 数据质量：quality_check.py对DuckDB市场数据进行拆股/合股、缺失、异常值、单调性、重复、价格范围、成交量等检查。

```mermaid
graph TB
WS["WebSocket采集v3<br/>ws_collector_v3.py"] --> DBWS["ws_realtime.db"]
CCXT["CCXT拉取<br/>live_data.py"] --> DBALPHA["alpha_os.db"]
QC["数据质量检查<br/>quality_check.py"] --> DuckDB["market_data.duckdb"]
DBALPHA --> FEAT["特征计算<br/>live_feature.py"]
DBWS --> DASH["Dashboard API<br/>add_ws_page.py"]
```

**图表来源** 
- [ws_collector_v3.py:93-201](file://quant/data/ws_collector_v3.py#L93-L201)
- [quality_check.py:134-209](file://quant/data/quality_check.py#L134-L209)
- [live_data.py:212-237](file://quant/alpha_os/live_data.py#L212-L237)

**章节来源**
- [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)
- [quality_check.py:1-209](file://quant/data/quality_check.py#L1-L209)

### 特征工程与因子合成
- 基础特征库（store.py）：从DuckDB读取K线，批量计算收益率、波动率、回撤、涨幅、绿柱比例、缺口、实体比、上下影线、EMA距离与斜率、RSI、连涨连跌、动量、成交量比率与Z值、波动区间比、趋势与波动状态等。
- 订单簿微观特征（orderbook_features.py）：不平衡度、价差、买卖深度、事件特征（扩缩、消失/激增、翻转、极端买卖）、持久性与跨窗口组合，并进行多期向前收益的IC扫描与报告生成。

```mermaid
flowchart TD
Klines["K线数据(DuckDB)"] --> BaseFeats["基础特征计算(store.py)"]
OB["订单簿快照(DuckDB)"] --> MicroFeats["微观特征(orderbook_features.py)"]
BaseFeats --> FeatureStore["features.db"]
MicroFeats --> ICScan["IC扫描与报告"]
```

**图表来源** 
- [store.py:44-118](file://quant/features/store.py#L44-L118)
- [store.py:121-201](file://quant/features/store.py#L121-L201)
- [orderbook_features.py:38-87](file://quant/features/orderbook_features.py#L38-L87)
- [orderbook_features.py:90-121](file://quant/features/orderbook_features.py#L90-L121)

**章节来源**
- [store.py:1-279](file://quant/features/store.py#L1-L279)
- [orderbook_features.py:1-203](file://quant/features/orderbook_features.py#L1-L203)

## 依赖关系分析
- 模块内聚：AlphaOS将数据、特征、信号、组合解耦为独立模块，通过SQLite共享数据。
- 外部依赖：ccxt（交易所接口）、websocket（OKEx实时）、duckdb（高效列存查询）、sqlite3（本地持久化）。
- 潜在循环：无直接循环依赖；run.py聚合调用各模块。
- 集成点：dashboard通过API读取ws_realtime.db；quality_check与store.py读写DuckDB。

```mermaid
graph LR
Run["run.py"] --> Data["live_data.py"]
Run --> Feat["live_feature.py"]
Run --> Alpha["live_alpha.py"]
Run --> Port["shadow_portfolio.py"]
Data --> CCXT["ccxt"]
WS["ws_collector_v3.py"] --> SQLite["ws_realtime.db"]
Store["store.py"] --> DuckDB["market_data_server.duckdb"]
Quality["quality_check.py"] --> DuckDB
```

**图表来源** 
- [run.py:1-151](file://quant/alpha_os/run.py#L1-L151)
- [live_data.py:1-342](file://quant/alpha_os/live_data.py#L1-L342)
- [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)
- [store.py:1-279](file://quant/features/store.py#L1-L279)
- [quality_check.py:1-209](file://quant/data/quality_check.py#L1-L209)

**章节来源**
- [run.py:1-151](file://quant/alpha_os/run.py#L1-L151)

## 性能与监控要点
- 批处理写入：OI/OHLCV/Funding均使用executemany批量插入，减少IO开销。
- 索引优化：ts与symbol建索引提升查询效率。
- 滑动窗口：IC与分位数计算采用滚动窗口，注意窗口大小与数据长度匹配。
- 日志与状态：data_log记录关键事件；show_status汇总各表行数与时间范围。
- 监控建议：
  - 关注OI oi_value有效性（<=0跳过）与数据连续性。
  - 监控IC稳定性与p值，避免过拟合。
  - 影子组合的MDD、胜率、持仓时长分布。
  - WebSocket连接健康与重连频率。

[本节为通用指导，不直接分析具体文件]

## 故障排除指南
- 无法获取进程锁：确认是否存在其他AlphaOS实例占用锁文件。
- OI数据异常：检查API字段映射（openInterestAmount/openInterestValue），确保oi_value>0。
- 数据缺失或重复：运行quality_check.py定位gap、重复时间戳与异常值。
- WebSocket断连：观察重连日志，确认网络与证书设置。
- 信号无输出：确认OI与价格数据长度满足窗口要求，检查分位阈值与最大持仓时长。

**章节来源**
- [live_data.py:169-191](file://quant/alpha_os/live_data.py#L169-L191)
- [quality_check.py:134-209](file://quant/data/quality_check.py#L134-L209)
- [ws_collector_v3.py:184-201](file://quant/data/ws_collector_v3.py#L184-L201)
- [run.py:17-34](file://quant/alpha_os/run.py#L17-L34)

## 结论
AlphaOS以清晰的四阶段流水线与轻量SQLite存储实现了从数据采集到信号生成与模拟交易的闭环。通过严格的OI数据质量检查、滚动IC评估与影子组合风控，系统在保持低复杂度的同时提供了可靠的实盘前置验证能力。后续可扩展更多因子与订单簿微观特征，增强信号鲁棒性与收益稳定性。

[本节为总结，不直接分析具体文件]

## 附录：配置与使用示例
- 运行模式：
  - 单次执行：python alpha_os/run.py
  - 连续模式：python alpha_os/run.py --live --interval 300
  - 状态查看：python alpha_os/run.py --status
- 数据采集：
  - 单次拉取：python alpha_os/live_data.py
  - 持续模式：python alpha_os/live_data.py --live --interval 300
  - 历史回补：python alpha_os/live_data.py --backfill --days 30
- 特征计算：
  - 单次计算：python alpha_os/live_feature.py
  - 持续模式：python alpha_os/live_feature.py --live --interval 3600
- Alpha信号：
  - 单次生成：python alpha_os/live_alpha.py
  - 持续模式：python alpha_os/live_alpha.py --live --interval 3600
- 影子组合：
  - 单次运行：python alpha_os/shadow_portfolio.py
  - 持续模式：python alpha_os/shadow_portfolio.py --live --interval 3600
  - 报告查看：python alpha_os/shadow_portfolio.py --report
- 集中配置（settings.py）：
  - SYMBOLS、SYMBOL_MAP、EXCHANGE_PRECISION
  - FACTOR_NAME与FACTOR_PARAMS（lookback、threshold、timeframe）
  - RISK_PARAMS（固定止损、移动止损、止盈、最大持仓时长、最大持仓数）
  - ALLOCATION_WEIGHTS、INITIAL_CAPITAL
  - BACKTEST_PARAMS（手续费、滑点、年K线根数、杠杆）
  - SERVER_HOST、SERVER_USER、SERVER_XNLH_DIR
  - DASHBOARD_PORT、DASHBOARD_HOST
  - TELEGRAM_BOT_TOKEN、TELEGRAM_CHAT_ID

**章节来源**
- [run.py:132-151](file://quant/alpha_os/run.py#L132-L151)
- [live_data.py:319-342](file://quant/alpha_os/live_data.py#L319-L342)
- [live_feature.py:167-197](file://quant/alpha_os/live_feature.py#L167-L197)
- [live_alpha.py:189-220](file://quant/alpha_os/live_alpha.py#L189-L220)
- [shadow_portfolio.py:280-306](file://quant/alpha_os/shadow_portfolio.py#L280-L306)
- [settings.py:48-112](file://quant/config/settings.py#L48-L112)
- [settings.py:116-135](file://quant/config/settings.py#L116-L135)
- [settings.py:161-185](file://quant/config/settings.py#L161-L185)