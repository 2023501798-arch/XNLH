# 量化投研模块 (`quant/research/`)

负责离线因子挖掘、IC 分析与市场状态画像。
所有历史子课题研报、探索工具与数据已收拢至 `archive/research/`。

---

## 1. 现役文件清单

| 文件 | 职责说明 | 运行与测试 |
| :--- | :--- | :--- |
| `factor_lab.py` | 因子计算、IC/IR 分析、前向收益衰减检验 | `python quant/research/factor_lab.py` |
| `regime_profiler.py` | 市场波动率与截面离散度画像分析 | `python quant/research/regime_profiler.py` |
| `engineering_validation_20261024.py` | Q1 工程验证的逐轮原始日志、数字退出码和统计收据（不做策略研究） | `python quant/research/engineering_validation_20261024.py --help` |
| `release_rebuild_validation_20261024.py` | L3 禁网 release 双环境重建和逐笔/逐 bar 对照 | `python quant/research/release_rebuild_validation_20261024.py --help` |
| `quick_check_20261107.py` | 封存前数据的只读快查：亏损期频率、利润集中度、实盘和回测逐笔对比 | 用法见文件头 |
| [10-29定日回放](../../archive/research/breakout-replay-20261029/REPORT.md) | 实际池、独立门禁及三笔止损，未改模型 | [复现](../../archive/research/breakout-replay-20261029/replay.py) |
| [历史止损核查](../../archive/research/backtest-stop-review-20261030/REPORT.md) | 既有回测连亏/同轮止损/门禁空仓描述性复核，已归档 | [只读复现脚本](../../archive/research/backtest-stop-review-20261030/analyze.py) |
| [MR-01互补模型准备](MR01_PREPARATION_20261107.md) | MR-01 v1已冻结；固定五标的，离线历史探索，不改生产 | [输入元数据核查](MR01_INPUT_AUDIT_20261107.json) |
| `mean_reversion_mr01.py` | 冻结MR-01：因果信号、复用SLTPEngine、同预算突破参考、完整成本情景 | `python quant/research/mean_reversion_mr01.py --spec quant/research/MR01_FROZEN_20261107.json --out scratch/mr01-run` |
| `REGISTRY.md` | 因子候选与淘汰登记册 | 只读台账 |
| `ALPHA_CANDIDATES_SPEC.md` | 独立 Alpha 候选模型规格书 (H1~H4 冻结规格) | 规格文档 |

---

## 2. 研发底线纪律

1. **单向引用铁律**：生产交易链路（`quant/trading/` 与 `quant-rs/`）**严禁反向依赖投研代码**；投研代码不在生产部署闭包内。
2. **零前视偏置**：特征与信号计算严禁引用当前 bar 之后的数据。
3. **摩擦优先**：任何策略必须在扣除真实手续费与滑点后评估净收益（费率口径以 `quant/docs/STATUS.md` 为准）。
4. **临时排查唯一定点**：临时实验与验证脚本一律进 `scratch/`，随用随清，严禁在此目录散落未跟踪文件。

---

## 3. 研究纪律

1. 先写规格再看数据：假设、数据、阈值、验收标准、终止条件写进 REGISTRY.md 并提交，之后冻结，不改了再跑。
2. 登记所有试过的候选：网格点、重定义、换窗口都算，每行带出处。显著性按真实候选数校正，不用单次 p<0.05。
3. 引用过的数字必须能复现：产出该数字的脚本提交在本目录，不进 scratch/。
4. 研究只读，不连生产服务器：需要数据时，经用户明确授权后只读拉取到研究专用库。
5. 盲测集：2026-09-29 12:00 UTC 之后的数据，在规格冻结、评估日 2026-11-28 之前任何人不读。向前验证只能证伪；通过的候选进入小额实盘，不直接上线。
6. 事后拟合加过滤器：须先过 14 天无前视滚动回测和向前验证，才可提议上线。
7. 报告 bps 必须写明费率档，口径见 quant/docs/STATUS.md。
8. 两个执行者结果对不上：先定位口径差，不取平均，也不取其一。
9. 研究规格、登记、报告放在本目录，在本 README 里留索引，研究结束后归入 archive/；不占全仓 20 篇名额。
