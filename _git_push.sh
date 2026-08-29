#!/usr/bin/env bash
set -eu
cd /mnt/d/XNLH
git add -A
git commit -m "docs: post-migration context maintenance + remove terminal trio

- SYSTEM_MANUAL/CLAUDE/README: point to Aliyun SG 8.219.7.110 (admin@:2222,
  migrated 2026-08-29, Tencent retired), current pool DRAM/KORU/LITE/ORCL/SAMSUNG
- DECISIONS: backfill 2026-08-26~29 (universe params 50/5.0 two-stage tune,
  DRAM pool regularization, migration, dashboard credential rotation)
- MIGRATION_RUNBOOK + 服务器迁移手册: mark executed & archived
- remove terminal/index.html + terminal_server.py + run_terminal.bat
  (V26.2.3 dormant spare; 4/6 APIs served fabricated data)"
git push origin main
git log --oneline -2
