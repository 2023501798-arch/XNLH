# Python 冻结执行参考迁移记录

2026-10-09 的 T-OPS-28 曾将十二个 Python 旧执行模块归档到本目录，并通过 `trading.__path__` 挂载供测试使用。
2026-10-26 的目录职责整理将它们与四个冻结引擎模块原样集中到
[`quant/reference/trading/`](../../../quant/reference/trading/)。

本目录不再保存这些 Python 实现，也不再作为 `trading.*` 的搜索路径。
十六模块的原 SHA256、调用关系、验证及保留原因见
[目录整理记录](../../docs/DIRECTORY_CLARITY_CODEX_20261026.md)；
当前模块职责和兼容导入见 [`quant/trading/README.md`](../../../quant/trading/README.md)。

冻结参考仍用于本地测试、参数审计、集成验证，**严禁作为生产进程运行**。
生产交易继续由 Rust `xnlh-real` 执行；旧 `quant/run_real.py` 不恢复。
