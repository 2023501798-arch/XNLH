# XNLH 系统优化 — 执行交接文档

> 交接时间: 2026-08-07
> 完整方案: `d:\XNLH\xnlh-optimization-plan\xnlh-optimization-plan.html`
> 约束: 不修改 `trading/` 下任何代码，不影响实盘运行

---

## 项目背景（30秒速读）

XNLH 是一个量化交易平台，实盘运行中（Binance Futures，547 USDT起始资金，每10秒轮询）。项目经历了多代 Agent 维护，积累了严重的文档膨胀和协作混乱问题。

**入口文件**: `CLAUDE.md`（项目主指令）
**关键规则**: 禁止修改 `archive/` 目录，禁止跳过验证直接上线策略

---

## 三阶段任务清单

### 阶段一：文档治理（P0，优先执行）

#### 任务 1.1：合并 docs/ 文档

将 `quant/docs/` 下 18 个文档合并为 5 个：

| 合并后 | 吸收的原文件 | 操作 |
|--------|-------------|------|
| `SYSTEM_MANUAL.md` | 吸收 `server-guide.md` + `deployment.md` + `../TRADING_SYSTEM_GUIDE.md` 的运维内容 | 追加合并，去重 |
| `ROADMAP.md` | 吸收 `BACKLOG.md` + `OPTIMIZATION_PLAN.md` 的内容 | 合并需求池和优化项 |
| `HYGIENE.md` | 吸收 `CLEANUP_PROPOSAL.md` 的内容 | 合并清理规则 |
| `METHODOLOGY.md` | 吸收 `backtest_methodology_v1.2.md` + `regime_feature_matrix.md` + `FEATURE_STORE_DESIGN.md` | 新建文件 |
| `DECISIONS.md` | 吸收 `INCIDENT_LOG.md` 的事件记录 | 追加到末尾 |

**删除/归档的文件**（移入新建的 `docs/archive/`）:
- `SYSTEM_REPORT.md`
- `SYSTEM_REPORT_20260714.md`
- `PHASE2_CONFIG_REPORT.md`
- 被合并后多余的源文件

#### 任务 1.2：创建归档目录结构

```
mkdir quant/docs/archive/
mkdir quant/docs/handoffs/archive/
```

- 将 `docs/handoffs/` 下 Gen1→Gen2、Gen2→Gen3、Gen3→Gen4 交接文档移入 `docs/handoffs/archive/`
- 活跃目录只保留 `Gen4_to_Gen5.md` 和 `Cleanup_to_QODER.md`

#### 任务 1.3：精简 CLAUDE.md

当前 `CLAUDE.md` 约 200 行，包含架构图、参数表、服务器信息等。精简为 ~50 行，只保留：
1. 项目定位（2-3句）
2. 当前状态摘要（权益/回撤用占位符，不硬编码）
3. 禁止事项（4条铁律，保留原文）
4. 导航地图（指向 SYSTEM_MANUAL.md / DECISIONS.md / HANDOFF_GUIDE.md 路径）
5. Agent 快速上手清单（3步）

**移除的内容**（转移到 `SYSTEM_MANUAL.md`）:
- 架构目录树（第90-121行）
- 信号生成时序（第126-131行）
- 面板部署说明（第134-142行）
- 数据库表（第148-153行）
- 服务器信息（第156-173行）
- 当前计划（第178-190行）
- 硬编码参数（TP=5%, SL=5%等）

#### 任务 1.4：.qoder/repowiki 加入 .gitignore

在项目根目录 `.gitignore` 中添加：
```
.qoder/
```

#### 任务 1.5：创建 LIVING_STATE.md 生成脚本

创建 `quant/scripts/generate_living_state.py`，功能：
1. SSH 到服务器（`ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84`）抓取：
   - 当前权益（`SELECT equity FROM equity ORDER BY rowid DESC LIMIT 1`）
   - 持仓（`SELECT * FROM shadow_positions`）
   - 最近5笔交易
   - 服务状态（`systemctl is-active xnlh-real xnlh-data xnlh-dashboard`）
2. 读取本地 `data/agent_system.db` 获取当前 ACTIVE Agent 信息
3. 读取 `docs/DECISIONS.md` 最后3条记录
4. 生成 `quant/LIVING_STATE.md`（自动生成，标记 `<!-- AUTO-GENERATED -->`）

参考实现：`agent_hub/handoff.py` 中的 `fetch_live_system_state()` 函数已有 SSH 查询逻辑，可复用。

---

### 阶段二：Agent协作优化（P1）

#### 任务 2.1：拆分 HANDOFF_GUIDE.md

当前 `agent_hub/HANDOFF_GUIDE.md` 160行，拆分为：

**活跃版**（保留在 `agent_hub/HANDOFF_GUIDE.md`，~60行）:
- 5条铁律（全部保留）
- 坑点 1, 2, 3, 7, 9, 10, 11, 12（代码层面仍需警惕的）
- 标准诊断命令清单（全部保留）
- Agent Hub 岗位职责（保留）
- 回测七坑部分（保留，v1.2方法论仍有效）

**历史档案**（移入 `docs/archive/gotchas.md`）:
- 坑点 4（OI数据bug — 已通过代码修复）
- 坑点 5（ZEC OI列互换 — 已修复）
- 坑点 6（验证系统参数不同步 — 已修复）
- 坑点 8（日志刷屏 — 已修复）
- 每个归档坑点标注 `已修复日期` 和 `修复方式`

#### 任务 2.2：修改 handoff.py 实现滚动合并

修改 `agent_hub/handoff.py` 的 `generate_handoff_document()` 方法：

```python
# 在生成新交接文档后，添加旧文档归档逻辑：
# 1. 扫描 docs/handoffs/ 目录下所有 Gen*_to_Gen*.md 文件
# 2. 按代数排序，保留最近2代
# 3. 更早的移入 docs/handoffs/archive/
```

#### 任务 2.3：在 CLAUDE.md 中添加上下文地图和Agent工作范围

在精简后的 CLAUDE.md 中添加两个新章节：

**上下文地图**（Mermaid 格式或文字表格）:
```
改交易参数 → strategy_config.py → SYSTEM_MANUAL.md → DECISIONS.md
修信号逻辑 → signal_builder.py → alpha_engine.py → engine.py
加新因子   → research/ → features/ → validation/pipeline.py → backtest/engine.py
改面板     → dashboard/app.py → templates/terminal_v5.html
运维操作   → SYSTEM_MANUAL.md → scripts/
```

**Agent工作范围**:
| 岗位 | 可修改 | 只读 |
|------|--------|------|
| QUANT_ANALYST | trading/ · backtest/ · validation/ | data/ · dashboard/ |
| QODER_LEADER | docs/ · scripts/ · dashboard/ | trading/ · backtest/ |
| RESEARCHER | research/ · factor_library/ | trading/ · data/ |

---

### 阶段三：项目结构优化（P2）

#### 任务 3.1：修复 control.py 断链

`quant/control.py` 的 `CLI_MAP` 和子系统菜单引用了 29 个不存在的脚本。

操作：
1. 遍历 `control.py` 中所有 `os.path.join(BASE_DIR, ...)` 引用的脚本路径
2. 检查每个路径是否存在
3. 不存在的：从菜单/CLI_MAP 中移除该条目
4. 新增 `--list` 参数：输出所有可用命令及状态

#### 任务 3.2：清理旧 Dashboard 版本

- 删除 `quant/dashboard/templates/terminal_v2.html`
- 删除 `quant/dashboard/templates/terminal_v2_backup.html`
- 删除 `quant/dashboard/templates/terminal_v3.html`
- 保留 `terminal_v4.html`（回退用）和 `terminal_v5.html`（当前版本）
- 在 `dashboard/README.md` 中标注当前版本

#### 任务 3.3：创建模块清单 MODULE.md

为以下 5 个目录各创建一个 `MODULE.md`（每个不超过 1 页）:

- `trading/MODULE.md` — 职责：实盘+Shadow交易引擎；入口：`engine.py`；依赖：`alpha_os/`, `config/`；禁止：不直接调用交易所API（用 `exchange.py`）
- `research/MODULE.md` — 职责：Alpha因子研究；入口：`research/PROTOCOL.md`；依赖：`features/`, `backtest/`
- `backtest/MODULE.md` — 职责：回测引擎；入口：`backtest_cli.py`；依赖：`trading/signal_builder.py`（信号物理同源）
- `validation/MODULE.md` — 职责：5-Gate因子验证 + 9-Gate回测审计；入口：`pipeline.py`
- `dashboard/MODULE.md` — 职责：Web面板；入口：`app.py`；当前模板：`terminal_v5.html`

每个 MODULE.md 格式:
```markdown
# [模块名]

## 职责
[1-2句话]

## 入口文件
[从哪个文件开始读]

## 依赖
[依赖哪些其他模块]

## 禁止事项
[这个模块不能做什么]
```

#### 任务 3.4：创建脚本自动归档工具

创建 `quant/scripts/sweep_temp_scripts.py`:
- 扫描 `scripts/` 目录下 `_` 前缀的 `.py` 文件
- 修改时间超过 7 天的移入 `scripts/archive_YYYYMMDD/`
- 扫描 `research/` 目录下 `test_*.py` 文件
- 修改时间超过 30 天的移入 `research/archive/`
- 输出清理报告

#### 任务 3.5：创建文档同步校验脚本

创建 `quant/scripts/verify_doc_sync.py`:
- 检查 `CLAUDE.md` 不包含硬编码参数值（TP/SL/Trail/max_hold 等关键词后跟数字）
- 检查 `SYSTEM_MANUAL.md` 中的参数值与 `strategy_config.py` 一致（解析两边数值对比）
- 检查 `LIVING_STATE.md` 生成时间不超过 24 小时
- 检查 `docs/*.md` 文件修改时间不超过 30 天
- 退出码：0=全部通过，1=有警告，2=有错误

---

## 执行顺序建议

```
阶段一（必须先做，为后续奠基）
  1.1 合并文档 → 1.2 创建归档目录 → 1.3 精简CLAUDE.md → 1.4 .gitignore → 1.5 LIVING_STATE脚本

阶段二（依赖阶段一的文档结构）
  2.1 拆分HANDOFF_GUIDE → 2.2 改handoff.py → 2.3 补充CLAUDE.md

阶段三（独立于前两阶段，可并行）
  3.1 修control.py → 3.2 清理dashboard → 3.3 创建MODULE.md → 3.4 归档脚本 → 3.5 校验脚本
```

## 验收标准

- [ ] `docs/` 下活跃文档不超过 6 个（5个合并后 + OPS_LOG.md 如保留）
- [ ] `CLAUDE.md` 不超过 60 行
- [ ] `HANDOFF_GUIDE.md` 不超过 80 行
- [ ] `docs/handoffs/` 活跃目录最多 2 个交接文档
- [ ] `control.py --list` 无断链
- [ ] `python scripts/verify_doc_sync.py` 退出码为 0
- [ ] `python scripts/generate_living_state.py` 能正常生成 `LIVING_STATE.md`
- [ ] 5 个核心目录有 `MODULE.md`
- [ ] `.qoder/` 在 `.gitignore` 中
