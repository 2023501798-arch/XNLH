# XNLH 任务面板

> 更新：2026-11-18，agy。只放还没做完的工作；做完的写进 [DECISIONS](DECISIONS.md) 后从这里删掉。

## 当前状态（2026-11-18 收尾停止）

系统实盘、录制、采集与面板服务均已于 2026-11-18 停服并移除（[DEC-20261118-01](DECISIONS.md#decision-dec-20261118-01-shutdown-cleanup)），经验沉淀见 [经验手册](EXPERIENCE_HANDBOOK.md)。原队列中未执行的长期研究与重构任务随项目收尾终止。

## 待用户拍板的本地/远端收尾项

- 合并分支待定：`agy/T-DOC-20261118-drop-project-digest`（删除无出处 `PROJECT_DIGEST.md` 并清理引用）与 `agy/T-OPS-20261117-win-pull-backups` 余下前置提交 `4fa5025b`（Windows `pull_backups`/`server_link` 兼容；该分支的 `f743e95f` 与 `agy/T-RESTORE-20261118-backtest` 已于 `e4f9b29b` 并入 `main`）。
- 服务器 `.env` / `.env.dashboard` 与阿里云主机关机/退订。
- 本机可省冗余待定：`D:\XNLH-backup\onchain-pulls\20261111-codex`（598.15 MB，已解包入研究根目录）、`archive/legacy_options*`（390 KB）、`quant/universe`（4.86 MB，11-03 旧库）。
- 原参考遗留（不再推进）：KRX 2027 假日表缺口（`T-OPS-20261107-KR-CALENDAR`）。

---

2026-11-08 整理前的全部任务（已完成、已作废和突破时期的候选）见 [history/TASK_BOARD-2026-11-08.md](history/TASK_BOARD-2026-11-08.md)。
