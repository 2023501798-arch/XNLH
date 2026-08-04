# HYGIENE.md — 仓库卫生规范

> 最后更新: 2026-08-04

## 检查命令

```bash
# 全量检查
python scripts/repo_hygiene.py

# 仅输出错误
python scripts/repo_hygiene.py --quiet
```

## 检查项

### 1. control.py 断链检测
- 扫描 `control.py` 中所有 `.py` / `.md` 路径引用
- 验证文件是否存在
- **修复**: 移除断链项或替换为实际存在的脚本

### 2. 嵌套目录检测
- 检查 `quant/quant/` 是否存在
- **修复**: `git rm -r quant/quant/`

### 3. 畸形文件检测
- 检查 `=` 文件 (PowerShell 误创建)
- 检查 `*.duckdb` / `*.duck` 文件
- **修复**: 删除畸形文件

### 4. archive/ 目录不可修改
- 检查 `archive/` 目录中是否有最近 24 小时内修改的文件
- **规则**: CLAUDE.md 明确禁止修改 archive 目录

### 5. .env 文件不被跟踪
- 检查 `.env` 文件是否在 `.gitignore` 中
- **修复**: 将 `.env` 加入 `.gitignore`

### 6. 大文件检测
- 检查 >10MB 的文件
- **修复**: 加入 `.gitignore` 或使用 Git LFS

### 7. 文档新鲜度
- 检查 `docs/*.md` 文件是否超过 30 天未更新
- **修复**: 更新到当前版本状态

## 运行时机

1. **每次 commit 前**: 运行 `python scripts/repo_hygiene.py --quiet`
2. **每周**: 运行全量检查
3. **CI/CD**: 可集成到 pre-commit hook

## Pre-commit Hook 配置 (可选)

```bash
# .git/hooks/pre-commit
#!/bin/bash
cd quant && python scripts/repo_hygiene.py --quiet
if [ $? -ne 0 ]; then
    echo "Repository hygiene check failed. Fix errors before committing."
    exit 1
fi
```

## 卫生规则

1. **禁止修改 archive/** — 归档目录只读
2. **禁止提交 .env** — API Key 等敏感信息
3. **禁止提交大文件** — >10MB 文件用 .gitignore
4. **禁止断链** — control.py 中引用的脚本必须存在
5. **文档同步** — 代码改动后同步更新 docs/ (见下方参数同步规则)
6. **嵌套目录** — 禁止 `quant/quant/` 等嵌套副本
7. **畸形文件** — 禁止 `=`, `*.duckdb` 等无用文件

## 参数变更三处同步规则

**改策略参数时，必须同时更新以下三处，缺一不可：**

| # | 文件 | 内容 | 角色 |
|---|------|------|------|
| 1 | `trading/strategy_config.py` | `CURRENT_VERSION` dataclass | **权威源** — 生产引擎读取此配置 |
| 2 | `SYSTEM_MANUAL.md` | 运维参数表 | **运维参考** — 人工查参入口 |
| 3 | `docs/DECISIONS.md` | 决策记录 | **审计追溯** — 记录"为什么改" |

> `docs/strategy_spec.md` 和 `docs/ARCHITECTURE.md` 中的参数表引用 `strategy_config.py`，不硬编码数值。

**示例**: 如果把 TP 从 5% 改成 6%:
1. 改 `strategy_config.py` 中 `risk_params['take_profit'] = 0.06`
2. 在 `SYSTEM_MANUAL.md` 更新 TP=6%
3. 在 `DECISIONS.md` 新增条目记录原因

## 一次性脚本管理

- 一次性调试/分析脚本用 `_` 前缀命名 (如 `_check_pnl.py`)
- 已归档的一次性脚本在 `scripts/archive20260804/`
- **每周清理**: 检查 `scripts/` 中是否有新的 `_` 前缀脚本，归档到对应日期目录

## 批量变更规则 (双 Agent 场景)

1. **先认领**: 在 agent_hub 发送 task 认领消息
2. **再执行**: 按里程碑推进, 每完成一档 commit 一次
3. **留 handoff**: 每个里程碑在 `docs/handoffs/` 生成简短交接文档 (变更清单 + commit hash)
4. **不并行**: 避免两个 Agent 同时修改同一目录
5. **验收触发**: 完成后发 MSG 给 QODER_LEADER, 格式: "Milestone-X 完成, commit=[hash], 交付物=[...]"
