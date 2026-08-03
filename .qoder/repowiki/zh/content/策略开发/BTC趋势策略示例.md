# BTC趋势策略示例

<cite>
**本文引用的文件**   
- [rules.py](file://quant/strategies/btc_trend/rules.py)
- [config.py](file://quant/strategies/btc_trend/config.py)
- [strategy.py](file://quant/strategies/btc_trend/strategy.py)
- [base.py](file://quant/strategies/base.py)
- [indicators.py](file://quant/strategies/indicators.py)
- [test_signal.py](file://quant/strategies/btc_trend/tests/test_signal.py)
- [engine.py](file://quant/backtest/engine.py)
- [btc_trend_v1_20260712_125138.json](file://quant/reports/validation/btc_trend_v1_20260712_125138.json)
- [btc_trend_v1_20260712_135028.json](file://quant/reports/validation/btc_trend_v1_20260712_135028.json)
- [genetic_btc_4h.csv](file://quant/research/genetic_btc_4h.csv)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能与适用环境](#性能与适用环境)
8. [回测与验证结果](#回测与验证结果)
9. [参数优化方法与工具](#参数优化方法与工具)
10. [故障排查指南](#故障排查指南)
11. [结论与扩展建议](#结论与扩展建议)

## 简介
本文件对BTC趋势策略的实现进行系统化、代码级解析，覆盖趋势识别算法、入场出场规则、风险控制机制，并详细说明：
- rules.py中的交易规则实现（均线交叉、趋势确认、过滤条件）
- config.py的参数配置体系（策略参数、风险管理参数、交易所参数组织方式）
- strategy.py如何封装策略接口与信号生成流程
- 回测引擎与止损止盈逻辑的集成点
- 历史回测表现与IC衰减特征
- 参数优化方法（网格搜索、遗传算法等）与实践指导
- 策略修改与扩展的最佳实践

## 项目结构
BTC趋势策略位于 strategies/btc_trend 子模块中，采用“策略+规则+配置”的分层设计：
- strategy.py：对外暴露策略接口（Signal/Lifecycle），负责预热、指标计算、信号构造
- rules.py：纯决策逻辑（入场/出场/止损跟踪），不持有状态
- config.py：集中管理策略参数（均线周期、ATR倍数、斜率过滤、出场模式、成交模型）
- base.py：策略基类与数据结构（Direction、Signal、EntryOrder、PositionUpdate）
- indicators.py：通用技术指标库（可选扩展）
- tests/test_signal.py：新旧逻辑一致性测试
- backtest/engine.py：标准化回测引擎（固定/移动止损、止盈、滑点与手续费建模）

```mermaid
graph TB
subgraph "策略层"
S["BTCTrendStrategy<br/>strategy.py"]
R["TrendRules<br/>rules.py"]
C["配置常量<br/>config.py"]
B["BaseStrategy/Signal<br/>base.py"]
end
subgraph "基础设施"
I["指标库<br/>indicators.py"]
E["回测引擎<br/>backtest/engine.py"]
end
T["一致性测试<br/>tests/test_signal.py"]
V["验证报告<br/>reports/validation/*.json"]
G["遗传优化结果<br/>research/genetic_btc_4h.csv"]
S --> R
S --> C
S --> B
R --> I
S --> E
T --> S
T --> R
V --> S
G --> S
```

图表来源
- [strategy.py:1-144](file://quant/strategies/btc_trend/strategy.py#L1-L144)
- [rules.py:1-225](file://quant/strategies/btc_trend/rules.py#L1-L225)
- [config.py:1-31](file://quant/strategies/btc_trend/config.py#L1-L31)
- [base.py:1-306](file://quant/strategies/base.py#L1-L306)
- [indicators.py:1-260](file://quant/strategies/indicators.py#L1-L260)
- [engine.py:1-200](file://quant/backtest/engine.py#L1-L200)
- [test_signal.py:1-223](file://quant/strategies/btc_trend/tests/test_signal.py#L1-L223)
- [btc_trend_v1_20260712_125138.json:1-216](file://quant/reports/validation/btc_trend_v1_20260712_125138.json#L1-L216)
- [btc_trend_v1_20260712_135028.json:1-216](file://quant/reports/validation/btc_trend_v1_20260712_135028.json#L1-L216)
- [genetic_btc_4h.csv:1-98](file://quant/research/genetic_btc_4h.csv#L1-L98)

章节来源
- [strategy.py:1-144](file://quant/strategies/btc_trend/strategy.py#L1-L144)
- [rules.py:1-225](file://quant/strategies/btc_trend/rules.py#L1-L225)
- [config.py:1-31](file://quant/strategies/btc_trend/config.py#L1-L31)
- [base.py:1-306](file://quant/strategies/base.py#L1-L306)
- [indicators.py:1-260](file://quant/strategies/indicators.py#L1-L260)
- [engine.py:1-200](file://quant/backtest/engine.py#L1-L200)
- [test_signal.py:1-223](file://quant/strategies/btc_trend/tests/test_signal.py#L1-L223)

## 核心组件
- BTCTrendStrategy（strategy.py）
  - 职责：输入OHLCV，输出Signal；委托rules.py完成指标与规则判断
  - 关键方法：generate()、generate_all()、warmup_bars()
  - 信号构造：根据check_entry()方向设置止损价，不设止盈（趋势策略）
- TrendRules（rules.py）
  - 职责：纯规则判断（入场/出场/止损跟踪），无状态
  - 指标预计算：MA20/MA100/MA200、ATR、MA100斜率
  - 入场规则：MA斜率>阈值 + 金叉/死叉 + 价格相对MA200位置
  - 出场规则：MA100反转出场；可选ATR跟踪止损
  - 止损更新：仅单向移动（多头上移、空头下移）
- BaseStrategy（base.py）
  - 定义Direction、Signal、EntryOrder、PositionUpdate
  - 提供旧接口（generate）与新生命周期接口（should_long/go_long/...）
- indicators.py
  - 封装常用技术指标（SMA/EMA/ATR/RSI/MACD等），供扩展使用
- engine.py（回测）
  - 支持固定止损、移动止损、止盈、滑点与手续费建模、ADX动量衰竭出场等

章节来源
- [strategy.py:1-144](file://quant/strategies/btc_trend/strategy.py#L1-L144)
- [rules.py:1-225](file://quant/strategies/btc_trend/rules.py#L1-L225)
- [base.py:1-306](file://quant/strategies/base.py#L1-L306)
- [indicators.py:1-260](file://quant/strategies/indicators.py#L1-L260)
- [engine.py:1-200](file://quant/backtest/engine.py#L1-L200)

## 架构总览
策略运行流程如下：
- 数据准备：OHLCV DataFrame
- 预热：warmup_bars()确保指标有效
- 指标计算：compute_indicators()一次性计算MA/ATR/斜率
- 规则判断：check_entry()决定方向；check_exit()决定是否出场；update_stop_loss()更新止损
- 信号构造：generate()返回Signal（含止损建议）
- 回测执行：SLTPEngine按信号驱动交易，应用止损/止盈/滑点/费用

```mermaid
sequenceDiagram
participant Data as "OHLCV数据"
participant Strat as "BTCTrendStrategy"
participant Rules as "TrendRules"
participant Engine as "SLTPEngine"
Data->>Strat : 传入OHLCV
Strat->>Strat : warmup_bars()
Strat->>Rules : compute_indicators(df)
Rules-->>Strat : 指标DataFrame
Strat->>Rules : get_state(idx)
Rules-->>Strat : IndicatorState
Strat->>Rules : check_entry(state)
alt 有入场信号
Rules-->>Strat : 方向(1/-1)
Strat->>Strat : 构造Signal(止损=price±ATR*mult)
Strat-->>Engine : Signal序列
Engine->>Engine : 执行交易/止损/止盈
else 无信号
Rules-->>Strat : None
Strat-->>Engine : 空信号
end
```

图表来源
- [strategy.py:67-144](file://quant/strategies/btc_trend/strategy.py#L67-L144)
- [rules.py:64-191](file://quant/strategies/btc_trend/rules.py#L64-L191)
- [engine.py:75-200](file://quant/backtest/engine.py#L75-L200)

## 详细组件分析

### 规则引擎（rules.py）
- 指标计算
  - MA20/MA100/MA200滚动均值
  - ATR(14)基于TR滚动均值
  - MA100斜率 = (当前值 - lookback前值)/lookback前值
- 入场规则
  - 斜率过滤：ma_slope > slope_min
  - 做多：MA20上穿MA100且价格>MA200
  - 做空：MA20下穿MA100且价格<MA200
- 出场规则
  - 基础：价格穿越MA100即出场
  - 可选：ATR跟踪止损（use_atr_trailing=True时启用）
- 止损更新
  - 多头：stop = price - ATR*mult，只上移
  - 空头：stop = price + ATR*mult，只下移

```mermaid
flowchart TD
Start(["进入check_entry"]) --> SlopeCheck["检查MA100斜率是否>阈值"]
SlopeCheck --> |否| NoSignal["返回None"]
SlopeCheck --> |是| CrossCheck{"是否发生金叉/死叉?"}
CrossCheck --> |否| NoSignal
CrossCheck --> |是| DailyMA{"价格相对MA200位置"}
DailyMA --> |做多条件满足| Long["返回1(做多)"]
DailyMA --> |做空条件满足| Short["返回-1(做空)"]
DailyMA --> |不满足| NoSignal
Long --> End(["结束"])
Short --> End
NoSignal --> End
```

图表来源
- [rules.py:127-158](file://quant/strategies/btc_trend/rules.py#L127-L158)

章节来源
- [rules.py:17-225](file://quant/strategies/btc_trend/rules.py#L17-L225)

### 策略封装（strategy.py）
- 初始化：从config.py导入默认参数，构建TrendRules实例
- generate_all：向量化批量生成信号（指标一次计算，逐bar判断）
- generate：单bar生成Signal，包含止损建议（不设止盈）
- warmup_bars：max(MA慢周期, MA日线周期)+斜率回看期

```mermaid
classDiagram
class BTCTrendStrategy {
+name() str
+warmup_bars() int
+generate(df) Signal
+generate_all(df) Series
-_rules : TrendRules
}
class TrendRules {
+compute_indicators(df) DataFrame
+get_state(df, indicators, idx) IndicatorState
+check_entry(state) int
+check_exit(state, position, entry_price, stop_loss) str
+update_stop_loss(state, position, current_stop, entry_price) float
}
class BaseStrategy {
<<abstract>>
+name() str
+generate(df) Signal
+generate_all(df) Series
+warmup_bars() int
}
BTCTrendStrategy --|> BaseStrategy
BTCTrendStrategy --> TrendRules : "组合"
```

图表来源
- [strategy.py:24-144](file://quant/strategies/btc_trend/strategy.py#L24-L144)
- [base.py:90-306](file://quant/strategies/base.py#L90-L306)

章节来源
- [strategy.py:1-144](file://quant/strategies/btc_trend/strategy.py#L1-L144)

### 配置系统（config.py）
- 均线参数：MA_FAST=20, MA_SLOW=100, DAILY_MA=200
- ATR止损：ATR_PERIOD=14, ATR_MULT=3.0
- 斜率过滤：SLOPE_LOOKBACK=10, SLOPE_MIN=0.0
- 出场模式：USE_ATR_TRAILING=False（匹配hardening.py原始行为）
- 成交模型：ENTRY_NEXT_BAR=True（避免未来函数）

章节来源
- [config.py:1-31](file://quant/strategies/btc_trend/config.py#L1-L31)

### 指标库（indicators.py）
- 提供SMA/EMA/WMA/DEMA/TEMA等均线
- ATR/NATR/TR波动率指标
- RSI/MACD/Stoch/CCI/Williams%R/MFI动量指标
- ADX/+DI/-DI/Aroon趋势指标
- OBV/AD/ADOSC成交量指标
- 布林带/Keltner通道
- 形态识别（Doji/Hammer/Engulfing）
- 工具函数：crossover/crossunder/highest/lowest/percentile

章节来源
- [indicators.py:1-260](file://quant/strategies/indicators.py#L1-L260)

### 一致性测试（tests/test_signal.py）
- 对比硬编码旧逻辑（来自hardening.py）与新策略输出
- 验证信号完全一致（入场/出场/止损跟踪）
- 用于回归测试与策略迁移保障

章节来源
- [test_signal.py:1-223](file://quant/strategies/btc_trend/tests/test_signal.py#L1-L223)

## 依赖关系分析
- 策略层依赖：
  - strategy.py → rules.py（规则）、config.py（参数）、base.py（基类）
  - rules.py → pandas/numpy（数据处理）
- 基础设施依赖：
  - indicators.py → talib（技术指标计算）
  - engine.py → scipy.stats（统计）、pandas/numpy（回测计算）
- 外部验证：
  - test_signal.py → strategy.py/rule.py（一致性校验）
  - reports/validation/*.json → 策略IC与衰减评估
  - research/genetic_btc_4h.csv → 遗传算法优化结果

```mermaid
graph LR
Strategy["strategy.py"] --> Rules["rules.py"]
Strategy --> Config["config.py"]
Strategy --> Base["base.py"]
Rules --> Indicators["indicators.py"]
Strategy --> Engine["backtest/engine.py"]
Test["tests/test_signal.py"] --> Strategy
Test --> Rules
Reports["reports/validation/*.json"] --> Strategy
Genetic["research/genetic_btc_4h.csv"] --> Strategy
```

图表来源
- [strategy.py:1-144](file://quant/strategies/btc_trend/strategy.py#L1-L144)
- [rules.py:1-225](file://quant/strategies/btc_trend/rules.py#L1-L225)
- [config.py:1-31](file://quant/strategies/btc_trend/config.py#L1-L31)
- [base.py:1-306](file://quant/strategies/base.py#L1-L306)
- [indicators.py:1-260](file://quant/strategies/indicators.py#L1-L260)
- [engine.py:1-200](file://quant/backtest/engine.py#L1-L200)
- [test_signal.py:1-223](file://quant/strategies/btc_trend/tests/test_signal.py#L1-L223)

章节来源
- [strategy.py:1-144](file://quant/strategies/btc_trend/strategy.py#L1-L144)
- [rules.py:1-225](file://quant/strategies/btc_trend/rules.py#L1-L225)
- [config.py:1-31](file://quant/strategies/btc_trend/config.py#L1-L31)
- [base.py:1-306](file://quant/strategies/base.py#L1-L306)
- [indicators.py:1-260](file://quant/strategies/indicators.py#L1-L260)
- [engine.py:1-200](file://quant/backtest/engine.py#L1-L200)
- [test_signal.py:1-223](file://quant/strategies/btc_trend/tests/test_signal.py#L1-L223)

## 性能与适用环境
- 性能特征
  - 指标计算一次性完成，逐bar规则判断，generate_all()比逐bar调用快约100x
  - 内存占用低，仅维护IndicatorState临时对象
- 适用市场环境
  - 趋势明确、波动适中的市场（MA斜率过滤+MA200位置过滤）
  - 震荡市易产生假突破，需结合更多过滤或降低仓位
- 风险特征
  - 入场依赖金叉/死叉，存在滞后性
  - 出场以MA100为主，ATR跟踪止损为可选增强
  - 止损基于ATR倍数，适应不同波动率环境

[本节为概念性说明，不直接分析具体文件]

## 回测与验证结果
- IC与衰减
  - 短期IC较低（1-6小时），中长期（12-24小时）显著为正
  - 衰减曲线显示IC随持有时间先升后降，峰值出现在约16小时附近
- 随机基线检验
  - 随机打散后IC置信区间包含0，p值不显著
- 总体决策
  - 当前版本未通过严格验证（pass=false, decision=REJECT），需进一步优化或增加过滤

章节来源
- [btc_trend_v1_20260712_125138.json:1-216](file://quant/reports/validation/btc_trend_v1_20260712_125138.json#L1-L216)
- [btc_trend_v1_20260712_135028.json:1-216](file://quant/reports/validation/btc_trend_v1_20260712_135028.json#L1-L216)

## 参数优化方法与工具
- 网格搜索
  - 在IS段内对均线周期、ATR倍数、斜率阈值进行网格扫描
  - 选择OOS段Sharpe最高或IC稳定的参数组
- 遗传算法
  - 基于genetic_btc_4h.csv记录IC、p值、样本数、表达式与代数
  - 可用于因子表达式演化与参数联合优化
- Walk-Forward优化
  - 滑动窗口IS→OOS，追踪参数稳定性与收益衰减
- 成本敏感性分析
  - 调整手续费与滑点倍数，观察策略鲁棒性

章节来源
- [genetic_btc_4h.csv:1-98](file://quant/research/genetic_btc_4h.csv#L1-L98)
- [engine.py:1-200](file://quant/backtest/engine.py#L1-L200)

## 故障排查指南
- 信号不一致
  - 使用tests/test_signal.py对比新旧逻辑，定位差异bar
- 指标NaN
  - 检查warmup_bars是否足够，确保MA/ATR计算窗口完整
- 止损触发异常
  - 检查ATR值是否为正，跟踪止损是否单调移动
- 回测收益为负
  - 调整ATR倍数、入场过滤、出场模式，进行成本敏感性分析

章节来源
- [test_signal.py:1-223](file://quant/strategies/btc_trend/tests/test_signal.py#L1-L223)
- [rules.py:193-225](file://quant/strategies/btc_trend/rules.py#L193-L225)
- [engine.py:1-200](file://quant/backtest/engine.py#L1-L200)

## 结论与扩展建议
- 结论
  - BTC趋势策略基于经典均线交叉与趋势过滤，逻辑清晰、可解释性强
  - 短期预测能力有限，中长期IC显著，适合趋势行情
  - 当前版本未通过严格验证，需进一步过滤与优化
- 扩展建议
  - 增加多时间框架确认（如日线趋势+4H入场）
  - 引入波动率过滤（如ATR百分位、布林带宽度）
  - 结合成交量/资金流指标（OBV、MFI）提升信号质量
  - 动态仓位管理（基于波动率或账户回撤）
  - 集成ADX/Chandelier Exit作为出场增强

[本节为总结性内容，不直接分析具体文件]