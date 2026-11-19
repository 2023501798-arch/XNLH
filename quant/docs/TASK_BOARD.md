# XNLH 任务面板

> 更新：2026-11-19，agy。只放还没做完的工作；做完的写进 [DECISIONS](DECISIONS.md) 后从这里删掉。

## 当前状态（2026-11-19 本地系统收尾完成）

服务器服务已于 2026-11-18 停服移除（[DEC-20261118-01](DECISIONS.md#decision-dec-20261118-01-shutdown-cleanup)），经验沉淀见 [经验手册](EXPERIENCE_HANDBOOK.md)。本地系统已于 2026-11-19 完成收尾合入（[DEC-20261119-01](DECISIONS.md#decision-dec-20261119-01-local-closeout)），保留单主干 `main`、完整离线回测引擎与全部本地数据，未新增功能。

## 待用户拍板的外部/保留项

- 服务器 `.env` / `.env.dashboard` 与阿里云主机关机/退订。
- 规则文档同步（可选，需单独看 diff 批准）：根 `README.md` 与 `CLAUDE.md` 中仍有旧“服务器运行三服务”及 `quant/docs/history/` 描述（已迁至 `archive/ledgers/`）。
- 本机可选瘦身项（已按“数据保留”口径暂不动）：`D:\XNLH-backup\onchain-pulls\20261111-codex`（598.15 MB，已解包入研究根目录）、`archive/legacy_options*`（381 KB，本机 `.gitignore` 忽略）；注：`quant/universe/universe.db`（4.64 MB）含截至 `2026-11-03` 评估记录，新于 `data/baseline/universe.db`（`2026-10-09`），已明确保留。
- 原参考遗留（不再推进）：KRX 2027 假日表缺口（`T-OPS-20261107-KR-CALENDAR`）。

---

2026-11-08 整理前的全部任务（已完成、已作废和突破时期的候选）见 [archive/ledgers/TASK_BOARD-2026-11-08.md](../../archive/ledgers/TASK_BOARD-2026-11-08.md)。
