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
| [10-29定日回放](../../archive/research/breakout-replay-20261029/REPORT.md) | 实际池、独立门禁及三笔止损，未改模型 | [复现](../../archive/research/breakout-replay-20261029/replay.py) |
| [历史止损核查](../../archive/research/backtest-stop-review-20261030/REPORT.md) | 既有回测连亏/同轮止损/门禁空仓描述性复核，已归档 | [只读复现脚本](../../archive/research/backtest-stop-review-20261030/analyze.py) |
| `REGISTRY.md` | 因子候选与淘汰登记册 | 只读台账 |
| `ALPHA_CANDIDATES_SPEC.md` | 独立 Alpha 候选模型规格书 (H1~H4 冻结规格) | 规格文档 |
| `sync_subhourly.py` | 交易所公网分钟/次小时线同步脚本 (5m/15m) | `python quant/research/sync_subhourly.py` |
| `range_reentry_15m_eval.py` | E-20261103-RANGE-REENTRY-15M 离线配对评估脚本 | `python quant/research/range_reentry_15m_eval.py [--stress]` |
| `RANGE_REENTRY_15M_SPEC.md` | 突破收回区间 15M 提前退出候选规格书 | 规格文档 |
| [15M 提前退出研报](RANGE_REENTRY_15M_REPORT.md) | 15M 区间收回配对核验与损益拆解报告 | [研报](RANGE_REENTRY_15M_REPORT.md) |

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
