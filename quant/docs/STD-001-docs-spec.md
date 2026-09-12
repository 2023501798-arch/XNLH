---
doc_id: STD-001
title: XNLH 文档规格与元数据标准 v1
type: standard
status: active
owner: quant-team
created_utc: 2026-09-11T06:46:00Z
updated_utc: 2026-09-11T06:46:00Z
supersedes: null
related:
  - CLAUDE.md
  - quant/docs/INDEX.md
---

# XNLH 文档规格 v1

## 1. 三条硬规则

1. **一篇文档只做一种事**：决策、手册、任务、现状，不要混写。
2. **页眉必须能单独看懂**：不读正文也知道状态、时间和责任。
3. **运行时数字不准写进架构文档**：余额、当日盈亏、当前 Top 5、笔数，只属于账本/数据库。

## 2. 统一页眉（每篇必有）

放在标题后、正文前。字段名固定，不要自创同义词。

```yaml
---
doc_id: DEC-012
title: AssetScore 与策略版本绑定
type: decision
status: active
owner: quant-team
created_utc: 2026-09-12T00:00:00Z
updated_utc: 2026-09-12T00:00:00Z
supersedes: null
related:
  - CLAUDE.md
  - quant/docs/METHODOLOGY.md
---
```

| 字段 | 规则 |
|---|---|
| `doc_id` | 稳定编号，不随文件名改。`DEC-001`、`RUN-003`、`STD-001` |
| `title` | 一句话，不加口号 |
| `type` | 只能取下面类型表中的值 |
| `status` | `draft` / `active` / `deprecated` |
| `owner` | 谁有权改这篇 |
| `created_utc` | 首次创建，**创建后永不改** |
| `updated_utc` | 每次实质修改必改；纯错别字可改，但建议也改 |
| `supersedes` | 被本文替代的旧 `doc_id`，没有就 `null` |
| `related` | 相关文档路径，可空 |

**时间只写两处：页眉的 `created_utc` / `updated_utc`。** 正文里不要再写“今晚”“周六”这种会过期的相对时间；要写就写绝对 UTC 日期。

正文末尾不要再做第二个“最后修改”签名栏，避免和页眉打架。

## 3. 文档类型（type）——一种类型一个目录习惯

| type | 放哪 | 写什么 | 不写什么 |
|---|---|---|---|
| `constitution` | 仓库根或 `docs/` | 全局宪法、不可破的约束 | 当天任务 |
| `standard` | `docs/` | 本规格、命名、时钟、文档规范 | 策略参数 |
| `decision` | `docs/DECISIONS.md` 或 `docs/adr/` | 一条架构决策：背景/决定/后果 | 长篇教程 |
| `runbook` | `docs/SYSTEM_MANUAL.md` 或专项 SOP | 如何部署、应急、割接、验收 | 研究假设 |
| `method` | `docs/METHODOLOGY.md` | 怎么评价因子/回测口径 | 当前净值 |
| `status` | `docs/STATUS.md` | **当前**生产基线快照 | 历史长文 |
| `task` | `docs/TASK_BOARD.md` | 未完成工作 | 已完成细节（完成后归档） |
| `module` | 各子系统 `README.md` | 该模块职责和入口 | 全平台故事 |
| `log` | `docs/changelog/` 或 `docs/reports/` | 发生过什么 | 当作现行规范 |

**现状类只保留一篇 `docs/STATUS.md`。** 别在 README、手册、决策里各写一份“当前 Top 5 / 当前费率”。

## 4. 状态怎么用

- `draft`：可以错，不能当生产依据
- `active`：现行有效
- `deprecated`：仍可查阅，页眉必须写 `supersedes` 的反向关系，或在文首写 `Replaced by: DOC-ID`

过期文档**不要删**，改 `status: deprecated`，避免上下文消失。

## 5. 文件名与编号

- 决策：`docs/adr/DEC-012-assetscore-strategy-version.md` 或集中维护于 `docs/DECISIONS.md`
- 规范：`docs/STD-001-docs-spec.md`
- 模块说明：就叫该目录 `README.md`，页眉 `type: module`
- 不要用 `最终版2_真的最终.md`

`doc_id` 全局唯一。必须在 `quant/docs/INDEX.md` 维护一张索引总表：id、title、path、type、status、updated_utc。

## 6. 时间标准

全库文档与系统一样，只承认 UTC。

- 格式：`YYYY-MM-DDTHH:MM:SSZ`，或日期即可时用 `YYYY-MM-DD`（仍视为 UTC 日）
- 禁止：`昨天`、`周六`、`22:40`（无时区）、本地时间当默认
- 任务截止：`due_utc: 2026-09-13T16:00:00Z`
- 说到交易时段：写 `KR 01:00 UTC`、`US 14:00 UTC`，不要写“晚上”

相对时间只允许出现在 `type: log` 的叙述里，且旁边必须有绝对时间。

## 7. 正文结构（按类型套模板）

### 决策 `decision`（ADR）

```markdown
# DEC-012 AssetScore 与策略版本绑定

## Context
为什么现在必须决定。

## Decision
决定了什么。一句话先写结论。

## Consequences
会变好什么、会多什么成本、明确不做什么。

## Notes
可选。口径、未确认项。
```

### 现状 `status`

只允许这些块，数字必须标注数据截止时间：

```markdown
# Production Status

## Baseline
- code: <git sha>
- factor: dual_mode_1h
- exit_preset: DUAL_MODE_V20
- rotation: 14d
- as_of_utc: 2026-09-12T00:00:00Z

## Do-not-change
- 不因局部结果删市场/模式
- ...

## Open risks
- Growth Mode 费率可能变
```

余额、持仓、当日盈亏**禁止**出现在这篇里。

### 任务 `task`

每条任务固定字段：

```markdown
- [ ] TASK-041 HL 迁移验收
  owner: quant-team
  due_utc: 2026-09-13T16:00:00Z
  status: open
  acceptance: 能下单、能平仓、子账独立、历史账本保留
```

完成的任务从看板移到 `docs/reports/` 或 git，不在看板里长篇复盘。

## 8. 和代码的关系

| 内容 | 写文档 | 写代码/配置/数据库 |
|---|---|---|
| 为什么这么设计 | 是 | 否 |
| 参数现行值 | 可在 STATUS 引用配置路径 | 以配置为准 |
| 净值、成交、Top 5 | 否 | 是 |
| 评价口径、门禁公式 | 是（method） | 实现必须同源 |

文档和代码冲突时：**以代码+配置为准，并立刻改文档或标 deprecated。** 这就是防“上下文腐蚀”的核心。

## 9. 最小核心文件集

1. `quant/docs/STD-001-docs-spec.md` — 本规格  
2. `quant/docs/INDEX.md` — 全部 doc_id 索引  
3. `CLAUDE.md` / `AGENTS.md` — constitution，只放不可破约束  
4. `quant/docs/DECISIONS.md` — 架构决策集中台账 (每条有 DEC-id)  
5. `quant/docs/STATUS.md` — 唯一现行生产基线快照  
6. `quant/docs/TASK_BOARD.md` — 唯一任务入口  
7. `quant/docs/METHODOLOGY.md` — 评价口径与工程规范  
8. `quant/docs/SYSTEM_MANUAL.md` — 生产环境与运维操作 runbook  
9. 各模块 `README.md` — 只描述本模块  

## 10. 每次改文档的检查清单

- [ ] 改了 `updated_utc`
- [ ] `status` 仍正确
- [ ] 没写入运行时数字
- [ ] 没写无时区的相对时间
- [ ] 若废旧文，旧文标 `deprecated` 并指向新 id
- [ ] `quant/docs/INDEX.md` 已同步更新
