# HYGIENE.md — 仓库卫生规范

> 最后更新: 2026-08-22 (V22.0)

---

## 检查命令

```bash
# 数据质量检查
python data/data_cleaner.py status    # 数据状态摘要
python data/data_cleaner.py check     # 质量检查
python data/data_cleaner.py clean     # 清洗修复

# 文档同步校验
python scripts/verify_doc_sync.py
```

---

## 卫生规则

1. **禁止修改 archive/** — 归档目录只读
2. **禁止提交 .env** — API Key 等敏感信息
3. **禁止提交大文件** — >10MB 文件用 .gitignore
4. **禁止恢复 OI/LLM/selection 模块** — 已全面弃用, 不要从 archive 恢复
5. **文档同步** — 代码改动后同步更新 docs/
6. **时间戳规范** — 所有 DB 时间戳必须为 UTC, 格式 `YYYY-MM-DD HH:MM:SS`
7. **数据入库前检查** — 新数据必须过 `data_cleaner.py check` 才能使用
8. **嵌套目录** — 禁止 `quant/quant/` 等嵌套副本

---

## 参数变更三处同步

| # | 文件 | 内容 | 角色 |
|---|------|------|------|
| 1 | `trading/strategy_config.py` | `CURRENT_VERSION` dataclass | **权威源** — 生产引擎读取 |
| 2 | `docs/SYSTEM_MANUAL.md` | 运维参数表 | **运维参考** — 人工查参入口 |
| 3 | `docs/DECISIONS.md` | 决策记录 | **审计追溯** — 记录"为什么改" |

---

## 目录卫生

### data/ 目录

只允许以下文件:

| 文件 | 用途 |
|------|------|
| `alpha_os.db` | 生产数据库 |
| `data_cleaner.py` | 数据清洗工具 |
| `master_fetch.py` | 数据抓取工具 |
| `market_calendar.py` | 交易日历 |
| `trading_log.db` | 交易日志 |
| `__init__.py` | 包初始化 |

其他文件必须移到 `archive_llm/` 或 `backup/`。

### quant/ 目录

只允许以下活跃子目录:

| 目录 | 用途 |
|------|------|
| `trading/` | 核心交易引擎 (21 模块) |
| `backtest/` | 回测引擎 (SLTPEngine + portfolio_engine) |
| `research/` | 策略研究 (2 脚本) |
| `universe/` | AssetScore v2 三层选股引擎 (15 文件 + universe.db, 已冻结) |
| `selection/` | v3.0 选股雷达 (研究阶段) |
| `dashboard/` | Web 面板 (Flask) |
| `scripts/` | 运维脚本 (3 个) |
| `data/` | 数据工具 (data_cleaner + master_fetch + market_calendar) |
| `docs/` | 文档 (6 个) |
| `config/` | 配置 |
| `tests/` | 测试 |
| `archive/` | 历史归档 (只读) |

废弃模块必须移到 `archive/` 下对应日期子目录。

---

## 一次性脚本管理

- 一次性调试/分析脚本用 `_` 前缀命名 (如 `_check_pnl.py`)
- 使用完毕后归档到 `quant/archive/20260815_scratch_cleanup/`
- **不要在 `scripts/` 下堆积临时脚本**

---

## 归档规范

归档目录命名: `archive/YYYYMMDD_主题/`

已有归档:

| 目录 | 内容 |
|------|------|
| `20260804_btc_strategies/` | 早期 BTC 策略 |
| `20260804_cleanup/` | 首次清理 |
| `20260804_dashboard_templates/` | 旧面板模板 |
| `20260808_dead_code/` | 死代码 |
| `20260814_scratch/` | 数据调查脚本 |
| `20260815_llm_abandoned/` | LLM 引擎全套 (已弃用) |
| `20260815_oi_abandoned/` | OI 因子全套 (已弃用) |
| `20260815_scratch_cleanup/` | 调试脚本清理 |
| `20260818_llm_data/` | LLM 数据归档 |
| `20260818_llm_review/` | LLM 交易引擎审查 |
| `20260818_scratch_cleanup/` | 更多调试脚本清理 |
| `20260819_research_and_scripts_cleanup/` | 研究和脚本清理 |
| `20260821_universe_cleanup/` | Universe 一次性脚本清理 |
| `20260821_system_cleanup/` | 系统级清理 (regime/data 杂项) |
| `20260821_selection_cleanup/` | 板块轮动选股子项目清理 (selection/ 已删除) |
| `202608_data_investigation/` | 时间戳偏移调查 |
| `archive20260804/` | 早期归档 |
| `archive_20260807/` | 早期归档 |
| `archive_20260812/` | 早期归档 |
| `modules_20260812/` | 早期模块 |
| `scratch_archive_20260815/` | 早期 scratch 归档 |
