# Alpha层数据模型

<cite>
**本文引用的文件**   
- [models.py](file://quant/trading/models.py)
- [alpha_engine.py](file://quant/trading/alpha_engine.py)
- [signal_builder.py](file://quant/trading/signal_builder.py)
- [engine.py](file://quant/trading/engine.py)
- [portfolio.py](file://quant/trading/portfolio.py)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能考虑](#性能考虑)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)

## 简介
本文件聚焦于XNLH量化交易系统的Alpha层数据模型，重点说明AlphaSignal类的字段定义、在Alpha引擎中的作用、从因子计算结果到交易信号的转换流程，以及to_dict()方法的序列化格式。同时涵盖信号评分机制、置信度计算方法与信号过滤规则等实现细节，帮助读者快速理解并正确使用Alpha信号。

## 项目结构
Alpha层数据模型位于交易模块的模型定义中，并由Alpha引擎生成信号，随后进入投资组合与风控等下游环节。关键文件如下：
- trading/models.py：定义AlphaSignal及方向枚举等核心数据结构
- trading/alpha_engine.py：基于OIV变化率因子生成AlphaSignal
- trading/signal_builder.py：统一的6小时OIV信号构建函数（回测与实盘同源）
- trading/engine.py：交易主循环，串联Alpha→组合→风控→执行
- trading/portfolio.py：将AlphaSignal转换为带权重的PortfolioTarget

```mermaid
graph TB
A["trading/models.py<br/>AlphaSignal/Direction"] --> B["trading/alpha_engine.py<br/>AlphaEngine.generate_signals"]
B --> C["trading/signal_builder.py<br/>build_signal()"]
B --> D["trading/engine.py<br/>TradingEngine.run_cycle"]
D --> E["trading/portfolio.py<br/>PortfolioManager.allocate"]
```

图表来源
- [models.py:49-68](file://quant/trading/models.py#L49-L68)
- [alpha_engine.py:19-126](file://quant/trading/alpha_engine.py#L19-L126)
- [signal_builder.py:1-64](file://quant/trading/signal_builder.py#L1-L64)
- [engine.py:579-700](file://quant/trading/engine.py#L579-L700)
- [portfolio.py:30-58](file://quant/trading/portfolio.py#L30-L58)

章节来源
- [models.py:49-68](file://quant/trading/models.py#L49-L68)
- [alpha_engine.py:19-126](file://quant/trading/alpha_engine.py#L19-L126)
- [signal_builder.py:1-64](file://quant/trading/signal_builder.py#L1-L64)
- [engine.py:579-700](file://quant/trading/engine.py#L579-L700)
- [portfolio.py:30-58](file://quant/trading/portfolio.py#L30-L58)

## 核心组件
- AlphaSignal：Alpha层的标准输出对象，不包含头寸或资金信息，仅承载信号元数据与评分。
- Direction：方向枚举（做多、做空、空仓）。
- PortfolioTarget：由AlphaSignal派生出的目标头寸权重对象。
- TradeIntent：风控审批后的可执行交易意图。

AlphaSignal字段定义与职责
- symbol：交易标的（字符串）
- direction：方向（Direction枚举）
- score：因子值（浮点数），用于排序与权重分配
- confidence：置信度（0-1），反映信号可靠性
- reason：人类可读原因（字符串），便于监控与审计
- alpha_name：生成该信号的Alpha名称（字符串）
- timestamp：信号生成时间戳（UTC）

to_dict()序列化格式
- 返回字典包含上述所有字段，timestamp以ISO字符串形式输出，direction以枚举名输出。

章节来源
- [models.py:49-68](file://quant/trading/models.py#L49-L68)
- [models.py:75-84](file://quant/trading/models.py#L75-L84)

## 架构总览
Alpha层数据模型在整个交易系统中的位置与流转如下：
- AlphaEngine读取OHLCV与OI数据，调用build_signal进行6小时滚动分位数计算，得到信号值与当前变化率
- 根据信号值映射为Direction（LONG/SHORT/FLAT），并通过去重检查避免同一周期重复开仓
- 生成AlphaSignal后，TradingEngine负责日志记录、信号分发、反手处理与平仓逻辑
- PortfolioManager将AlphaSignal转换为PortfolioTarget，按IC或固定权重分配仓位权重
- RiskController对目标头寸进行风控审批，最终进入订单管理与执行

```mermaid
sequenceDiagram
participant AE as "AlphaEngine"
participant SB as "signal_builder.build_signal"
participant TE as "TradingEngine"
participant PM as "PortfolioManager"
participant RC as "RiskController"
AE->>SB : 计算6h OIV变化率与信号
SB-->>AE : 返回d6 DataFrame(含signal/chg/ph/pl)
AE->>AE : 去重检查(同周期不开仓)
AE-->>TE : 生成AlphaSignal(symbol,direction,score,confidence,reason,alpha_name,timestamp)
TE->>PM : allocate(signals)
PM-->>TE : PortfolioTargets(weight,score,confidence,alpha_name)
TE->>RC : approve(targets,...)
RC-->>TE : TradeIntent(含SL/TP/Trailing/Timeout)
```

图表来源
- [alpha_engine.py:38-126](file://quant/trading/alpha_engine.py#L38-L126)
- [signal_builder.py:1-64](file://quant/trading/signal_builder.py#L1-L64)
- [engine.py:622-700](file://quant/trading/engine.py#L622-L700)
- [portfolio.py:30-58](file://quant/trading/portfolio.py#L30-L58)

## 详细组件分析

### AlphaSignal类与字段语义
- symbol：唯一标识交易标的，用于后续匹配持仓与价格
- direction：由信号值映射而来，LONG=1，SHORT=-1，FLAT=0
- score：因子值，通常取绝对值作为强度指标（如OIV变化率的绝对值）
- confidence：置信度，当前实现为固定值0.8，未来可扩展为基于IC、分位数的动态计算
- reason：人类可读原因，例如“OIV_CHG=+x%”
- alpha_name：Alpha名称，如“oiv_chg_6h”，便于追踪与归因
- timestamp：信号生成时刻（非bar标签），UTC时间

```mermaid
classDiagram
class AlphaSignal {
+string symbol
+Direction direction
+float score
+float confidence
+string reason
+string alpha_name
+datetime timestamp
+to_dict() dict
}
class Direction {
<<enum>>
LONG
SHORT
FLAT
}
AlphaSignal --> Direction : "使用"
```

图表来源
- [models.py:49-68](file://quant/trading/models.py#L49-L68)

章节来源
- [models.py:49-68](file://quant/trading/models.py#L49-L68)

### AlphaEngine：从因子到信号
- 数据准备：读取1小时OHLCV与OI数据，限制lookback窗口
- 信号计算：调用build_signal进行6小时重采样与分位数阈值判断，得到signal列（1/-1/0）与chg列（OIV变化率）
- 方向映射：根据signal列映射为Direction
- 去重保护：查询交易数据库，若当前6小时周期已开仓则抑制新信号；二级保护last_signal_hour_per_symbol防止崩溃重启补仓
- 构造AlphaSignal：score=abs(chg)，confidence=0.8，reason=f“OIV_CHG={chg:+.2%}”，alpha_name=“oiv_chg_6h”，timestamp=当前UTC时间

```mermaid
flowchart TD
Start(["开始"]) --> Load["加载OHLCV与OI数据"]
Load --> Build["调用build_signal计算6h信号"]
Build --> CheckEmpty{"d6为空?"}
CheckEmpty --> |是| ReturnNone["返回None"]
CheckEmpty --> |否| FilterBar["剔除未闭合的当前6h Bar"]
FilterBar --> ReadSig["读取最新row.signal与chg"]
ReadSig --> MapDir{"signal==1/-1/0?"}
MapDir --> |1| Long["direction=LONG"]
MapDir --> |-1| Short["direction=SHORT"]
MapDir --> |0| Flat["direction=FLAT"]
Long --> Dedup["去重检查(同周期是否已开仓)"]
Short --> Dedup
Flat --> Dedup
Dedup --> |通过| MakeSignal["构造AlphaSignal"]
Dedup --> |拒绝| ReturnNone
MakeSignal --> End(["结束"])
```

图表来源
- [alpha_engine.py:38-126](file://quant/trading/alpha_engine.py#L38-L126)
- [signal_builder.py:1-64](file://quant/trading/signal_builder.py#L1-L64)

章节来源
- [alpha_engine.py:38-126](file://quant/trading/alpha_engine.py#L38-L126)
- [signal_builder.py:1-64](file://quant/trading/signal_builder.py#L1-L64)

### signal_builder：6小时OIV信号构建
- 数据对齐：统一时间戳格式，去重（保留较大值），确保确定性
- 重采样：按6小时聚合OHLCV与OI，计算chg=OI变化率
- 退化检测：当ph==pl或存在NaN时强制FLAT，避免数据停滞导致的虚假信号
- 阈值判定：基于滚动分位数（lookback=24，threshold=20）判断上下边界，分别赋值为1/-1/0

```mermaid
flowchart TD
S(["输入ohlcv_raw, oi_raw"]) --> Clean["清洗与去重"]
Clean --> Resample["6h重采样(OHLCV与OI)"]
Resample --> Join["精确内连接(时间对齐)"]
Join --> Chg["计算chg=OI变化率"]
Chg --> Quantile["滚动分位数ph/pl"]
Quantile --> Degenerate{"ph==pl或NaN?"}
Degenerate --> |是| ForceFlat["强制FLAT"]
Degenerate --> |否| Threshold{"chg>=ph or chg<=pl?"}
Threshold --> |上界| Up["signal=1"]
Threshold --> |下界| Down["signal=-1"]
Threshold --> |中间| Keep["signal=0"]
Up --> Out["输出d6(含signal,chg,ph,pl)"]
Down --> Out
Keep --> Out
ForceFlat --> Out
```

图表来源
- [signal_builder.py:1-64](file://quant/trading/signal_builder.py#L1-L64)

章节来源
- [signal_builder.py:1-64](file://quant/trading/signal_builder.py#L1-L64)

### TradingEngine：信号分发与生命周期管理
- 信号生成：调用AlphaEngine.generate_signals获取原始信号列表
- 去重保存：为非FLAT信号保存per-symbol last_signal_hour，防止重启重复处理
- 日志与告警：记录信号、发送Telegram告警、写入事件日志
- 反手与平仓：若持有反向头寸，先原子平仓再开新仓；FLAT信号触发平仓
- 组合与风控：将AlphaSignal转为PortfolioTarget，交由RiskController审批

```mermaid
sequenceDiagram
participant TE as "TradingEngine"
participant AE as "AlphaEngine"
participant DB as "交易数据库"
participant PM as "PortfolioManager"
participant RC as "RiskController"
TE->>AE : generate_signals(symbols)
AE-->>TE : raw_signals[]
TE->>DB : 保存last_signal_hour_(symbol)
TE->>TE : 日志/告警/事件记录
TE->>TE : 反手处理(先平后开)
TE->>PM : allocate(signals)
PM-->>TE : targets[]
TE->>RC : approve(targets,...)
RC-->>TE : intents[]
```

图表来源
- [engine.py:622-700](file://quant/trading/engine.py#L622-L700)
- [engine.py:747-780](file://quant/trading/engine.py#L747-L780)

章节来源
- [engine.py:622-700](file://quant/trading/engine.py#L622-L700)
- [engine.py:747-780](file://quant/trading/engine.py#L747-L780)

### PortfolioManager：从AlphaSignal到权重分配
- 输入：AlphaSignal列表
- 权重策略：支持固定权重（FIXED_IC）或动态IC权重（基于历史相关性）
- 输出：PortfolioTarget列表，携带symbol、direction、weight、score、confidence、alpha_name

```mermaid
flowchart TD
In["AlphaSignals[]"] --> Strategy{"是否注入FIXED_IC?"}
Strategy --> |是| Fixed["使用固定权重"]
Strategy --> |否| Dynamic["计算动态IC权重"]
Fixed --> Targets["生成PortfolioTargets"]
Dynamic --> Targets
Targets --> Out["返回targets[]"]
```

图表来源
- [portfolio.py:30-58](file://quant/trading/portfolio.py#L30-L58)
- [portfolio.py:60-103](file://quant/trading/portfolio.py#L60-L103)

章节来源
- [portfolio.py:30-58](file://quant/trading/portfolio.py#L30-L58)
- [portfolio.py:60-103](file://quant/trading/portfolio.py#L60-L103)

## 依赖关系分析
- AlphaSignal依赖Direction枚举，提供方向语义
- AlphaEngine依赖signal_builder.build_signal进行信号计算，依赖数据库进行去重检查
- TradingEngine依赖AlphaEngine、PortfolioManager、RiskController、OrderManager、ExchangeAdapter、Monitor等
- PortfolioManager依赖数据库计算动态IC权重

```mermaid
graph TB
M["models.py<br/>AlphaSignal/Direction"] --> AE["alpha_engine.py<br/>AlphaEngine"]
SB["signal_builder.py<br/>build_signal"] --> AE
AE --> TE["engine.py<br/>TradingEngine"]
TE --> PM["portfolio.py<br/>PortfolioManager"]
TE --> RC["risk.py<br/>RiskController"]
TE --> OM["order_manager.py<br/>OrderManager"]
TE --> EX["exchange.py<br/>ExchangeAdapter"]
```

图表来源
- [models.py:49-68](file://quant/trading/models.py#L49-L68)
- [alpha_engine.py:19-126](file://quant/trading/alpha_engine.py#L19-L126)
- [signal_builder.py:1-64](file://quant/trading/signal_builder.py#L1-L64)
- [engine.py:33-120](file://quant/trading/engine.py#L33-L120)
- [portfolio.py:30-58](file://quant/trading/portfolio.py#L30-L58)

章节来源
- [models.py:49-68](file://quant/trading/models.py#L49-L68)
- [alpha_engine.py:19-126](file://quant/trading/alpha_engine.py#L19-L126)
- [signal_builder.py:1-64](file://quant/trading/signal_builder.py#L1-L64)
- [engine.py:33-120](file://quant/trading/engine.py#L33-L120)
- [portfolio.py:30-58](file://quant/trading/portfolio.py#L30-L58)

## 性能考虑
- 数据去重与时间对齐：signal_builder中对重复索引进行确定性去重，避免resample不确定性
- 退化检测：当分位数无区分度时强制FLAT，减少无效信号计算与误判
- 数据库访问：AlphaEngine在去重检查时访问交易数据库，需保证连接稳定与事务安全
- 批量处理：TradingEngine在单周期内批量处理信号，减少IO与状态切换开销

[本节为通用指导，不直接分析具体文件]

## 故障排查指南
- 信号未生成：检查OHLCV与OI数据是否为空，确认lookback窗口足够
- 重复开仓：检查数据库中的trades表与shadow_state.last_signal_hour_(symbol)是否正确记录
- 信号被抑制：确认当前6小时周期是否已有开仓记录，或是否存在全局last_signal_hour兼容键
- 数据库异常：若DB故障，AlphaEngine会fail-closed抑制信号，需恢复连接后重试

章节来源
- [alpha_engine.py:73-115](file://quant/trading/alpha_engine.py#L73-L115)
- [engine.py:622-700](file://quant/trading/engine.py#L622-L700)

## 结论
AlphaSignal作为Alpha层的核心数据模型，承载了交易信号的关键元数据与评分信息。通过AlphaEngine与signal_builder的协同，系统实现了从因子计算到标准化信号的可靠转换，并在TradingEngine中进行生命周期管理与下游分发。to_dict()方法提供了标准化的序列化格式，便于监控、审计与持久化。未来可在confidence的动态计算、多因子组合与更精细的信号过滤方面进一步优化。