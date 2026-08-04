# 2026-08-04 归档清单

> 本次清理归档的文件列表

## 归档文件

| 原路径 | 归档路径 | 原因 |
|--------|----------|------|
| `quant/quant/dashboard/` (嵌套副本) | 已删除 (git rm) | 重复嵌套目录, 与 `quant/dashboard/` 内容重复 |
| `quant/alpha_os/live_alpha.py` | `archive/20260804_cleanup/live_alpha.py` | 旧管线, 已被 trading/alpha_engine.py 替代 |
| `quant/alpha_os/live_feature.py` | `archive/20260804_cleanup/live_feature.py` | 旧管线, 已被 alpha_os/live_data.py 替代 |
| `quant/alpha_os/shadow_portfolio.py` | `archive/20260804_cleanup/shadow_portfolio.py` | 旧管线, 已被 trading/portfolio.py 替代 |
| `quant/docs/CLEANUP_REPORT_20260724.md` | `archive/20260804_cleanup/CLEANUP_REPORT_20260724.md` | 历史清理报告, 已完成 |
| `quant/docs/PHASE3_CLEANUP_REPORT.md` | `archive/20260804_cleanup/PHASE3_CLEANUP_REPORT.md` | 历史清理报告, 已完成 |

## 已删除 (非 Git 跟踪)

| 路径 | 原因 |
|------|------|
| `d:\XNLH\=` | 畸形文件 (PowerShell 误创建) |
| `data/*.duckdb` | DuckDB 临时文件, 已在 .gitignore 中 |
