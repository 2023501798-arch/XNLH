# SLTP回测引擎

<cite>
**本文引用的文件**   
- [engine.py](file://quant/backtest/engine.py)
- [engine_old.py](file://quant/archive/engine_old.py)
- [portfolio_engine.py](file://quant/backtest/portfolio_engine.py)
- [test_backtest_fixes.py](file://quant/tests/test_backtest_fixes.py)
- [test_phase3.py](file://quant/strategies/btc_trend/tests/test_phase3.py)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能与一致性考量](#性能与一致性考量)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录：参数配置、使用示例与最佳实践](#附录参数配置使用示例与最佳实践)

## 简介
本技术文档围绕XNLH的SLTPEngine（止损止盈回测引擎）展开，系统性阐述其双轨匹配机制、滑点与费用模型、资金费率结算、双账本验证体系、Walk-Forward验证以及与实盘引擎的一致性设计。读者可据此理解引擎内部算法细节、正确配置参数并应用于策略研究与实盘对齐。

## 项目结构
- 核心实现位于 backtest 模块的 engine.py，提供标准化回测引擎与工具函数。
- archive 模块保留旧版 engine_old.py，便于对比演进差异。
- portfolio_engine.py 将 SLTPEngine 作为统计口径复用，用于组合回测。
- tests 与 strategies 下的测试用例覆盖行为验证、修复守护与 Walk-Forward 流程。

```mermaid
graph TB
subgraph "回测核心"
A["backtest/engine.py<br/>SLTPEngine"]
B["backtest/portfolio_engine.py<br/>组合回测(复用SLTP统计)"]
end
subgraph "历史版本"
C["archive/engine_old.py<br/>旧版引擎"]
end
subgraph "测试与示例"
D["tests/test_backtest_fixes.py<br/>修复守护测试"]
E["strategies/btc_trend/tests/test_phase3.py<br/>引擎行为验证"]
end
A --> B
A --> D
A --> E
C -. 对比 .-> A
```

图表来源
- [engine.py:1-120](file://quant/backtest/engine.py#L1-L120)
- [portfolio_engine.py:262-293](file://quant/backtest/portfolio_engine.py#L262-L293)
- [engine_old.py:1-53](file://quant/archive/engine_old.py#L1-L53)
- [test_backtest_fixes.py:1-56](file://quant/tests/test_backtest_fixes.py#L1-L56)
- [test_phase3.py:110-166](file://quant/strategies/btc_trend/tests/test_phase3.py#L110-L166)

章节来源
- [engine.py:1-120](file://quant/backtest/engine.py#L1-L120)
- [engine_old.py:1-53](file://quant/archive/engine_old.py#L1-L53)
- [portfolio_engine.py:262-293](file://quant/backtest/portfolio_engine.py#L262-L293)
- [test_backtest_fixes.py:1-56](file://quant/tests/test_backtest_fixes.py#L1-L56)
- [test_phase3.py:110-166](file://quant/strategies/btc_trend/tests/test_phase3.py#L110-L166)

## 核心组件
- SLTPEngine：标准化回测引擎，支持固定止损、移动止损、Chandelier Exit、ADX动量衰竭出场、止盈、超时平仓、信号出场门控、杠杆与仓位权重、滑点与分腿费率、资金费率结算、双账本对账与统计指标计算。
- Walk-Forward：内置滚动窗口验证，含因果性探针，确保信号无未来数据泄露。
- 组合回测：PortfolioBacktestEngine 复用 SLTPEngine 的统计口径，统一绩效度量。

章节来源
- [engine.py:20-74](file://quant/backtest/engine.py#L20-L74)
- [engine.py:75-116](file://quant/backtest/engine.py#L75-L116)
- [engine.py:862-960](file://quant/backtest/engine.py#L862-L960)
- [portfolio_engine.py:262-293](file://quant/backtest/portfolio_engine.py#L262-L293)

## 架构总览
SLTPEngine 的核心运行流程如下：
- 输入：OHLCV DataFrame、信号序列（-1/0/1）、可选动态止损价或列、可选动态仓位权重、ATR/ADX 等指标。
- 逐Bar处理：入场逻辑、持仓中更新追踪止损/Chandelier/ADX、止损优先于止盈、同Bar内SL-first、超时与信号出场门控。
- 成本与费用：入场滑点、出场滑点、Taker/Maker分腿费率、资金费率按结算点累计。
- 权益曲线：账本A（逐Bar盯市）与账本B（交易清算重建）独立构建，在flat bar上收敛；输出统计指标与双账本偏差。
- 输出：统计字典、交易明细列表、权益曲线Series。

```mermaid
sequenceDiagram
participant U as "调用方"
participant E as "SLTPEngine.run()"
participant M as "市场数据(OHLCV)"
participant S as "信号序列"
participant I as "指标(ATR/ADX)"
participant L as "双账本(A/B)"
participant R as "结果(统计/交易/权益)"
U->>E : 传入(df, signal, sl_prices/pos_weights, atr, adx)
E->>M : 读取open/high/low/close
E->>S : 读取上一根bar信号
E->>I : 读取ATR/ADX(可选)
loop 逐Bar
E->>E : 入场/出场判定(SL/TP/Chandelier/ADX/超时/信号门控)
E->>E : 计算滑点与费用(Taker/Maker/资金费率)
E->>L : 更新账本A(盯市)与账本B(清算)
end
E->>L : 双账本收敛校验(flat bar)
E-->>R : 返回stats_dict, trades, equity
```

图表来源
- [engine.py:75-116](file://quant/backtest/engine.py#L75-L116)
- [engine.py:118-429](file://quant/backtest/engine.py#L118-L429)
- [engine.py:445-511](file://quant/backtest/engine.py#L445-L511)

章节来源
- [engine.py:75-116](file://quant/backtest/engine.py#L75-L116)
- [engine.py:118-429](file://quant/backtest/engine.py#L118-L429)
- [engine.py:445-511](file://quant/backtest/engine.py#L445-L511)

## 详细组件分析

### 止损止盈双轨匹配机制
- 固定止损：入场时基于固定比例设置初始止损，价格触及即触发。
- 移动止损：基于前一根bar的高/低更新峰值，止损单向移动，避免回撤过早出场。
- Chandelier Exit：以ATR为波动基准，结合周期内极值（最高/最低）计算动态跟踪止损，仅向有利方向移动。
- ADX动量衰竭出场：当ADX连续下降N根且曾高于阈值（如25），视为趋势动能衰竭，主动平仓获利了结。
- 止损优先：SL-first逻辑确保任何时刻止损优先于止盈与其他出场条件。
- 同Bar出场：入场Bar内若立即触发SL/TP，按真实成交价与滑点处理，记录为“same_bar”类型。

```mermaid
flowchart TD
Start(["进入Bar"]) --> CheckPos{"是否持仓?"}
CheckPos --> |是| UpdateTrail["更新移动止损(峰值)"]
UpdateTrail --> Chandelier["Chandelier Exit(ATR+极值)"]
Chandelier --> ADXCheck["ADX连续下降检测"]
ADXCheck --> SLCheck{"止损触发?"}
SLCheck --> |是| SLExit["止损出场(含Gap惩罚)"]
SLCheck --> |否| TPCheck{"止盈触发?"}
TPCheck --> |是| TPExit["止盈出场(考虑跳空)"]
TPCheck --> |否| TimeoutCheck{"超时?"}
TimeoutCheck --> |是| TimeoutExit["超时出场"]
TimeoutCheck --> |否| SignalGate{"信号出场门控"}
SignalGate --> |是| SignalExit["信号出场/反转"]
SignalGate --> |否| NextBar["下一Bar"]
CheckPos --> |否| EntryPhase["入场阶段"]
EntryPhase --> SameBarSL["同Bar SL检查"]
SameBarSL --> SameBarTP["同Bar TP检查"]
SameBarTP --> NextBar
```

图表来源
- [engine.py:118-429](file://quant/backtest/engine.py#L118-L429)

章节来源
- [engine.py:118-429](file://quant/backtest/engine.py#L118-L429)

### 滑点模拟与费用计算逻辑
- 入场滑点：按开仓方向在开盘价基础上加/减单边滑点。
- 出场滑点：止盈挂单按Maker费率，其余出场（市价/止损/超时/信号）按Taker费率；止损出场额外放大滑点倍数（stop_slippage_mult）。
- 分腿费率：fee_taker与fee_maker分别对应不同出场类型；未显式指定时退化为统一fee以保持向后兼容。
- 资金费率：每根Bar根据时间区间统计结算点个数（UTC 00/08/16），保守假设每个结算点都付出绝对值rate，多空头寸一视同仁。
- 成本事件：入场与出场Bar分别记录手续费与名义仓位规模，供盯市账本A使用。

```mermaid
classDiagram
class SLTPEngine {
+fixed_sl : float
+trailing_sl : float
+take_profit : float
+pos_size : float
+fee_taker : float
+fee_maker : float
+slippage : float
+funding_rate_per_8h : float
+stop_slippage_mult : float
+bars_per_year : int
+leverage : float
+run(df, signal, ...)
-_exit_fee(exit_type) float
-_funding_count(ts) int
-_make_trade_dict(...) dict
}
```

图表来源
- [engine.py:20-74](file://quant/backtest/engine.py#L20-L74)
- [engine.py:671-718](file://quant/backtest/engine.py#L671-L718)

章节来源
- [engine.py:40-74](file://quant/backtest/engine.py#L40-L74)
- [engine.py:671-718](file://quant/backtest/engine.py#L671-L718)
- [test_backtest_fixes.py:78-96](file://quant/tests/test_backtest_fixes.py#L78-L96)

### 双账本验证系统（Mark-to-Market vs 交易清算）
- 账本A（盯市）：逐Bar按收盘价计算浮盈亏，入场Bar用entry→close桥接，出场Bar用close[-1]→exit_price桥接，扣除手续费与资金费率。
- 账本B（清算）：基于交易明细重建权益曲线，每次出场应用capital_return复利。
- 收敛检验：在无持仓（flat）Bar上两条路径必须收敛；持仓中允许差异（浮亏体现于A，尚未结算于B）。
- 输出discrepancy：flat Bar上的最大相对偏差，用于审计与回归守护。

```mermaid
flowchart TD
A["账本A: 逐Bar盯市"] --> FlatCheck{"Flat Bar?"}
B["账本B: 交易清算重建"] --> FlatCheck
FlatCheck --> |是| Compare["比较A与B相对偏差"]
FlatCheck --> |否| AllowDiff["允许差异(浮亏vs未结算)"]
Compare --> Output["输出discrepancy"]
```

图表来源
- [engine.py:445-511](file://quant/backtest/engine.py#L445-L511)
- [engine.py:801-827](file://quant/backtest/engine.py#L801-L827)

章节来源
- [engine.py:445-511](file://quant/backtest/engine.py#L445-L511)
- [engine.py:801-827](file://quant/backtest/engine.py#L801-L827)
- [test_backtest_fixes.py:191-214](file://quant/tests/test_backtest_fixes.py#L191-L214)

### 与实盘引擎的一致性设计
- 执行延迟语义：信号在bar i收盘生成，入场在bar i+1开盘成交；趋势出场延迟1-bar（engine读signal[i-1]），符合真实交易执行时序。
- 时间单位对齐：max_hold_hours优先于bar单位max_hold，消除回测与实盘的单位错配。
- 因果性保障：Walk-Forward内置check_signal_causality探针，防止信号函数引入未来数据。
- 统计口径统一：组合回测复用SLTPEngine的统计方法，保证绩效度量一致。

章节来源
- [test_phase3.py:110-166](file://quant/strategies/btc_trend/tests/test_phase3.py#L110-L166)
- [engine.py:862-960](file://quant/backtest/engine.py#L862-L960)
- [portfolio_engine.py:262-293](file://quant/backtest/portfolio_engine.py#L262-L293)

### Walk-Forward验证的实现方法
- 滑动窗口：IS（样本内）与OOS（样本外）窗口大小与步长可配置。
- 因果性探针：对尾部数据进行篡改，若前部信号变化则判定存在前视偏差。
- 连续复利：拼接各OOS窗口的真实收益率序列，计算全局物理复利统计（总回报、年化、MDD、Sharpe）。
- 输出：每个窗口统计字典与全局统计字典，便于稳健性评估。

```mermaid
flowchart TD
WFStart["开始Walk-Forward"] --> Slice["切分IS/OOS窗口"]
Slice --> SignalGen["生成信号(含lookback上下文)"]
SignalGen --> RunBT["SLTPEngine.run()"]
RunBT --> OOSStats["收集OOS统计"]
OOSStats --> Concat["拼接OOS收益率序列"]
Concat --> GlobalStats["计算全局连续复利统计"]
GlobalStats --> WFEnd["结束"]
```

图表来源
- [engine.py:862-960](file://quant/backtest/engine.py#L862-L960)

章节来源
- [engine.py:862-960](file://quant/backtest/engine.py#L862-L960)

## 依赖关系分析
- SLTPEngine依赖pandas/numpy/scipy进行数据处理与统计。
- PortfolioBacktestEngine复用SLTPEngine的统计口径，统一绩效度量。
- 测试用例覆盖修复项（B0-1/B0-2/B0-3/B4-1/B5-3/B6-1等），确保回归不破坏既有行为。

```mermaid
graph TB
SLTP["SLTPEngine(engine.py)"] --> PANDAS["pandas"]
SLTP --> NUMPY["numpy"]
SLTP --> SCIPY["scipy"]
PORT["PortfolioBacktestEngine(portfolio_engine.py)"] --> SLTP
TESTS["tests/test_backtest_fixes.py"] --> SLTP
TESTS --> PORT
```

图表来源
- [engine.py:1-18](file://quant/backtest/engine.py#L1-L18)
- [portfolio_engine.py:262-293](file://quant/backtest/portfolio_engine.py#L262-L293)
- [test_backtest_fixes.py:1-56](file://quant/tests/test_backtest_fixes.py#L1-L56)

章节来源
- [engine.py:1-18](file://quant/backtest/engine.py#L1-L18)
- [portfolio_engine.py:262-293](file://quant/backtest/portfolio_engine.py#L262-L293)
- [test_backtest_fixes.py:1-56](file://quant/tests/test_backtest_fixes.py#L1-L56)

## 性能与一致性考量
- 逐Bar复杂度：O(n)，n为Bar数量；内存占用与交易数线性相关。
- 滑点与费用：止损出场滑点放大倍数影响极端行情下的收益估计，需合理设置。
- 资金费率：保守假设每个结算点都付出，避免高估收益。
- 双账本收敛：discrepancy应接近0，过大表明实现不一致或边界处理问题。
- 统计口径：Capital Return与Price Net Expectancy区分账户层与价格层期望，便于归因。

[本节为通用指导，无需特定文件引用]

## 故障排查指南
- 双账本偏差过大：检查入场/出场价格、滑点与费用是否正确计入，确认flat bar收敛逻辑。
- 资金费率异常：核对_funding_count的时间边界与结算点计数。
- 止损滑点未生效：确认stop_slippage_mult与出场类型（止损/市价）是否匹配。
- Walk-Forward前视嫌疑：使用check_signal_causality探针定位信号函数中的未来数据使用。
- 超时平仓未按预期：检查max_hold_hours与bar_hours换算是否正确。

章节来源
- [engine.py:801-827](file://quant/backtest/engine.py#L801-L827)
- [engine.py:671-686](file://quant/backtest/engine.py#L671-L686)
- [test_backtest_fixes.py:182-185](file://quant/tests/test_backtest_fixes.py#L182-L185)
- [engine.py:833-860](file://quant/backtest/engine.py#L833-L860)

## 结论
SLTPEngine通过严谨的双轨匹配机制、真实的滑点与费用模型、资金费率结算以及双账本验证体系，提供了与实盘一致的标准化回测能力。Walk-Forward与因果性探针进一步保障了策略研究的稳健性与可靠性。建议在实际使用中严格配置参数并通过测试守护确保回归安全。

[本节为总结，无需特定文件引用]

## 附录：参数配置、使用示例与最佳实践

### 关键参数说明
- fixed_sl：固定止损比例（如0.04=4%）
- trailing_sl：移动止损比例（如0.02=2%）
- take_profit：止盈比例（如0.08=8%）
- pos_size：基础仓位比例（如0.40=40%）
- fee_taker/fee_maker：Taker/Maker分腿费率（未指定时退化为统一fee）
- slippage：滑点（入场/出场单边）
- stop_slippage_mult：止损出场滑点放大倍数（如3.0）
- funding_rate_per_8h：资金费率（每8小时结算点）
- max_hold_hours/bar_hours：最大持仓时间（小时）与Bar时长（小时）
- bars_per_year：年Bar数（自动推导或手动设置）
- leverage：杠杆倍数
- chandelier_period/chandelier_mult：Chandelier Exit周期与ATR倍数
- adx_decline_bars/adx_exit_threshold：ADX连续下降N根出场阈值

章节来源
- [engine.py:35-74](file://quant/backtest/engine.py#L35-L74)
- [engine.py:671-718](file://quant/backtest/engine.py#L671-L718)

### 使用示例
- 基础用法：加载OHLCV数据，生成信号（如双均线交叉），实例化SLTPEngine并调用run()获取统计、交易与权益曲线。
- 生命周期接口：通过run_strategy/run_lifecycle接入策略对象，自动生成信号与动态止损。
- Walk-Forward：使用walk_forward函数进行滚动窗口验证，输出窗口统计与全局连续复利。

章节来源
- [engine.py:1058-1094](file://quant/backtest/engine.py#L1058-L1094)
- [engine.py:513-606](file://quant/backtest/engine.py#L513-L606)
- [engine.py:862-960](file://quant/backtest/engine.py#L862-L960)

### 最佳实践
- 参数校准：基于历史数据扫描固定止损、移动止损、止盈比例，关注夏普、MDD与交易次数平衡。
- 滑点与费用：设置合理的slippage与分腿费率，止损滑点放大倍数需反映极端行情流动性。
- 资金费率：保守假设每个结算点都付出，避免高估收益。
- 双账本审计：监控discrepancy，确保实现一致性。
- Walk-Forward：使用因果性探针验证信号函数，避免前视偏差。
- 实盘对齐：确保时间单位、执行延迟与统计口径与实盘一致。

章节来源
- [test_backtest_fixes.py:62-96](file://quant/tests/test_backtest_fixes.py#L62-L96)
- [engine.py:833-860](file://quant/backtest/engine.py#L833-L860)
- [portfolio_engine.py:262-293](file://quant/backtest/portfolio_engine.py#L262-L293)