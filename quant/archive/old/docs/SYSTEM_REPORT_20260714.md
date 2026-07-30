# XNLH 系统全景报告

> 最后更新: 2026-07-14

---

## 一、系统定位

**Alpha Research Platform** — 持续发现、验证、维护 Alpha 的量化研究平台

- 资金: 470 USDT
- 交易所: OKX
- 标的: 加密货币 (BTC/ETH/SOL/HYPE/ZEC) + 美股代币 (MU/SNDK/SOXL/SPCX/SKHYNIX/XAU)

---

## 二、数据资产

| 数据库 | 大小 | 内容 | 频率 | 时间跨度 |
|--------|------|------|------|----------|
| `binance_metrics.db` | **279MB** | OI、大户多空比、Taker买卖比 | 5min | BTC/ETH 4.5年, 11币种 |
| `features.db` | **228MB** | 预计算特征 (50+列) | 1H | BTC/ETH 56k小时 |
| `clean_data.db` | 20MB | OHLCV K线 | 1H | 17标的 |
| `orderbook*.db` | 4x330MB | 盘口快照 | 10s | 5天 (实时采集) |
| `funding_binance.db` | 2MB | 资金费率 | 8H | BTC/ETH/SOL 6.5年 |
| `fng.db` | 0.1MB | 恐贪指数 | 日线 | 5.5年 |
| `alpha_registry.db` | 0.1MB | Alpha注册表 | - | 185个alpha |

**数据路径:** `D:/XNLH/data/`

---

## 三、模块清单

### 3.1 数据层 `quant/data/` — 20文件, 3190行

| 文件 | 功能 | 使用方式 |
|------|------|----------|
| `fetch_binance_metrics.py` | 从Binance S3下载OI+多空比 | `python fetch_binance_metrics.py` |
| `fetch_binance_klines.py` | 从Binance S3下载OHLCV | `python fetch_binance_klines.py` |
| `fetch_funding_long.py` | 从OKX下载资金费率 | `python fetch_funding_long.py` |
| `fetch_binance_aggtrades.py` | 从Binance S3下载逐笔成交 | `python fetch_binance_aggtrades.py` |
| `query.py` | 统一数据查询接口 | `from data.query import load` |
| `registry.py` | 数据注册表 | 数据血缘管理 |
| `sync_orderbook.py` | 服务器盘口同步到本地 | `python sync_orderbook.py` |
| `ws_collector_v3.py` | WebSocket实时采集 | 服务器运行 |

### 3.2 研究层 `quant/research/` — 85文件, 18009行

| 子目录/文件 | 功能 | 使用方式 |
|-------------|------|----------|
| `alpha_factory/altdata_features.py` | OI特征工程 (TsMAD z-score) | `from alpha_factory.altdata_features import *` |
| `alpha_factory/altdata_pipeline.py` | 资金费率因子发现 (30+因子) | `python altdata_pipeline.py` |
| `alpha_factory/proper_backtest.py` | 连续信号回测 | `python proper_backtest.py` |
| `alpha_factory/factor_diagnostics.py` | 4维因子诊断 (Regime/Funding/Param/Crowding) | `python factor_diagnostics.py` |
| `alpha_factory/correlation_cluster.py` | 因子相关性聚类去重 | `python correlation_cluster.py` |
| `alpha_factory/portfolio_optimizer.py` | 组合优化 (IC加权/Sharpe加权) | `python portfolio_optimizer.py` |
| `alpha_factory/gpu_pipeline.py` | GPU表达式搜索 | `python gpu_pipeline.py` |
| `discovery/cross_section.py` | 截面Alpha发现 | `python cross_section.py` |
| `discovery/lead_lag.py` | Lead-Lag关系发现 | `python lead_lag.py` |
| `discovery/event_alpha.py` | 事件Alpha发现 | `python event_alpha.py` |
| `tests/stat_validation.py` | 数理统计验证 (贝叶斯/似然比/Wilcoxon) | `from tests.stat_validation import StatValidation` |
| `tests/feature_scanner.py` | 特征IC扫描 | `python feature_scanner.py` |
| `behaviors/registry.py` | Market Behavior Registry | 行为模式注册 |

### 3.3 回测层 `quant/backtest/` — 29文件, 7126行

| 文件 | 功能 | 使用方式 |
|------|------|----------|
| `engine.py` | **SLTPEngine** — 标准回测引擎 | `from backtest.engine import SLTPEngine` |
| `engine.py:walk_forward()` | Walk-Forward验证 | `walk_forward(df, signal_func)` |
| `engine.py:ic_analysis()` | IC分析工具 | `ic_analysis(signal, price)` |
| `optimizer.py` | 参数优化 | 网格搜索 |
| `regime/detector.py` | 市场状态检测 | 牛/熊/震荡识别 |
| `regime_matrix.py` | Regime x Alpha矩阵 | 不同状态下因子表现 |

### 3.4 Alpha注册 `quant/alpha/` — 2文件, 368行

| 文件 | 功能 | 使用方式 |
|------|------|----------|
| `registry.py` | Alpha生命周期管理 | `from alpha.registry import AlphaRegistry` |

**生命周期:** candidate -> research -> validated -> shadow -> live -> decay -> frozen/dead

**当前状态:** 185个alpha, 36个validated, 141个candidate

### 3.5 策略层 `quant/strategies/` — 15文件, 2280行

| 目录 | 功能 |
|------|------|
| `btc_trend/` | BTC趋势策略 (MA20/100) |
| `btc_intraday/` | BTC日内策略 |
| `base.py` | 策略基类 (Signal + Lifecycle接口) |
| `indicators.py` | 技术指标库 |

### 3.6 执行层 `quant/execution/` — 7文件, 2547行

| 文件 | 功能 | 使用方式 |
|------|------|----------|
| `ccxt_trader.py` | OKX交易封装 | `from execution.ccxt_trader import CCXTTrader` |
| `live_engine.py` | 实盘执行引擎 | 信号->下单->监控 |
| `executor.py` | 订单执行器 | 限价单排队管理 |
| `config.py` | 执行配置 | API密钥、参数 |
| `ws_datasource.py` | WebSocket数据源 | 实时行情 |

### 3.7 风控层 `quant/risk/` — 5文件, 725行

| 文件 | 功能 |
|------|------|
| `position_sizer.py` | 仓位管理 (Kelly/固定比例) |
| `multi_factor.py` | 多因子组合风控 |
| `decay_monitor.py` | 因子衰减监控 |
| `report.py` | 风控报告生成 |

### 3.8 特征层 `quant/features/` — 6文件, 1659行

| 文件 | 功能 |
|------|------|
| `store.py` | Feature Store (统一特征存储) |
| `store_adapter.py` | 存储适配器 |
| `metadata.py` | 特征元信息管理 |
| `importance.py` | 特征重要性排名 |
| `feature_registry.py` | 特征注册表 |
| `orderbook_features.py` | 盘口特征计算 |

### 3.9 其他模块

| 模块 | 路径 | 文件数 | 功能 |
|------|------|--------|------|
| Knowledge | `quant/knowledge/` | 7 | Alpha档案库 (成功+失败+教训) |
| Regime | `quant/regime/` | 3 | 市场状态检测 (HMM) |
| Shadow | `quant/shadow/` | 7 | Shadow交易系统 |
| Validators | `quant/validators/` | 4 | 验证器 (continuous + event) |
| Dashboard | `quant/dashboard/` | 5 | Web监控面板 |
| DCA | `dca/` | 10 | 定投系统 (SPY等) |

---

## 四、核心流程

```
数据采集 -> 特征工程 -> 因子发现 -> 4-Gate验证 -> 回测 -> 组合优化 -> 执行
   |          |          |          |          |         |         |
   v          v          v          v          v         v         v
 binance   altdata    alpha_    validate_   SLTP    portfolio   ccxt_
 metrics   features   factory   factors.py  Engine  optimizer   trader
```

### 4-Gate 验证标准

```
Gate 1: 统计显著性
+-- IC != 0 (Spearman, p < 0.01)
+-- 年度稳定性 >= 70% (同号年份/总年份)
+-- 置换检验显著 (真实IC在95% CI外)
+-- 样本量充足 (功效分析通过)

Gate 2: 经济意义
+-- 分位收益单调 (Top-Bottom != 0)
+-- 费后 PF > 1.2
+-- 最优持有期明确 (衰减半衰期)

Gate 3: 回测验证
+-- SLTP引擎 Sharpe > 0.5
+-- Walk-Forward >= 60%窗口正收益
+-- MDD < 15%

Gate 4: 独立性
+-- 与已validated因子 |corr| < 0.5
+-- 增量IC > 0
```

---

## 五、Validated 因子现状

**真正有经济意义的 (Sharpe > 0.5):**

| 因子 | 类型 | IC | PF | Sharpe |
|------|------|------|------|--------|
| sol_funding_z_48h | altdata_funding | 0.118 | 1.60 | 0.81 |
| sol_funding_rank_168h | altdata_funding | 0.167 | 1.46 | 0.53 |
| sol_funding_mr_48h | altdata_funding | 0.092 | 1.40 | 0.38 |
| resonance_fng_corr | resonance_altdata | 0.057 | 2.50 | 1.50 |
| funding_oi_cascade | altdata_combined | 0.018 | 1.80 | 0.80 |
| bull_fng_newhigh_eth | bull_market | - | 5.48 | 1.00 |
| bull_fng_newhigh_btc | bull_market | - | 5.02 | 0.58 |

**OHLCV表达式 (GPU Pipeline):** 124个, 大部分IC < 0.03, 组合后负Sharpe

---

## 六、当前瓶颈

1. **OHLCV因子饱和** — 124个表达式, IC天花板0.038
2. **组合后负Sharpe** — 14个因子组合, 全部亏损
3. **OI因子未正式验证** — 之前验证IC=0.175, 但没走4-Gate
4. **BTC/ETH因子弱** — 只有SOL funding有正Sharpe

---

## 七、服务器自动化

| 服务 | 频率 | 功能 |
|------|------|------|
| xnlh-orderbook | 10秒 | 盘口数据采集 |
| xnlh-pump-monitor.timer | 1小时 | 全市场拉盘扫描 |
| xnlh-ic-scanner.timer | 1天 | 盘口IC分析 |
| xnlh-alpha-factory.timer | 1天 | Alpha自发现 |
| xnlh-fomo | 持续 | Shadow交易 |
| xnlh-dashboard | 持续 | Web面板 (端口5002) |
| dca.service | 持续 | DCA定投 |

---

## 八、目录结构

```
D:/XNLH/
+-- data/                          数据层 (24个.db文件)
+-- dca/                           DCA定投系统
+-- quant/
|   +-- alpha/                     Alpha注册表
|   +-- backtest/                  回测引擎 (SLTP + Walk-Forward)
|   +-- data/                      数据采集脚本
|   +-- dashboard/                 Web监控面板
|   +-- execution/                 实盘执行 (ccxt + LiveExecutor)
|   +-- features/                  特征工程 (Feature Store)
|   +-- knowledge/                 Alpha档案库
|   +-- regime/                    市场状态检测
|   +-- research/                  研究层
|   |   +-- alpha_factory/         Alpha工厂 (因子发现+验证)
|   |   +-- discovery/             Alpha发现 (截面/Lead-Lag/事件)
|   |   +-- behaviors/             Market Behavior Registry
|   |   +-- prototype/             原型策略
|   |   +-- tests/                 验证脚本
|   +-- risk/                      风控层
|   +-- shadow/                    Shadow交易
|   +-- strategies/                策略层
|   +-- validators/                验证器
|   +-- archive/                   归档 (旧代码, 禁止修改)
|   +-- docs/                      文档
|   +-- reports/                   报告输出
```
