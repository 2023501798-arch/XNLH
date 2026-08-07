# HYGIENE.md — 仓库卫生规范

> 合并自: HYGIENE.md + CLEANUP_PROPOSAL.md
> 最后更新: 2026-08-07

---

## 检查命令

```bash
python scripts/repo_hygiene.py          # 全量检查
python scripts/repo_hygiene.py --quiet   # 仅输出错误
python scripts/verify_doc_sync.py        # 文档同步校验
python scripts/sweep_temp_scripts.py     # 临时脚本归档
```

---

## 卫生规则

1. **禁止修改 archive/** — 归档目录只读
2. **禁止提交 .env** — API Key 等敏感信息
3. **禁止提交大文件** — >10MB 文件用 .gitignore
4. **禁止断链** — control.py 中引用的脚本必须存在
5. **文档同步** — 代码改动后同步更新 docs/
6. **嵌套目录** — 禁止 `quant/quant/` 等嵌套副本
7. **畸形文件** — 禁止 `=`, `*.duckdb` 等无用文件
8. **文档新鲜度** — docs/*.md 修改不超过 30 天

---

## 参数变更三处同步

| # | 文件 | 内容 | 角色 |
|---|------|------|------|
| 1 | `trading/strategy_config.py` | `CURRENT_VERSION` dataclass | **权威源** — 生产引擎读取 |
| 2 | `docs/SYSTEM_MANUAL.md` | 运维参数表 | **运维参考** — 人工查参入口 |
| 3 | `docs/DECISIONS.md` | 决策记录 | **审计追溯** — 记录"为什么改" |

---

## 孤儿数据库清理建议

> 状态: 仅建议, 不执行删除。删除前先备份。

### 高优先级 (大文件)

| 数据库 | 大小 | 说明 | 建议 |
|--------|------|------|------|
| `server_pull/orderbook_20260712.db` | 525 MB | 一次性盘口快照 | 删除 |
| `server_pull/ws_realtime_20260712.db` | 922 MB | 一次性实时数据 | 删除 |
| `orderbook_local.db` | 333 MB | 本地盘口快照 | 归档 |

### 低优先级 (小文件)

| 数据库 | 说明 | 建议 |
|--------|------|------|
| `trading.db` | 旧交易数据库 | 删除 (已被 trading_log.db 替代) |
| `binance_ls_ratio.db` | 大户多空比 | 删除 (已含在 binance_metrics.db) |
| `binance_realtime.db` | 实时快照 | 删除 |
| `clean_data.db` (空) | 空数据库 | 删除 |
| 其他空 .db 文件 | 无数据 | 删除 |

**可释放空间: ~1783 MB**

### 不可删除

- `alpha_os.db` — 生产必需
- `trading_log.db` — 生产必需
- `funding_binance.db` — 生产必需
- `binance_metrics.db` — 研究活跃
- `features.db` — 研究活跃

---

## 一次性脚本管理

- 一次性调试/分析脚本用 `_` 前缀命名 (如 `_check_pnl.py`)
- 已归档的一次性脚本在 `scripts/archive20260804/`
- **每周清理**: 运行 `python scripts/sweep_temp_scripts.py` 自动归档

---

## 批量变更规则 (双 Agent 场景)

1. 先认领: 在 agent_hub 发送 task 认领消息
2. 再执行: 按里程碑推进, 每完成一档 commit 一次
3. 留 handoff: 每个里程碑在 `docs/handoffs/` 生成简短交接文档
4. 不并行: 避免两个 Agent 同时修改同一目录
5. 验收触发: 完成后发 MSG 给 QODER_LEADER

---

## Pre-commit Hook (可选)

```bash
# .git/hooks/pre-commit
#!/bin/bash
cd quant && python scripts/repo_hygiene.py --quiet
if [ $? -ne 0 ]; then
    echo "Repository hygiene check failed. Fix errors before committing."
    exit 1
fi
```
