# archive — XNLH 归档总目录

> 整理日期：2026-11-19。原则：**所有历史台账、已结束的阶段方案、已结题的研究材料统一收口在本目录，不再散落在 `quant/docs/` 或 `quant/research/` 等活跃目录中。**

---

## 一、工作区内的归档分区（Git 追踪）

### 1. `ledgers/` — 历史台账（原 `quant/docs/history/`）
| 文件 | 内容范围 | 现行对应文件 |
|---|---|---|
| [DECISIONS-2026-10-and-earlier.md](ledgers/DECISIONS-2026-10-and-earlier.md) | 2026-11-01 以前的历次设计决策、发布与事故复盘原文 | [quant/docs/DECISIONS.md](../quant/docs/DECISIONS.md) |
| [STATUS-2026-11-06-and-earlier.md](ledgers/STATUS-2026-11-06-and-earlier.md) | 2026-11-06 及更早的生产运行锚点与版本流水 | [quant/docs/STATUS.md](../quant/docs/STATUS.md) |
| [TASK_BOARD-2026-11-08.md](ledgers/TASK_BOARD-2026-11-08.md) | 2026-11-08 重构前的全部任务记录（已完成、已作废与突破期候选） | [quant/docs/TASK_BOARD.md](../quant/docs/TASK_BOARD.md) |

### 2. `plans/` — 已结束的阶段方案与交接计划（原 `quant/research/`）
| 文件 | 内容说明 |
|---|---|
| [RESTRUCTURE_PLAN.md](plans/RESTRUCTURE_PLAN.md) | 2026-11-08 主干全面整理的阶段方案与进度记录（已于 11-08 完成） |
| [HANDOFF_PLAN.md](plans/HANDOFF_PLAN.md) | 2026-11-08 Claude 离线期间交接路线与任务清单（已结束） |

### 3. `studies/` — 已结题的研究规格、脚本与报告（原 `quant/research/studies/`）
| 目录 | 包含研究 | 登记索引 |
|---|---|---|
| `studies/2026-11-08/` | 5 项已结题/初筛研究（14 文件）：选股拆解（`selection_decompose`）、同板块配对（`pairs_distance`）、Polymarket 日频校准（`pm_calibration`）、Polymarket 定价验证（`pm_model_validation`）、加密永续趋势初筛（`trend_hl`） | [quant/research/REGISTRY.md](../quant/research/REGISTRY.md) |

> 未跑完的冻结规格（如 `2026-11-22-hl-outcome/`，由测试 `test_hl_outcome_check.py` 直接引用）暂留在 [quant/research/studies/](../quant/research/studies/2026-11-22-hl-outcome/SPEC.md)，结题后再迁入本目录。

---

## 二、本机忽略的历史原型（不入 Git）

以下目录受根 `.gitignore` 忽略，仅存在于本机工作区用于追溯早期期权原型，不污染主干提交：
- `legacy_options/`（35 文件，约 `220 KB`）：早期 Python 期权研究与回测原型。
- `legacy_options_rs/`（45 文件，约 `161 KB`）：早期 Rust 期权实验工作区。

---

## 三、Git 标签历史归档（不占主干工作区）

2026-11-08 整理前移出主干的 1,611 个旧发布证据（`archive/docs/`、`archive/reports/`、`archive/scripts/`）、退役突破实盘引擎（`xnlh-real`）与 Rust 回测扩展（`sltp-engine`、`portfolio-engine`、`quant-pyo3`），完整保存在 Git 标签 **`pre-restructure-20261108`** 中（历史分支打包保存在本机 `D:\XNLH-backup\branches-archive-20261115.bundle`）：

```bash
git show pre-restructure-20261108:archive/README.md
git checkout pre-restructure-20261108 -- archive/<路径>   # 按需取回单个历史文件
```

旧台账中指向 `archive/docs/` 或 `archive/research/` 的历史链接，均对应上述标签下的路径。
