# AlphaOS实时操作系统

<cite>
**本文引用的文件**   
- [run.py](file://quant/alpha_os/run.py)
- [live_data.py](file://quant/alpha_os/live_data.py)
- [live_feature.py](file://quant/alpha_os/live_feature.py)
- [live_alpha.py](file://quant/alpha_os/live_alpha.py)
- [shadow_portfolio.py](file://quant/alpha_os/shadow_portfolio.py)
- [settings.py](file://quant/config/settings.py)
- [ws_collector_v3.py](file://quant/data/ws_collector_v3.py)
- [ws_orderbook_collector.py](file://quant/data/ws_orderbook_collector.py)
- [ws_trades_collector.py](file://quant/data/ws_trades_collector.py)
- [feature_registry.py](file://quant/features/feature_registry.py)
- [base.py](file://quant/strategies/base.py)
- [engine.py](file://quant/trading/engine.py)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能与内存管理](#性能与内存管理)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录：扩展指南](#附录扩展指南)

## 简介
AlphaOS是XNLH量化交易系统的实时操作系统，负责“数据采集 → 特征计算 → Alpha信号生成 → 影子组合验证”的端到端流水线。系统采用事件驱动与批处理混合模式，通过SQLite作为统一数据总线，结合WebSocket与REST接口接入交易所数据，提供可观测、可扩展、可回滚的实盘前验证环境。

## 项目结构
AlphaOS位于 quant/alpha_os 目录下，包含四个阶段模块与一个编排器入口：
- 数据采集：live_data（OHLCV/OI/Funding）
- 特征计算：live_feature（因子与IC等）
- Alpha信号：live_alpha（基于OI变化分位阈值策略）
- 影子组合：shadow_portfolio（模拟交易与绩效统计）
- 编排器：run（四阶段调度、进程锁、CLI）

```mermaid
graph TB
A["编排器 run.py<br/>AlphaOS"] --> B["数据采集 live_data.py<br/>fetch_all/save_*"]
A --> C["特征计算 live_feature.py<br/>compute_all_features/save_features"]
A --> D["Alpha信号 live_alpha.py<br/>LiveAlpha.get_all_signals"]
A --> E["影子组合 shadow_portfolio.py<br/>ShadowPortfolio.update_equity/get_performance"]
B --> F["SQLite alpha_os.db<br/>ohlcv_1h/open_interest/funding_rate"]
C --> F
D --> F
E --> F
```

**图表来源** 
- [run.py:48-106](file://quant/alpha_os/run.py#L48-L106)
- [live_data.py:212-237](file://quant/alpha_os/live_data.py#L212-L237)
- [live_feature.py:113-121](file://quant/alpha_os/live_feature.py#L113-L121)
- [live_alpha.py:129-141](file://quant/alpha_os/live_alpha.py#L129-L141)
- [shadow_portfolio.py:168-219](file://quant/alpha_os/shadow_portfolio.py#L168-L219)

**章节来源**
- [run.py:1-151](file://quant/alpha_os/run.py#L1-L151)

## 核心组件
- 编排器 AlphaOS：进程锁、数据库连接、四阶段循环执行、状态展示、连续运行模式。
- 数据采集：创建交易所实例、拉取OHLCV/OI/Funding、写入SQLite并记录日志。
- 特征引擎：读取OI与价格序列，计算多期收益率、OI变化、滚动IC与百分位排名，落库快照。
- Alpha引擎：基于OI值24小时变化分位数阈值触发开平仓与超时退出，维护持仓状态与历史。
- 影子组合：模拟资金、手续费、滑点、止损止盈、移动止损、最大持仓时长，输出权益曲线与绩效指标。

**章节来源**
- [run.py:48-106](file://quant/alpha_os/run.py#L48-L106)
- [live_data.py:32-71](file://quant/alpha_os/live_data.py#L32-L71)
- [live_feature.py:24-111](file://quant/alpha_os/live_feature.py#L24-L111)
- [live_alpha.py:29-141](file://quant/alpha_os/live_alpha.py#L29-L141)
- [shadow_portfolio.py:36-219](file://quant/alpha_os/shadow_portfolio.py#L36-L219)

## 架构总览
AlphaOS以SQLite为数据总线，各阶段通过函数式API交互；编排器按固定顺序调用，支持单次/连续模式。WebSocket采集器作为外部数据源，提供高频订单簿与成交流，供更高级的特征或策略使用（当前AlphaOS主流程使用REST拉取）。

```mermaid
sequenceDiagram
participant CLI as "命令行"
participant OS as "AlphaOS(run.py)"
participant Data as "数据采集(live_data.py)"
participant Feat as "特征计算(live_feature.py)"
participant Alpha as "Alpha信号(live_alpha.py)"
participant Shadow as "影子组合(shadow_portfolio.py)"
participant DB as "SQLite(alpha_os.db)"
CLI->>OS : 启动(单次/连续/状态)
OS->>Data : fetch_all()
Data->>DB : 写入ohlcv_1h/open_interest/funding_rate
OS->>Feat : compute_all_features()
Feat->>DB : 读取OI与价格, 计算因子/IC
Feat->>DB : 保存feature_snapshots
OS->>Alpha : get_all_signals()
Alpha->>DB : 读取OI序列, 计算分位阈值
Alpha->>DB : 保存signal_snapshots
OS->>Shadow : get_performance()/update_equity()
Shadow->>DB : 写入shadow_equity/shadow_trades
OS-->>CLI : 打印周期结果
```

**图表来源** 
- [run.py:60-106](file://quant/alpha_os/run.py#L60-L106)
- [live_data.py:212-237](file://quant/alpha_os/live_data.py#L212-L237)
- [live_feature.py:113-146](file://quant/alpha_os/live_feature.py#L113-L146)
- [live_alpha.py:129-183](file://quant/alpha_os/live_alpha.py#L129-L183)
- [shadow_portfolio.py:222-259](file://quant/alpha_os/shadow_portfolio.py#L222-L259)

## 详细组件分析

### 数据采集阶段（WebSocket与REST）
- REST路径（AlphaOS内置）：通过ccxt拉取OHLCV/OI/Funding，使用INSERT OR REPLACE保证当前K线更新，OI字段兼容新旧CCXT语义，过滤无效记录。
- WebSocket路径（外部采集器）：OKX WS订阅OI/Funding/Liquidations与Orderbooks5/Tickers，内存维护盘口状态，定时切片落库，具备自动重连与缓冲批量写入。

```mermaid
flowchart TD
Start(["开始"]) --> Init["初始化DB与Exchange"]
Init --> FetchOHLCV["拉取OHLCV"]
Init --> FetchOI["拉取OI"]
Init --> FetchFunding["拉取Funding"]
FetchOHLCV --> SaveOHLCV["写入ohlcv_1h (OR REPLACE)"]
FetchOI --> SaveOI["写入open_interest (校验oi_value>0)"]
FetchFunding --> SaveFunding["写入funding_rate (IGNORE重复)"]
SaveOHLCV --> Log["记录日志"]
SaveOI --> Log
SaveFunding --> Log
Log --> End(["结束"])
```

**图表来源** 
- [live_data.py:101-126](file://quant/alpha_os/live_data.py#L101-L126)
- [live_data.py:132-206](file://quant/alpha_os/live_data.py#L132-L206)
- [live_data.py:212-237](file://quant/alpha_os/live_data.py#L212-L237)

**章节来源**
- [live_data.py:32-71](file://quant/alpha_os/live_data.py#L32-L71)
- [live_data.py:101-126](file://quant/alpha_os/live_data.py#L101-L126)
- [live_data.py:132-206](file://quant/alpha_os/live_data.py#L132-L206)
- [ws_collector_v3.py:93-202](file://quant/data/ws_collector_v3.py#L93-L202)
- [ws_orderbook_collector.py:50-119](file://quant/data/ws_orderbook_collector.py#L50-L119)
- [ws_trades_collector.py:51-147](file://quant/data/ws_trades_collector.py#L51-L147)

### 特征计算阶段（实时指标更新）
- 输入：OI与价格时间序列（至少200条），合并对齐后计算多期收益率、OI变化、向前收益、滚动Spearman IC与百分位排名。
- 输出：每标的最新特征快照，含close、oi_value、oiv_chg_6h、ic_24h、percentile_rank等，落库feature_snapshots。

```mermaid
classDiagram
class LiveFeature {
+compute_features(conn, symbol) dict
+compute_all_features(conn) dict
+save_features(conn, features) void
+print_features(features) void
}
class FeatureSnapshot {
+ts TEXT
+symbol TEXT
+oiv_chg_6h REAL
+oi_val_chg_6h REAL
+ic_24h REAL
+ic_p REAL
+ic_past REAL
+percentile_rank REAL
+close REAL
+oi_value REAL
}
LiveFeature --> FeatureSnapshot : "写入"
```

**图表来源** 
- [live_feature.py:24-111](file://quant/alpha_os/live_feature.py#L24-L111)
- [live_feature.py:123-146](file://quant/alpha_os/live_feature.py#L123-L146)

**章节来源**
- [live_feature.py:24-111](file://quant/alpha_os/live_feature.py#L24-L111)
- [live_feature.py:113-146](file://quant/alpha_os/live_feature.py#L113-L146)

### Alpha信号生成阶段（策略执行）
- 因子：OI值24小时变化率 oiv_chg_6h（代码中变量名与注释存在差异，逻辑以24h变化为主）。
- 规则：基于过去168根K线的分位数阈值（上20%/下20%）触发开仓，跌破中位数平仓；最长持仓24小时强制退出。
- 状态：维护每个标的的持仓方向与入场时间，输出action（OPEN_LONG/OPEN_SHORT/CLOSE_LONG/CLOSE_SHORT/TIMEOUT_EXIT）。

```mermaid
flowchart TD
S(["进入get_signal"]) --> LoadOI["加载OI序列(最近LOOKBACK+48)"]
LoadOI --> CheckLen{"长度足够?"}
CheckLen -- 否 --> ReturnNone["返回None"]
CheckLen -- 是 --> Factor["计算24h变化率"]
Factor --> Window["取窗口(过去LOOKBACK)"]
Window --> Thresholds["计算p_high/p_low(20%/80%)"]
Thresholds --> StateCheck{"检查持仓与超时"}
StateCheck --> |超时| TimeoutExit["TIMEOUT_EXIT"]
StateCheck --> |未超时| GenSignal["根据阈值生成新信号"]
GenSignal --> UpdateState["更新持仓与入场时间"]
UpdateState --> ReturnSig["返回信号字典"]
```

**图表来源** 
- [live_alpha.py:40-127](file://quant/alpha_os/live_alpha.py#L40-L127)

**章节来源**
- [live_alpha.py:29-141](file://quant/alpha_os/live_alpha.py#L29-L141)
- [live_alpha.py:160-183](file://quant/alpha_os/live_alpha.py#L160-L183)

### 影子组合阶段（模拟交易验证）
- 参数：初始资金、单币仓位比例、买卖手续费、滑点、固定止损、止盈、移动止损、最大持仓时长。
- 逻辑：逐周期更新权益曲线，检查止损/止盈/移动止损/超时退出，记录交易明细与绩效指标（总收益、MDD、胜率、持仓数）。

```mermaid
classDiagram
class ShadowPortfolio {
+capital REAL
+positions map
+trades list
+equity_curve list
+peak_capital REAL
+open_position(symbol, side, price, timestamp)
+close_position(symbol, price, timestamp, exit_type)
+check_exits(prices, timestamp)
+update_equity(prices, timestamp)
+get_performance() dict
}
class SnapshotTables {
+shadow_equity(ts,equity,capital,positions)
+shadow_trades(id,symbol,side,entry_price,entry_time,exit_price,exit_time,exit_type,pnl,return_pct)
}
ShadowPortfolio --> SnapshotTables : "持久化"
```

**图表来源** 
- [shadow_portfolio.py:36-219](file://quant/alpha_os/shadow_portfolio.py#L36-L219)
- [shadow_portfolio.py:222-259](file://quant/alpha_os/shadow_portfolio.py#L222-L259)

**章节来源**
- [shadow_portfolio.py:36-219](file://quant/alpha_os/shadow_portfolio.py#L36-L219)
- [shadow_portfolio.py:222-259](file://quant/alpha_os/shadow_portfolio.py#L222-L259)

### 编排器与事件驱动
- 进程锁：确保同一时刻仅一个AlphaOS实例运行。
- 生命周期：run_cycle依次执行四阶段；run_live周期性循环；show_status汇总状态。
- 事件驱动：各阶段通过SQLite表作为事件总线，后续可与消息队列集成实现异步解耦。

```mermaid
sequenceDiagram
participant Main as "main()"
participant OS as "AlphaOS"
Main->>OS : __init__(conn, exchange, alpha, portfolio)
Main->>OS : run_cycle()
OS->>OS : fetch_all()
OS->>OS : compute_all_features()
OS->>OS : get_all_signals()
OS->>OS : get_performance()
OS-->>Main : 打印结果
```

**图表来源** 
- [run.py:48-106](file://quant/alpha_os/run.py#L48-L106)

**章节来源**
- [run.py:17-34](file://quant/alpha_os/run.py#L17-L34)
- [run.py:60-106](file://quant/alpha_os/run.py#L60-L106)
- [run.py:132-151](file://quant/alpha_os/run.py#L132-L151)

## 依赖关系分析
- AlphaOS编排器依赖四个阶段模块；数据采集依赖ccxt与SQLite；特征与Alpha依赖pandas/numpy/scipy；影子组合依赖SQLite与numpy。
- 配置集中管理于 config/settings.py，定义路径、符号映射、风控与分配权重等。
- 外部WebSocket采集器独立运行，提供高频数据，可作为未来特征扩展的数据源。

```mermaid
graph LR
Run["run.py"] --> LD["live_data.py"]
Run --> LF["live_feature.py"]
Run --> LA["live_alpha.py"]
Run --> SP["shadow_portfolio.py"]
LD --> CCXT["ccxt"]
LD --> SQLite["sqlite3"]
LF --> Pandas["pandas"]
LF --> Numpy["numpy"]
LF --> Scipy["scipy"]
LA --> Pandas
LA --> Numpy
SP --> SQLite
Settings["config/settings.py"] --> Run
```

**图表来源** 
- [run.py:42-45](file://quant/alpha_os/run.py#L42-L45)
- [live_data.py:16-21](file://quant/alpha_os/live_data.py#L16-L21)
- [live_feature.py:14-18](file://quant/alpha_os/live_feature.py#L14-L18)
- [live_alpha.py:15-18](file://quant/alpha_os/live_alpha.py#L15-L18)
- [shadow_portfolio.py:16-19](file://quant/alpha_os/shadow_portfolio.py#L16-L19)
- [settings.py:18-30](file://quant/config/settings.py#L18-L30)

**章节来源**
- [settings.py:18-30](file://quant/config/settings.py#L18-L30)
- [settings.py:48-98](file://quant/config/settings.py#L48-L98)

## 性能与内存管理
- 数据采集：
  - OHLCV使用INSERT OR REPLACE避免重复且允许当前K线更新。
  - OI写入前进行oi_value有效性校验，跳过异常记录，降低脏数据风险。
  - Funding使用INSERT OR IGNORE去重。
- 特征计算：
  - 基于pandas向量化计算，注意窗口长度与缺失值处理，避免过大DataFrame导致内存峰值。
- Alpha信号：
  - 仅保留必要状态（持仓与入场时间），信号历史追加至内存列表，建议定期清理或落库。
- 影子组合：
  - 权益曲线与交易记录在内存中累积，建议周期性持久化与归档，防止内存膨胀。
- 外部WS采集器：
  - 使用缓冲批量写入与定时flush，降低DB写入频率；断线自动重连。

[本节为通用指导，不直接分析具体文件]

## 故障排查指南
- 进程冲突：确认进程锁文件是否存在，避免多实例同时运行。
- 数据缺失：检查ohlcv_1h/open_interest/funding_rate表的最新时间戳与行数。
- OI字段异常：确认CCXT版本字段映射（openInterestAmount/openInterestValue），跳过oi_value<=0的记录。
- 信号无输出：确认OI序列长度满足LOOKBACK+24，检查分位数阈值与持仓超时逻辑。
- 影子组合无交易：确认价格数据可用，检查止损/止盈/移动止损参数是否过于严格。
- WS采集器断线：查看重连日志，确认订阅频道与证书设置。

**章节来源**
- [live_data.py:150-191](file://quant/alpha_os/live_data.py#L150-L191)
- [live_alpha.py:40-127](file://quant/alpha_os/live_alpha.py#L40-L127)
- [shadow_portfolio.py:109-167](file://quant/alpha_os/shadow_portfolio.py#L109-L167)
- [ws_collector_v3.py:166-202](file://quant/data/ws_collector_v3.py#L166-L202)

## 结论
AlphaOS通过清晰的四阶段流水线与SQLite数据总线，实现了从实时数据到Alpha信号再到影子组合验证的闭环。其模块化设计便于扩展新的数据源、特征与策略，配合WS采集器与配置中心，形成可观测、可回滚、可扩展的实盘前验证平台。

[本节为总结性内容，不直接分析具体文件]

## 附录：扩展指南

### 扩展新的数据源（示例：新增OKX OI）
- 在数据采集层新增fetch函数，解析OKX OI响应，映射为标准字段（ts, oi, oi_value）。
- 在save函数中使用INSERT OR REPLACE写入open_interest表，保持与现有字段一致。
- 在fetch_all中注册新数据源，并在run_cycle中复用已有流程。

参考路径：
- [数据采集函数定义:101-126](file://quant/alpha_os/live_data.py#L101-L126)
- [OI保存与校验:150-191](file://quant/alpha_os/live_data.py#L150-L191)
- [统一拉取入口:212-237](file://quant/alpha_os/live_data.py#L212-L237)

### 添加自定义特征计算（示例：波动率聚类）
- 继承Feature基类，实现compute方法，返回pd.Series。
- 在feature_registry中注册该特征，设置元数据（category、data_type、horizon等）。
- 在live_feature或独立计算管线中调用compute_all，输出特征矩阵。

参考路径：
- [Feature基类与内置特征:47-299](file://quant/features/feature_registry.py#L47-L299)
- [注册与批量计算:356-492](file://quant/features/feature_registry.py#L356-L492)

### 集成新的Alpha策略（示例：均值回归）
- 在live_alpha中新增策略类，实现get_signal逻辑（读取OI/价格，计算均值回归指标，设定阈值与持仓管理）。
- 在SYMBOLS与参数中注册新策略，或在run_cycle中按需切换策略。
- 如需与影子组合联动，确保信号格式与action字段一致。

参考路径：
- [Alpha引擎类与信号生成:29-141](file://quant/alpha_os/live_alpha.py#L29-L141)
- [信号保存与打印:160-183](file://quant/alpha_os/live_alpha.py#L160-L183)

### 实时监控与调试工具
- 使用run.py --status查看数据、特征、信号与影子组合状态。
- 使用各模块CLI（--live/--report）观察实时输出与历史快照。
- 结合SQLite查询表结构与最新记录，定位数据与信号问题。

参考路径：
- [状态展示](file://quant/alpha_os/run.py:107-126)
- [影子组合报告](file://quant/alpha_os/shadow_portfolio.py:280-306)

**章节来源**
- [feature_registry.py:47-299](file://quant/features/feature_registry.py#L47-L299)
- [feature_registry.py:356-492](file://quant/features/feature_registry.py#L356-L492)
- [live_alpha.py:29-141](file://quant/alpha_os/live_alpha.py#L29-L141)
- [shadow_portfolio.py:280-306](file://quant/alpha_os/shadow_portfolio.py#L280-L306)