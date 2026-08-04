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
5. **文档同步** — 代码改动后同步更新 docs/
6. **嵌套目录** — 禁止 `quant/quant/` 等嵌套副本
7. **畸形文件** — 禁止 `=`, `*.duckdb` 等无用文件
